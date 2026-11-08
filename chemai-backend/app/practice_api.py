"""Role-scoped practice API. Mutations recheck authorization under a writer reservation."""
from decimal import Decimal
from collections import Counter
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, func
from .api import DB, PositiveID, Offset, Limit
from .auth import current_user, Principal
from .models import Student, Teacher, TeacherClassSubject, Question
from .practice_models import (PracticeAssignment, PracticeRecipient, PracticeSession, PracticeItem,
    PracticeAnswer, PracticeJob, PracticeReviewEvent, KnowledgeMastery)
from .services import adaptive_practice as engine

router = APIRouter(prefix='/api/practice', tags=['自适应练习'])
User = Annotated[Principal, Depends(current_user)]
ID = Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
Key = Annotated[str, Field(min_length=8, max_length=100)]
Tag = Annotated[str, Field(min_length=1, max_length=100)]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Config(Strict):
    knowledge_points: list[Tag] = Field(min_length=1, max_length=20)
    question_types: list[str] = Field(default_factory=lambda: ['choice'], min_length=1, max_length=4)
    target_count: int = Field(default=10, ge=1, le=20, strict=True)

    @field_validator('question_types')
    @classmethod
    def types(cls, value):
        if len(set(value)) != len(value) or any(t not in engine.TYPES for t in value):
            raise ValueError('题型无效')
        return value

    @field_validator('knowledge_points')
    @classmethod
    def tags(cls, value):
        return list(dict.fromkeys(value))


class Start(Config):
    teacher_id: ID
    request_key: Key


class Assignment(Config):
    student_ids: list[ID] = Field(min_length=1, max_length=5)
    request_key: Key


class Version(Strict):
    expected_revision: int = Field(ge=0, strict=True)


class AnswerData(Version):
    answer: str = Field(min_length=1, max_length=10000)
    process: str = Field(default='', max_length=10000)
    draft_revision: int = Field(ge=0, strict=True)
    request_key: Key


class Draft(Strict):
    answer: str = Field(default='', max_length=10000)
    process: str = Field(default='', max_length=10000)
    expected_revision: int = Field(ge=0, strict=True)


class Review(Version):
    score: Decimal = Field(ge=0, le=10, max_digits=4, decimal_places=2, allow_inf_nan=False)
    reason: str = Field(min_length=1, max_length=2000)
    feedback: str = Field(default='', max_length=10000)

    @field_validator('score', mode='before')
    @classmethod
    def not_bool(cls, value):
        if isinstance(value, bool):
            raise ValueError('分数无效')
        return value


class Approve(Strict):
    confirm: bool = Field(strict=True)
    reason: str = Field(min_length=1, max_length=2000)


def wake(request):
    worker = getattr(request.app.state, 'practice_worker', None)
    if worker:
        worker.wake()


def view(db, obj, user):
    return engine.session_info(db, obj, user.role == 'teacher')


def assignment_guard(db, user, ident):
    engine.role(user)
    obj = db.get(PracticeAssignment, ident)
    if not obj or obj.school_id != user.school_id:
        raise HTTPException(404, '练习任务不存在')
    if user.role == 'teacher' and obj.teacher_id == user.profile_id:
        return obj
    if user.role == 'student' and db.scalar(select(PracticeRecipient).where(
        PracticeRecipient.assignment_id == ident, PracticeRecipient.student_id == user.profile_id)) and engine.relationship_valid(
            db, user.profile_id, obj.teacher_id, obj.school_id):
        return obj
    raise HTTPException(404, '练习任务不存在')


def assignment_info(db, obj, user):
    recipients = db.scalars(select(PracticeRecipient).where(PracticeRecipient.assignment_id == obj.assignment_id))
    people = []
    for recipient in recipients:
        if user.role == 'student' and recipient.student_id != user.profile_id:
            continue
        if not engine.relationship_valid(db, recipient.student_id, obj.teacher_id, obj.school_id):
            continue
        student = db.get(Student, recipient.student_id)
        session = db.scalar(select(PracticeSession).where(PracticeSession.assignment_id == obj.assignment_id,
            PracticeSession.student_id == student.student_id))
        people.append({'student_id': student.student_id, 'name': student.display_name,
            'progress': view(db, session, user) if session else None})
    return {'assignment_id': obj.assignment_id, 'created_at': obj.created_at, 'config': obj.config, 'students': people}


