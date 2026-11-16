"""Trusted review scheduling. Append facts, then replay their latest revisions."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, func
from fastapi import HTTPException
from ..database import utcnow
from ..models import WrongBook, ReviewPlan, Question, StudentAnswer, ExamRecord, ExamPaperQuestion
from ..practice_models import PracticeSession, PracticeAnswer, PracticeItem
from ..review_models import ReviewEvent, ReviewLink, ReinforcementLink, ReviewExamContribution

INTERVALS = (1, 3, 7, 14, 30)


def aware(value):
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def state_of(plan):
    return dict(review_level=plan.review_level, status=str(plan.status), next_review_at=plan.next_review_at,
        completed_at=plan.completed_at, consecutive_correct=plan.consecutive_correct,
        consecutive_errors=plan.consecutive_errors, cycle=plan.cycle or 0,
        started=bool(plan.history), mastery_source=plan.mastery_source, mastery_source_id=plan.mastery_source_id)


def transition(state, correct, now):
    """First success waits one day; three consecutive full scores end early."""
    state = dict(state)
    level = min(state['review_level'], 4)
    if correct:
        state['consecutive_correct'] += 1
        state['consecutive_errors'] = 0
        if state['consecutive_correct'] >= 3:
            state.update(review_level=5, status='done', next_review_at=None, completed_at=now,
                         mastery_source='spaced_review')
            return state
        level = min(4, level + int(state.get('started', False)))
    else:
        level = max(0, level - 1)
        state['consecutive_correct'] = 0
        state['consecutive_errors'] += 1
    state.update(review_level=level, started=True, status='pending', completed_at=None,
        next_review_at=now + timedelta(days=INTERVALS[level]), mastery_source=None, mastery_source_id=None)
    return state


def ensure_plan(db, wrong):
    plan = db.scalar(select(ReviewPlan).where(ReviewPlan.wrong_id == wrong.wrong_id))
    if not plan:
        now = utcnow()
        plan = ReviewPlan(wrong_id=wrong.wrong_id, review_level=5 if wrong.is_mastered else 0,
            status='done' if wrong.is_mastered else 'pending', next_review_at=None if wrong.is_mastered else now,
            first_review_at=now, completed_at=now if wrong.is_mastered else None, history=[],
            consecutive_correct=0, consecutive_errors=0, cycle=0, revision=0,
            mastery_source='legacy' if wrong.is_mastered else None)
        db.add(plan)
        db.flush()
    if not plan.baseline:
        plan.baseline = {k: v.isoformat() if isinstance(v, datetime) else v for k,v in state_of(plan).items()}
        db.flush()
    return plan


def facts(db, plan):
    groups = {}
    for event in db.scalars(select(ReviewEvent).where(ReviewEvent.plan_id == plan.plan_id).order_by(ReviewEvent.event_id)):
        if event.source_key not in groups:
            groups[event.source_key] = [event, event]
        else:
            groups[event.source_key][1] = event
        # A training only becomes a mastery fact when all three first qualify.
        if event.kind=='training' and event.payload['valid'] and not groups[event.source_key][0].payload.get('valid'):
            groups[event.source_key][0]=event
    return sorted(groups.values(),key=lambda pair:pair[0].event_id)


def replay(db, plan, with_trace=False):
    state = dict(plan.baseline or state_of(plan))
    for name in ('next_review_at', 'completed_at'):
        state[name] = aware(state.get(name))
    state.setdefault('mastery_source', 'legacy' if state['status']=='done' else None)
    state.setdefault('mastery_source_id', None)
    state.setdefault('started', False)
    state.setdefault('cycle', 0)
    last_master = 0
    trace={}
    for first, latest in facts(db, plan):
        payload = latest.payload
        before=dict(state)
        if latest.kind == 'error':
            if payload['active'] and payload.get('reopen',True) and state['status'] == 'done':
                state.update(review_level=0, status='pending', next_review_at=first.created_at, completed_at=None,
                    consecutive_correct=0, consecutive_errors=0, cycle=state['cycle']+1, started=False,
                    mastery_source=None, mastery_source_id=None)
        elif latest.kind == 'review':
            if payload['cycle'] != state['cycle'] or state['status']=='done' or payload['start_sequence'] < last_master:
                continue
            state = transition(state, payload['correct'], first.created_at)
            if state['status']=='done':
                state['mastery_source_id'] = first.source_key
                last_master = first.event_id
        elif latest.kind in ('manual', 'training'):
            if latest.kind=='training' and (not payload['valid'] or payload['cycle'] != state['cycle']):
                continue
            state.update(review_level=5, status='done', next_review_at=None, completed_at=first.created_at,
                mastery_source=latest.kind, mastery_source_id=first.source_key)
            last_master = first.event_id
        trace[first.source_key]={'before':before,'after':dict(state)}
    if with_trace:
        return trace
    wrong = db.get(WrongBook, plan.wrong_id)
    if wrong.error_count == 0:
        state.update(review_level=5, status='done', next_review_at=None,
            completed_at=state.get('completed_at') or utcnow(), mastery_source='correction', mastery_source_id=None)
    for key in ('review_level','status','next_review_at','completed_at','consecutive_correct','consecutive_errors',
                'cycle','mastery_source','mastery_source_id'):
        setattr(plan, key, state[key])
    wrong.is_mastered = state['status']=='done'
    plan.revision += 1
    if plan.status=='done':
        for link in db.scalars(select(ReviewLink).where(ReviewLink.plan_id==plan.plan_id, ReviewLink.active.is_(True))):
            link.active=False
    db.flush()


def append(db, plan, key, revision, kind, payload):
    old = db.scalar(select(ReviewEvent).where(ReviewEvent.plan_id==plan.plan_id,
        ReviewEvent.source_key==key, ReviewEvent.source_revision==revision))
    if old:
        return
    before={k:v.isoformat() if isinstance(v,datetime) else v for k,v in state_of(plan).items()}
    db.add(ReviewEvent(plan_id=plan.plan_id, source_key=key, source_revision=revision, kind=kind,
        payload={**payload,'before':before}, created_at=utcnow()))
    db.flush()
    replay(db, plan)


def on_confirm(db, session, item, answer, wrong, first_confirmation=True):
    if wrong:
        plan = ensure_plan(db, wrong)
        if session.mode != 'review':
            key=f'answer:{answer.answer_id}'
            old=db.scalar(select(ReviewEvent).where(ReviewEvent.plan_id==plan.plan_id,
                ReviewEvent.source_key==key).order_by(ReviewEvent.event_id))
            append(db, plan, key, answer.revision, 'error', {'active': answer.score < 10,
                'reopen':old.payload.get('reopen',True) if old else first_confirmation})
    if session.mode == 'review':
        link = db.scalar(select(ReviewLink).where(ReviewLink.session_id==session.session_id))
        plan = db.get(ReviewPlan, link.plan_id)
        append(db, plan, f'review:{answer.answer_id}', answer.revision, 'review',
            {'correct': answer.score==10, 'cycle':link.cycle, 'start_sequence':link.start_sequence})
        link.active=False
    elif session.mode == 'reinforcement':
        link = db.scalar(select(ReinforcementLink).where(ReinforcementLink.session_id==session.session_id))
        answers = db.scalars(select(PracticeAnswer).join(PracticeItem).where(PracticeItem.session_id==session.session_id,
            PracticeItem.state=='available')).all()
        valid = len(answers)==3 and all(a.state=='confirmed' and a.score==10 for a in answers) and session.ended_reason != 'student_finished'
        plan = db.get(ReviewPlan, link.plan_id)
        # Unique revision increases even when the last-confirmed answer is revised again.
        revision = sum(a.revision for a in answers)
        append(db, plan, f'training:{session.session_id}', revision, 'training', {'valid':valid,'cycle':link.cycle})


def source_snapshot(db, wrong):
    from .exam_evidence import time_expression, times
    candidates=[]
    row = db.execute(select(PracticeItem, PracticeAnswer).join(PracticeAnswer, PracticeAnswer.item_id==PracticeItem.item_id).join(PracticeSession, PracticeSession.session_id==PracticeItem.session_id).where(
        PracticeSession.student_id==wrong.student_id, PracticeItem.question_id==wrong.question_id,
        PracticeAnswer.state=='confirmed', PracticeAnswer.score<10).order_by(PracticeAnswer.submitted_at.desc())).first()
    if row:
        candidates.append((row[0].snapshot, row[1].submitted, row[1].submitted_at))
    row = db.execute(select(ExamPaperQuestion, StudentAnswer, ExamRecord).join(StudentAnswer, StudentAnswer.item_id==ExamPaperQuestion.item_id).join(ExamRecord, ExamRecord.record_id==StudentAnswer.record_id).where(
        ExamRecord.student_id==wrong.student_id, ExamRecord.completed_at.is_not(None),
        ExamPaperQuestion.question_id==wrong.question_id, StudentAnswer.score<ExamPaperQuestion.max_score
        ).order_by(time_expression().desc())).first()
    if row:
        snapshot={**row[0].snapshot}
        snapshot.setdefault('difficulty',db.get(Question,wrong.question_id).difficulty)
        candidates.append((snapshot, {'answer': row[1].student_answer}, times(db, [row[2]])[row[2].record_id]))
    if candidates:
        return max(candidates,key=lambda r:r[2])
    question = db.get(Question, wrong.question_id)
    return {k:getattr(question,k) for k in ('visual_content','content','options','answer','analysis','difficulty','question_type','knowledge_points')}, None, wrong.created_at


def authorized_wrong(db, user, wrong_id, mutate=False):
    from . import adaptive_practice as practice
    practice.role(user, 'student' if mutate else None)
    wrong = db.get(WrongBook, wrong_id)
    if not wrong or wrong.school_id != user.school_id or user.role=='student' and wrong.student_id != user.profile_id:
        raise HTTPException(404, '错题不存在')
    q = db.get(Question, wrong.question_id)
    if user.role=='teacher' and q.teacher_id != user.profile_id:
        raise HTTPException(404, '错题不存在')
    if not practice.relationship_valid(db, wrong.student_id, q.teacher_id, wrong.school_id):
        raise HTTPException(404, '任教关系已失效')
    return wrong


def plan_info(db, wrong):
    from .adaptive_practice import usable
    plan = db.scalar(select(ReviewPlan).where(ReviewPlan.wrong_id==wrong.wrong_id))
    q = db.get(Question, wrong.question_id)
    available = usable(q)
    snapshot, response, last_error = source_snapshot(db, wrong) if available else ({},None,None)
    link = db.scalar(select(ReviewLink).where(ReviewLink.plan_id==plan.plan_id, ReviewLink.active.is_(True))) if plan else None
    return {'wrong_id':wrong.wrong_id, 'question_id':wrong.question_id, 'error_count':wrong.error_count,
        'is_mastered':wrong.is_mastered, 'created_at':wrong.created_at, 'last_error_at':last_error,
        'question':snapshot, 'response':response, 'notes':wrong.notes, 'available':available,
        'plan_id':plan.plan_id if plan else None, 'cycle':plan.cycle if plan else 0,
        'revision':plan.revision if plan else 0, 'review_level':plan.review_level if plan else 0,
        'consecutive_correct':plan.consecutive_correct if plan else 0,
        'next_review_at':plan.next_review_at if plan else None,
        'mastery_source':plan.mastery_source if plan else None,
        'mastery_source_id':plan.mastery_source_id if plan else None,
        'pending_session_id':link.session_id if link else None,
        'status':'done' if wrong.is_mastered else 'overdue' if plan and plan.next_review_at<utcnow() else 'pending'}


def start_review(db, wrong, key, expected_revision):
    from . import adaptive_practice as practice
    plan = ensure_plan(db, wrong)
    q = db.get(Question, wrong.question_id)
    if not practice.usable(q):
        raise HTTPException(409, '原题不可用，请联系教师')
    old = db.scalar(select(PracticeSession).where(PracticeSession.student_id==wrong.student_id, PracticeSession.request_key==key))
    if old:
        link = db.scalar(select(ReviewLink).where(ReviewLink.session_id==old.session_id))
        if not link or link.plan_id!=plan.plan_id or link.plan_revision!=expected_revision:
            raise HTTPException(409, '请求标识参数冲突')
        return old
    link = db.scalar(select(ReviewLink).where(ReviewLink.plan_id==plan.plan_id, ReviewLink.active.is_(True)))
    if link:
        return db.get(PracticeSession, link.session_id)
    if plan.revision != expected_revision or plan.status=='done' or plan.next_review_at>utcnow():
        raise HTTPException(409, '计划已变化或尚未到期，请刷新')
    session = PracticeSession(student_id=wrong.student_id, school_id=wrong.school_id, teacher_id=q.teacher_id,
        request_key=key, request_hash=practice.digest({'plan_id':plan.plan_id}), mode='review', target_count=1,
        config={'knowledge_points':q.knowledge_points, 'question_types':[str(q.question_type)],'target_count':1})
    db.add(session); db.flush()
    snapshot,_,_ = source_snapshot(db,wrong)
    params={'knowledge_point':snapshot['knowledge_points'][0], 'difficulty':snapshot['difficulty']}
    item = practice.add_item(db, session, q, params, 'spaced_review')
    item.snapshot = snapshot
    db.add(ReviewLink(plan_id=plan.plan_id, session_id=session.session_id, cycle=plan.cycle,
        plan_revision=plan.revision, start_sequence=db.scalar(select(func.max(ReviewEvent.event_id)).where(ReviewEvent.plan_id==plan.plan_id)) or 0,
        active=True, due_at=plan.next_review_at))
    return session


def sync_exam(db, record):
    """Called by the existing trusted completion/revision operation, never a GET."""
    from .adaptive_practice import digest
    from ..practice_models import PracticeWrongContribution
    if not record.completed_at:
        return
    from .exam_evidence import is_ocr
    ocr_source = is_ocr(db, record)
    for answer in record.answers:
        item=answer.paper_question
        active=answer.score<item.max_score
        contribution=db.get(ReviewExamContribution,answer.answer_id)
        from decimal import Decimal
        hashed=digest([str(Decimal(answer.score).quantize(Decimal('.01'))),answer.student_answer])
        if contribution and contribution.fingerprint==hashed:
            continue
        wrong=db.scalar(select(WrongBook).where(WrongBook.student_id==record.student_id,WrongBook.question_id==item.question_id))
        newly_tracked=contribution is None
        if not contribution:
            contribution=ReviewExamContribution(answer_id=answer.answer_id,active=False,fingerprint='')
            db.add(contribution)
        if not wrong and active:
            wrong=WrongBook(school_id=record.student.school_id,student_id=record.student_id,question_id=item.question_id,
                historical_error_count=0,error_count=1,is_mastered=False)
            db.add(wrong);db.flush()
        if wrong:
            plan=ensure_plan(db,wrong)
            db.info['practice_wrong_sync']=True
            try:
                baseline=wrong.historical_error_count if wrong.historical_error_count is not None else wrong.error_count
                delta=int(active)-int(contribution.active)
                wrong.historical_error_count=max(0,baseline+delta)
                contribution.wrong_id=wrong.wrong_id
                contribution.active=active
                contribution.fingerprint=hashed
                count=db.scalar(select(func.count()).select_from(PracticeWrongContribution).where(
                    PracticeWrongContribution.wrong_id==wrong.wrong_id,PracticeWrongContribution.active.is_(True)))
                wrong.error_count=wrong.historical_error_count+count
                if wrong.error_count==0:wrong.is_mastered=True
                # Do not retain a pointer to an answer that has since become correct.
                if wrong.first_answer_id==answer.answer_id and not active:
                    wrong.first_answer_id=None
                    wrong.first_answer=None
                db.flush()
                previous=list(db.scalars(select(ReviewEvent).where(ReviewEvent.plan_id==plan.plan_id,
                    ReviewEvent.source_key==f'exam:{answer.answer_id}').order_by(ReviewEvent.event_id)))
                reopen = previous[0].payload.get('reopen',True) if previous else newly_tracked
                if not previous and ocr_source and plan.status == 'done' and plan.completed_at and record.taken_at < plan.completed_at:
                    reopen = False
                append(db,plan,f'exam:{answer.answer_id}',len(previous),'error',{'active':active,
                    'reopen':reopen, **({'evidence_time': record.taken_at.isoformat()} if ocr_source else {})})
            finally:
                db.info.pop('practice_wrong_sync',None)
        else:
            contribution.active,contribution.fingerprint=active,hashed
    db.flush()