@router.get('/contexts')
def contexts(db: DB, user: User):
    engine.role(user)
    if user.role == 'student':
        teachers = db.scalars(select(Teacher).join(TeacherClassSubject).where(
            TeacherClassSubject.class_id == user.class_id, Teacher.school_id == user.school_id)).unique().all()
        people = []
    else:
        teachers = [db.get(Teacher, user.profile_id)]
        people = [{'student_id': s.student_id, 'class_id': s.class_id, 'name': s.display_name} for s in db.scalars(
            select(Student).where(Student.class_id.in_(select(TeacherClassSubject.class_id).where(
                TeacherClassSubject.teacher_id == user.profile_id)), Student.school_id == user.school_id))]
    result = []
    for t in teachers:
        if user.role == 'student' and not engine.relationship_valid(db, user.profile_id, t.teacher_id, user.school_id):
            continue
        tags = set(k for q in db.scalars(select(Question).where(Question.teacher_id == t.teacher_id,
            Question.school_id == user.school_id, Question.audit_status != 'blocked')) for k in q.knowledge_points)
        if user.role == 'student':
            tags.update(k for r in engine.evidence(db, user.profile_id, t.teacher_id) for k in r['tags'])
        weak = []
        if user.role == 'student':
            counts = Counter(k for row in engine.evidence(db, user.profile_id, t.teacher_id) if not row['correct'] for k in set(row['tags']))
            weak = [k for k, _ in counts.most_common(3)]
        result.append({'teacher_id': t.teacher_id, 'name': t.display_name, 'knowledge_points': sorted(tags), 'weak_knowledge_points': weak})
    return {'teachers': result, 'students': people, 'question_types': engine.TYPES}


def validate_assignment(db, user, data):
    engine.role(user, 'teacher')
    for ident in set(data.student_ids):
        if not engine.relationship_valid(db, ident, user.profile_id, user.school_id):
            raise HTTPException(404, '学生不在当前任教范围')
    return {k: v for k, v in data.model_dump().items() if k in Config.model_fields}


@router.post('/assignments/preview')
def preview(data: Assignment, db: DB, user: User):
    config = validate_assignment(db, user, data)
    results = []
    for ident in dict.fromkeys(data.student_ids):
        obj = PracticeSession(student_id=ident, teacher_id=user.profile_id, school_id=user.school_id,
                              config=config, revision=0, session_id=-1)
        params = engine.parameters(db, obj)
        count = len(engine.candidates(db, obj, params))
        results.append({'student_id': ident, 'parameters': params, 'candidate_count': count,
            'notice': '将AI生成，审核后交付；题库仅作兜底' if count < data.target_count else 'AI生成优先，题库可兜底'})
    return {'config': config, 'students': results}


@router.post('/assignments', status_code=201)
def publish(data: Assignment, db: DB, user: User):
    with engine.transaction(db):
        config = validate_assignment(db, user, data)
        old = db.scalar(select(PracticeAssignment).where(PracticeAssignment.teacher_id == user.profile_id,
            PracticeAssignment.request_key == data.request_key))
        hashed = engine.digest(data.model_dump())
        if old:
            if old.request_hash != hashed:
                raise HTTPException(409, '发布标识参数冲突')
            obj = old
        else:
            obj = PracticeAssignment(school_id=user.school_id, teacher_id=user.profile_id, config=config,
                request_key=data.request_key, request_hash=hashed)
            db.add(obj)
            db.flush()
            for ident in dict.fromkeys(data.student_ids):
                db.add(PracticeRecipient(assignment_id=obj.assignment_id, student_id=ident))
            db.add(PracticeReviewEvent(session_id=None, teacher_id=user.profile_id,
                detail={'action': 'assign_practice', 'assignment_id': obj.assignment_id, 'students': data.student_ids}))
    return assignment_info(db, obj, user)


@router.get('/assignments')
def assignments(db: DB, user: User, offset: Offset = 0, limit: Limit = 20):
    engine.role(user)
    query = select(PracticeAssignment).where(PracticeAssignment.school_id == user.school_id)
    if user.role == 'teacher':
        query = query.where(PracticeAssignment.teacher_id == user.profile_id)
    else:
        query = query.where(PracticeAssignment.assignment_id.in_(select(PracticeRecipient.assignment_id).where(
            PracticeRecipient.student_id == user.profile_id)))
    rows = [assignment_info(db, o, user) for o in db.scalars(query.order_by(PracticeAssignment.assignment_id.desc()))]
    rows = [r for r in rows if r['students']]
    return {'items': rows[offset:offset+limit], 'total': len(rows)}


@router.get('/assignments/{assignment_id}')
def assignment_detail(assignment_id: PositiveID, db: DB, user: User):
    return assignment_info(db, assignment_guard(db, user, assignment_id), user)


def new_session(db, user, teacher_id, config, key, assignment_id=None):
    if not engine.relationship_valid(db, user.profile_id, teacher_id, user.school_id):
        raise HTTPException(404, '任教关系不存在')
    hashed = engine.digest({'teacher_id': teacher_id, 'config': config, 'assignment_id': assignment_id})
    obj = db.scalar(select(PracticeSession).where(PracticeSession.student_id == user.profile_id,
                                                PracticeSession.request_key == key))
    if obj:
        if obj.request_hash != hashed:
            raise HTTPException(409, '开始标识参数冲突')
        return obj
    obj = PracticeSession(student_id=user.profile_id, teacher_id=teacher_id, school_id=user.school_id,
        config=config, target_count=config['target_count'], request_key=key, request_hash=hashed, assignment_id=assignment_id)
    db.add(obj)
    db.flush()
    engine.next_item(db, obj, obj.revision)
    return obj


@router.post('/sessions', status_code=201)
def start(data: Start, db: DB, user: User, request: Request):
    engine.role(user, 'student')
    with engine.transaction(db):
        obj = new_session(db, user, data.teacher_id, {k: v for k, v in data.model_dump().items() if k in Config.model_fields}, data.request_key)
    wake(request)
    return view(db, obj, user)


@router.post('/assignments/{assignment_id}/start')
def start_assignment(assignment_id: PositiveID, db: DB, user: User, request: Request):
    engine.role(user, 'student')
    with engine.transaction(db):
        assignment = assignment_guard(db, user, assignment_id)
        obj = new_session(db, user, assignment.teacher_id, assignment.config, f'assignment:{assignment_id}', assignment_id)
    wake(request)
    return view(db, obj, user)


@router.get('/sessions')
def sessions(db: DB, user: User, offset: Offset = 0, limit: Limit = 20,
             state: str | None = Query(None, max_length=30), student_id: int | None = None, class_id: int | None = None):
    engine.role(user)
    query = select(PracticeSession).where(PracticeSession.school_id == user.school_id)
    query = query.where(PracticeSession.student_id == user.profile_id) if user.role == 'student' else query.where(PracticeSession.teacher_id == user.profile_id)
    if state:
        query = query.where(PracticeSession.state == state)
    if student_id:
        query = query.where(PracticeSession.student_id == student_id)
    if class_id:
        query = query.where(PracticeSession.student_id.in_(select(Student.student_id).where(Student.class_id == class_id)))
    rows = [o for o in db.scalars(query.order_by(PracticeSession.session_id.desc())) if engine.relationship_valid(db, o.student_id, o.teacher_id)]
    return {'items': [view(db, o, user) for o in rows[offset:offset+limit]], 'total': len(rows)}


@router.get('/sessions/{session_id}')
@router.get('/sessions/{session_id}/report')
def detail(session_id: PositiveID, db: DB, user: User):
    return view(db, engine.guard(db, user, session_id), user)


@router.post('/sessions/{session_id}/next')
def next_question(session_id: PositiveID, data: Version, db: DB, user: User, request: Request):
    engine.role(user, 'student')
    with engine.transaction(db):
        obj = engine.guard(db, user, session_id)
        engine.next_item(db, obj, data.expected_revision)
    wake(request)
    return view(db, obj, user)


@router.put('/items/{item_id}/draft')
def draft(item_id: PositiveID, data: Draft, db: DB, user: User):
    engine.role(user, 'student')
    with engine.transaction(db):
        item, obj = engine.item_guard(db, user, item_id)
        answer = db.scalar(select(PracticeAnswer).where(PracticeAnswer.item_id == item_id))
        if obj.state != 'active' or item.state != 'available' or not engine.usable(db.get(Question, item.question_id)) or answer.submitted_at or answer.draft_revision != data.expected_revision:
            raise HTTPException(409, '草稿已变化或题目不可用')
        answer.draft = {'answer': data.answer, 'process': data.process}
        answer.draft_revision += 1
    return {'draft_revision': answer.draft_revision}


@router.post('/items/{item_id}/submit')
def submit(item_id: PositiveID, data: AnswerData, db: DB, user: User, request: Request):
    engine.role(user, 'student')
    with engine.transaction(db):
        item, obj = engine.item_guard(db, user, item_id)
        engine.submit(db, obj, item, data)
    wake(request)
    return view(db, obj, user)


@router.post('/sessions/{session_id}/finish')
def finish(session_id: PositiveID, data: Version, db: DB, user: User):
    engine.role(user, 'student')
    with engine.transaction(db):
        obj = engine.guard(db, user, session_id)
        if not obj.ended_at:
            if obj.revision != data.expected_revision:
                raise HTTPException(409, '练习版本已变化')
            obj.ended_reason, obj.ended_at = 'student_finished', engine.utcnow()
            obj.revision += 1
            for job in db.scalars(select(PracticeJob).where(PracticeJob.session_id == session_id,
                PracticeJob.kind == 'generate', PracticeJob.state.in_(['pending', 'running', 'awaiting_review']))):
                job.state = 'cancelled'
            engine.settle(db, obj)
            if obj.mode=='review' and obj.state=='ended_empty':
                from .review_models import ReviewLink
                link=db.scalar(select(ReviewLink).where(ReviewLink.session_id==session_id))
                if link:link.active=False
    return view(db, obj, user)


@router.get('/reviews')
def reviews(db: DB, user: User, offset: Offset = 0, limit: Limit = 20, student_id: int | None = None,
            class_id: int | None = None, state: str | None = Query(None, max_length=30)):
    engine.role(user, 'teacher')
    query = select(PracticeSession).where(PracticeSession.teacher_id == user.profile_id, PracticeSession.school_id == user.school_id)
    if student_id:
        query = query.where(PracticeSession.student_id == student_id)
    if class_id:
        query = query.where(PracticeSession.student_id.in_(select(Student.student_id).where(Student.class_id == class_id)))
    if state:
        query = query.where(PracticeSession.state == state)
    result = [view(db, obj, user) for obj in db.scalars(query.order_by(PracticeSession.session_id.desc()))
              if engine.relationship_valid(db, obj.student_id, obj.teacher_id, obj.school_id)]
    pending = [s for s in result if any(i['submitted'] and i['state'] != 'confirmed' for i in s['items'])
               or any(j['state'] == 'awaiting_review' and j['kind'] == 'generate' for j in s['jobs'])]
    return {'items': pending[offset:offset+limit], 'total': len(pending)}


@router.get('/reviews/history/{answer_id}')
def review_history(answer_id: PositiveID, db: DB, user: User, offset: Offset = 0, limit: Limit = 20):
    engine.role(user, 'teacher')
    engine.answer_guard(db, user, answer_id)
    query = select(PracticeReviewEvent).where(PracticeReviewEvent.answer_id == answer_id).order_by(PracticeReviewEvent.event_id.desc())
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    return {'items': [{'event_id': e.event_id, 'detail': e.detail, 'created_at': e.created_at} for e in db.scalars(query.offset(offset).limit(limit))], 'total': total}


@router.put('/answers/{answer_id}/review')
def review(answer_id: PositiveID, data: Review, db: DB, user: User):
    engine.role(user, 'teacher')
    with engine.transaction(db):
        answer, item, obj = engine.answer_guard(db, user, answer_id)
        if not answer.submitted_at or answer.revision != data.expected_revision:
            raise HTTPException(409, '作答版本已变化或尚未提交')
        if item.snapshot['question_type'] == 'choice':
            raise HTTPException(409, '单选题由标准答案自动判分')
        if data.feedback and engine.run_audit('', data.feedback)['overall'] == 'blocked':
            raise HTTPException(422, '反馈被化学审核拦截，请修改或仅确认分数')
        db.add(PracticeReviewEvent(session_id=obj.session_id, answer_id=answer_id, teacher_id=user.profile_id,
            detail={'old_score': str(answer.score), 'new_score': str(data.score), 'old_revision': answer.revision,
                    'new_revision': answer.revision+1, 'reason': data.reason}))
        engine.confirm(db, obj, item, answer, data.score, data.feedback)
        for job in db.scalars(select(PracticeJob).where(PracticeJob.answer_id == answer_id, PracticeJob.state != 'completed')):
            job.state = 'cancelled'
    return view(db, obj, user)


@router.post('/jobs/{job_id}/approve')
def approve(job_id: PositiveID, data: Approve, db: DB, user: User):
    engine.role(user, 'teacher')
    with engine.transaction(db):
        job = db.get(PracticeJob, job_id)
        if not job:
            raise HTTPException(404, '任务不存在')
        obj = engine.guard(db, user, job.session_id)
        if job.kind != 'generate' or job.state != 'awaiting_review' or not data.confirm or obj.state != 'active':
            raise HTTPException(409, '草稿无法确认')
        raw = job.result['draft']
        if obj.mode == 'reinforcement':
            from .services.wrong_question_training import parameters, validate_variant
            validate_variant(engine.QuestionData.model_validate(raw), parameters(db,obj))
        report = engine.run_audit(raw['content'], raw['analysis'])
        if report['overall'] == 'blocked':
            raise HTTPException(422, '题目存在审核硬错误')
        q = engine.question_from_draft(db, obj, raw, report)
        engine.add_item(db, obj, q, job.payload, 'ai_teacher_reviewed')
        job.state = 'completed'
        db.add(PracticeReviewEvent(session_id=obj.session_id, teacher_id=user.profile_id,
            detail={'job_id': job_id, 'action': 'approve_generated', 'reason': data.reason}))
    return view(db, obj, user)


@router.post('/jobs/{job_id}/reject')
def reject_generated(job_id: PositiveID, data: Approve, db: DB, user: User):
    engine.role(user, 'teacher')
    with engine.transaction(db):
        job = db.get(PracticeJob, job_id)
        if not job:
            raise HTTPException(404, '任务不存在')
        obj = engine.guard(db,user,job.session_id)
        if job.kind != 'generate' or job.state != 'awaiting_review' or data.confirm:
            raise HTTPException(409,'草稿无法拒绝')
        job.state,job.error='manual_required','教师已拒绝草稿，可重新生成'
        job.result=None
        db.add(PracticeReviewEvent(session_id=obj.session_id,teacher_id=user.profile_id,
            detail={'job_id':job_id,'action':'reject_generated','reason':data.reason}))
    return view(db,obj,user)


@router.post('/jobs/{job_id}/retry')
def retry(job_id: PositiveID, db: DB, user: User, request: Request):
    with engine.transaction(db):
        job = db.get(PracticeJob, job_id)
        if not job:
            raise HTTPException(404, '任务不存在')
        obj = engine.guard(db, user, job.session_id)
        if job.kind == 'grade':
            engine.role(user, 'teacher')
            if db.get(PracticeAnswer, job.answer_id).state == 'confirmed':
                raise HTTPException(409, '已确认成绩不能重跑')
        elif obj.state != 'active':
            raise HTTPException(409, '练习已结束')
        if job.state not in ('failed', 'manual_required'):
            raise HTTPException(409, '任务不能重试')
        job.state, job.attempts, job.next_at, job.token = 'pending', 0, engine.utcnow(), None
    wake(request)
    return view(db, obj, user)


@router.get('/mastery/{student_id}')
@router.get('/effect/{student_id}')
def mastery(student_id: PositiveID, db: DB, user: User, teacher_id: int | None = None):
    engine.role(user)
    if user.role == 'student' and student_id != user.profile_id:
        raise HTTPException(404, '学生不存在')
    if user.role == 'teacher':
        teacher_id = user.profile_id
    if not teacher_id or not engine.relationship_valid(db, student_id, teacher_id, user.school_id):
        raise HTTPException(404, '任教关系不存在')
    models = db.scalars(select(KnowledgeMastery).where(KnowledgeMastery.student_id == student_id,
        KnowledgeMastery.teacher_id == teacher_id)).all()
    rows = db.scalars(select(PracticeSession).where(PracticeSession.student_id == student_id,
        PracticeSession.teacher_id == teacher_id, PracticeSession.state == 'completed').order_by(
        PracticeSession.ended_at.desc()).limit(2)).all()
    improvement = None
    if len(rows) == 2:
        after, before = [engine.session_info(db, o) for o in rows]
        ba = before['correct_count']/before['confirmed_count']
        aa = after['correct_count']/after['confirmed_count']
        improvement = {'before_practice_date': rows[1].ended_at, 'after_practice_date': rows[0].ended_at,
                       'before_accuracy': ba, 'after_accuracy': aa, 'improvement_rate': aa-ba}
    return {'student_id': student_id, 'improvement': improvement, 'knowledge_points': [
        {'name': m.knowledge_point, 'sample_count': m.sample_count, 'correct_count': m.correct_count,
         'mastery': m.correct_count/m.sample_count if m.sample_count else None, 'updated_at': m.updated_at} for m in models]}
