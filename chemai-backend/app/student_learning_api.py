"""Student-owned tutor, attachments and actionable personal plans."""
import asyncio
import io
import json
import uuid
from typing import Annotated
from PIL import Image
from fastapi import APIRouter, UploadFile, File, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy import select, func
from .api import DB, PositiveID, Offset, Limit
from .student_api import User, own
from .student_schemas import Title, Send, AttachmentEdit, PlanCreate, Activate, Version
from .student_models import StudentConversation, StudentRun, StudentMessage, StudentChatEvent, StudentAttachment, StudentPlan, StudentPlanLink
from .models import Student, ReviewPlan
from .practice_models import PracticeSession, PracticeAssignment, PracticeRecipient, PracticeItem, PracticeAnswer
from .services import adaptive_practice as practice, spaced_review as review
from .services.student_evidence import identity, report
from .services.student_tasks import event, attachment_path
from .services.diagnosis import write_transaction, digest

router = APIRouter(prefix='/api/student', tags=['学生学习服务'])


def new_run(db, user, kind, key, client, payload, conversation_id=None):
    fingerprint = digest({'kind': kind, 'client': client, 'conversation_id': conversation_id})
    existing = db.scalar(select(StudentRun).where(StudentRun.account_id == user.account_id, StudentRun.request_key == key))
    if existing:
        if existing.request_hash != fingerprint:
            raise HTTPException(409, '请求标识已用于不同内容')
        return existing, False
    if conversation_id and db.scalar(select(StudentRun.run_id).where(StudentRun.conversation_id == conversation_id, StudentRun.state.in_(['pending', 'running']))):
        raise HTTPException(409, '当前对话仍在回答，请先停止或等待')
    obj = StudentRun(account_id=user.account_id, kind=kind, request_key=key, request_hash=fingerprint,
        payload=jsonable_encoder(payload), auth_version=user.token_version, conversation_id=conversation_id)
    db.add(obj)
    db.flush()
    if kind == 'chat':
        from .agent.gateway import consume
        consume(db, user)
        obj.protocol_version = 2
    event(db, obj, 'accepted', {'run_id': obj.run_id, 'protocol_version': obj.protocol_version or 1})
    return obj, True


def run_info(run):
    return {'run_id': run.run_id, 'state': run.state, 'error': run.error}


@router.get('/conversations')
def conversations(db: DB, user: User, offset: Offset=0, limit: Limit=20):
    identity(db, user)
    rows = db.scalars(select(StudentConversation).where(StudentConversation.account_id == user.account_id,
        StudentConversation.deleted == 0).order_by(StudentConversation.conversation_id.desc())).all()
    return {'items': [{'conversation_id': r.conversation_id, 'title': r.title} for r in rows[offset:offset+limit]], 'total': len(rows)}


@router.post('/conversations', status_code=201)
def create_conversation(data: Title, db: DB, user: User):
    with write_transaction(db):
        identity(db, user)
        obj = StudentConversation(account_id=user.account_id, title=data.title)
        db.add(obj)
    return {'conversation_id': obj.conversation_id, 'title': obj.title}


def conversation_guard(db, user, ident):
    obj = own(db, StudentConversation, ident, user)
    if obj.deleted:
        raise HTTPException(404, '对话不存在')
    return obj


def visible_tool(db, user, name, result, *, legacy=False):
    if not result:
        return {}
    from .agent.tools.content_registry import visible
    from .agent.tools.content_access import StudentContext
    value = visible(StudentContext(db, user, None), name, result.get('result'))
    if legacy and name in ('chemistry_tutor', 'explain_concept', 'simulate_experiment', 'draw_molecule',
                            'step_by_step_solve', 'check_answer', 'summarize_session', 'weekly_digest', 'web_search'):
        from .agent.guard import obviously_unsafe
        if obviously_unsafe({'guidance': result.get('guidance'), 'result': value}):
            value = None
    if value is not None:
        from .agent.tools.student import observation_current
        try:
            if not observation_current(db, user, name, value):
                value = None
        except HTTPException:
            value = None
    return result if value is not None else {'status': 'forbidden', 'title': result.get('title', name),
        'guidance': '原结果的依据或授权已变化，请重新查询', 'result': {}}


def visible_run_source(db, user, run):
    """Recheck the actual sources before replaying generated assistant text."""
    from .agent.context import resolve
    from .student_models import StudentToolInvocation
    try:
        reference = (run.payload or {}).get('learning_context')
        if reference:
            resolve(db, user, reference)
        legacy = run.state not in ('pending', 'running') and not (run.result or {}).get('policy_version')
        for call in db.scalars(select(StudentToolInvocation).where(StudentToolInvocation.run_id == run.run_id)):
            if call.result and call.result.get('result'):
                if visible_tool(db, user, call.name, call.result, legacy=legacy).get('status') == 'forbidden':
                    return False
        return True
    except HTTPException:
        return False


def legacy_unsafe_text(db, run):
    from .agent.guard import obviously_unsafe
    if (run.result or {}).get('policy_version'):
        return False
    text = db.scalar(select(StudentMessage.text).where(StudentMessage.run_id == run.run_id,
                                                        StudentMessage.role == 'assistant')) or ''
    return obviously_unsafe(text)


@router.get('/conversations/{conversation_id}')
def conversation(conversation_id: PositiveID, db: DB, user: User):
    obj = conversation_guard(db, user, conversation_id)
    messages = db.scalars(select(StudentMessage).where(StudentMessage.conversation_id == conversation_id).order_by(StudentMessage.message_id)).all()
    runs = db.scalars(select(StudentRun).where(StudentRun.conversation_id == conversation_id).order_by(StudentRun.run_id)).all()
    from .student_models import StudentToolInvocation
    calls = db.scalars(select(StudentToolInvocation).join(StudentRun).where(
        StudentRun.conversation_id == conversation_id).order_by(StudentToolInvocation.invocation_id)).all()
    cursors = {str(r.run_id): db.scalar(select(func.max(StudentChatEvent.sequence)).where(StudentChatEvent.run_id == r.run_id)) or 0 for r in runs}
    displays = db.scalars(select(StudentChatEvent).join(StudentRun).where(
        StudentRun.conversation_id == conversation_id, StudentChatEvent.kind.in_(['navigate', 'tool_result']))
        .order_by(StudentChatEvent.event_id)).all()
    run_states = {r.run_id: r.state for r in runs}
    visible_sources = {r.run_id: visible_run_source(db, user, r) for r in runs}
    legacy_runs = {r.run_id: r.state not in ('pending', 'running') and not (r.result or {}).get('policy_version') for r in runs}
    unsafe_legacy = {r.run_id: legacy_unsafe_text(db, r) for r in runs if legacy_runs[r.run_id]}
    return {'conversation_id': conversation_id, 'title': obj.title, 'event_cursors': cursors,
        'display_events': [{'kind': e.kind, 'run_id': e.run_id, **e.data} for e in displays if not e.data.get('tool_call_id')],
        'tool_invocations': [{'run_id': c.run_id, 'tool_call_id': c.tool_call_id, 'name': c.name,
            'step': c.step, 'state': ('interrupted' if c.state == 'started' and run_states[c.run_id] not in ('pending', 'running') else c.state), **visible_tool(db, user, c.name, c.result, legacy=legacy_runs.get(c.run_id, False))} for c in calls],
        'messages': [{'message_id': m.message_id, 'role': m.role,
                      'text': ('旧回复包含需重新核查的内容。' if m.role == 'assistant' and unsafe_legacy.get(m.run_id)
                               else m.text if m.role != 'assistant' or visible_sources.get(m.run_id)
                               else '原结果的依据或授权已变化，请重新查询。'),
                      'legacy_unreviewed': bool(m.role == 'assistant' and legacy_runs.get(m.run_id)),
                      'run_id': m.run_id} for m in messages],
        'runs': [run_info(r) for r in runs]}


@router.patch('/conversations/{conversation_id}')
def rename(conversation_id: PositiveID, data: Title, db: DB, user: User):
    with write_transaction(db):
        obj = conversation_guard(db, user, conversation_id)
        obj.title = data.title
    return {'title': obj.title}


@router.delete('/conversations/{conversation_id}', status_code=204)
def delete_conversation(conversation_id: PositiveID, db: DB, user: User):
    with write_transaction(db):
        obj = conversation_guard(db, user, conversation_id)
        obj.deleted = 1
        for run in db.scalars(select(StudentRun).where(StudentRun.conversation_id == conversation_id, StudentRun.state.in_(['pending', 'running']))):
            run.state = 'cancelled'


@router.post('/conversations/{conversation_id}/messages', status_code=202)
def send(conversation_id: PositiveID, data: Send, db: DB, user: User):
    with write_transaction(db):
        conversation_guard(db, user, conversation_id)
        text = data.text
        if data.attachment_id:
            attachment = own(db, StudentAttachment, data.attachment_id, user)
            if attachment.state != 'confirmed':
                raise HTTPException(409, '请先核对并确认图片文字')
            text += '\n学生已核对的图片文字（仅供参考）：\n'+attachment.text
        from .agent.context import resolve
        reference = data.learning_context.model_dump() if data.learning_context else None
        if reference:
            resolved = resolve(db, user, reference)
            reference = resolved['reference']
        fingerprint = data.model_dump()
        if data.tool_intent is None:
            fingerprint.pop('tool_intent', None)
        if data.attachment_id:
            fingerprint['attachment_revision'] = attachment.revision
        run, fresh = new_run(db, user, 'chat', data.request_key, fingerprint,
            {'text': text, 'learning_context': reference, **({'tool_intent': data.tool_intent} if data.tool_intent else {})}, conversation_id)
        if fresh:
            db.add(StudentMessage(account_id=user.account_id, conversation_id=conversation_id, run_id=run.run_id, role='user', text=text))
            db.add(StudentMessage(account_id=user.account_id, conversation_id=conversation_id, run_id=run.run_id, role='assistant', text=''))
    return run_info(run)


@router.post('/chat-runs/{run_id}/cancel')
def cancel(run_id: PositiveID, db: DB, user: User):
    with write_transaction(db):
        run = own(db, StudentRun, run_id, user)
        if run.state in ('pending', 'running'):
            run.state = 'cancelled'
            event(db, run, 'done', {'state': 'cancelled'})
    return run_info(run)


def event_cursor(request, after):
    raw = request.headers.get('last-event-id')
    if after < 0 or after > 2**31-1:
        raise HTTPException(422, '事件序号无效')
    if raw is not None:
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) > 2**31-1:
            raise HTTPException(422, '事件序号无效')
        after = max(after, int(raw))
    return after


@router.get('/chat-runs/{run_id}/events')
def events(run_id: PositiveID, request: Request, db: DB, user: User, after: int = 0):
    run = own(db, StudentRun, run_id, user)
    after = event_cursor(request, after)
    if run.conversation_id:
        conversation_guard(db, user, run.conversation_id)
    factory = db.bind
    from .database import make_session_factory
    sessions = make_session_factory(factory)
    async def generate():
        cursor = after
        while True:
            with sessions() as read:
                try:
                    identity(read, user)
                    obj = own(read, StudentRun, run_id, user)
                    if obj.conversation_id:
                        conversation_guard(read, user, obj.conversation_id)
                    if not visible_run_source(read, user, obj):
                        raise HTTPException(404, '原结果的依据或授权已变化')
                    if legacy_unsafe_text(read, obj):
                        raise HTTPException(409, '旧回复包含需重新核查的内容')
                except HTTPException:
                    yield 'event: error\ndata: '+json.dumps({'message': '访问资格已失效', 'status': 401}, ensure_ascii=False)+'\n\n'
                    return
                rows = read.scalars(select(StudentChatEvent).where(StudentChatEvent.run_id == run_id, StudentChatEvent.sequence > cursor).order_by(StudentChatEvent.sequence).limit(100)).all()
                terminal = obj.state not in ('pending', 'running')
                legacy = obj.state not in ('pending', 'running') and not (obj.result or {}).get('policy_version')
                payloads = [(r.sequence, r.kind, {**r.data, **visible_tool(read, user, r.data.get('name'), r.data, legacy=legacy)} if r.kind == 'tool_result' else r.data) for r in rows]
            for sequence, kind, data in payloads:
                cursor = sequence
                yield f'id: {sequence}\nevent: {kind}\ndata: '+json.dumps({'run_id': run_id, 'event_id': sequence, **data}, ensure_ascii=False)+'\n\n'
            if terminal and len(payloads) < 100:
                return
            yield ': heartbeat\n\n'
            await asyncio.sleep(0.5)
    return StreamingResponse(generate(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


@router.post('/attachments', status_code=202)
def upload(db: DB, user: User, file: Annotated[UploadFile, File()]):
    identity(db, user)
    raw = file.file.read(5*1024*1024+1)
    if not raw or len(raw) > 5*1024*1024:
        raise HTTPException(422, '照片为空或超过5MiB')
    try:
        with Image.open(io.BytesIO(raw)) as image:
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            suffix = '.jpg' if image.format == 'JPEG' else '.png' if image.format == 'PNG' else None
            if not suffix or image.width*image.height > 25000000 or getattr(image, 'n_frames', 1) != 1:
                raise ValueError()
    except Exception:
        raise HTTPException(422, '请上传有效的单帧JPEG/PNG照片（最多2500万像素）') from None
    key = uuid.uuid4().hex+suffix
    path = attachment_path(key)
    path.write_bytes(raw)
    try:
        with write_transaction(db):
            identity(db, user)
            obj = StudentAttachment(account_id=user.account_id, storage_key=key)
            db.add(obj); db.flush()
            new_run(db, user, 'attachment', 'attachment:'+str(obj.attachment_id), {'id': obj.attachment_id},
                    {'attachment_id': obj.attachment_id, 'storage_key': key})
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {'attachment_id': obj.attachment_id, 'state': obj.state}


@router.get('/attachments/{attachment_id}')
def attachment(attachment_id: PositiveID, db: DB, user: User):
    obj = own(db, StudentAttachment, attachment_id, user)
    return {'attachment_id': attachment_id, 'state': obj.state, 'text': obj.text, 'raw_text': obj.raw_text, 'revision': obj.revision, 'error': obj.error}


@router.get('/attachments/{attachment_id}/preview')
def preview(attachment_id: PositiveID, db: DB, user: User):
    obj = own(db, StudentAttachment, attachment_id, user)
    return FileResponse(attachment_path(obj.storage_key), headers={'Cache-Control': 'no-store'})


@router.patch('/attachments/{attachment_id}')
def confirm_attachment(attachment_id: PositiveID, data: AttachmentEdit, db: DB, user: User):
    with write_transaction(db):
        obj = own(db, StudentAttachment, attachment_id, user)
        if obj.revision != data.expected_revision or obj.state == 'pending':
            raise HTTPException(409, '图片正在处理或版本已变化')
        obj.text, obj.state, obj.revision = data.text, 'confirmed' if data.confirmed else 'review', obj.revision+1
    return attachment(attachment_id, db, user)


def plan_info(db, obj):
    links = db.scalars(select(StudentPlanLink).where(StudentPlanLink.plan_id == obj.plan_id)).all()
    states = {}
    for link in links:
        session = db.get(PracticeSession, link.session_id)
        count = db.scalar(select(func.count()).select_from(PracticeAnswer).join(PracticeItem).where(
            PracticeItem.session_id == session.session_id, PracticeAnswer.state == 'confirmed'))
        target = next((t['count'] for t in obj.content['tasks'] if 'd'+str(t['day']) == link.task_key), session.target_count)
        states[link.task_key] = {'session_id': session.session_id,
            'confirmed_count': count, 'target_count': target,
            'state': 'completed' if session.state == 'completed' and count >= target else session.state if session.state != 'completed' else 'partial'}
    run = db.get(StudentRun, obj.run_id) if obj.run_id else None
    from .models import Teacher, Account
    teacher = db.get(Teacher, obj.created_by_teacher_id) if obj.created_by_teacher_id else None
    executable = obj.origin_kind != 'teacher' or practice.relationship_valid(
        db, db.get(Account, obj.account_id).student_id, obj.created_by_teacher_id)
    return {'plan_id': obj.plan_id, 'state': obj.state, 'revision': obj.revision, 'content': obj.content,
            'basis': obj.basis, 'origin': '教师推送' if obj.origin_kind == 'teacher' else '个人AI建议',
            'origin_kind': obj.origin_kind, 'teacher_name': teacher.display_name if teacher else None,
            'executable': executable, 'created_at': obj.created_at, 'tasks': states,
            'error': run.error if run else None if executable else '教师计划的任教范围已失效，不能启用或开始新任务'}


@router.get('/plans')
def plans(db: DB, user: User, offset: Offset=0, limit: Limit=20):
    identity(db, user)
    rows = db.scalars(select(StudentPlan).where(StudentPlan.account_id == user.account_id).order_by(StudentPlan.plan_id.desc())).all()
    return {'items': [plan_info(db, p) for p in rows[offset:offset+limit]], 'total': len(rows)}


@router.post('/plans', status_code=202)
def create_plan(data: PlanCreate, db: DB, user: User):
    from .review_api import due, visible
    from .practice_api import contexts
    with write_transaction(db):
        identity(db, user)
        if not practice.relationship_valid(db, user.profile_id, data.teacher_id, user.school_id):
            raise HTTPException(404, '请选择有效的负责复核教师')
        stats = report(db, user.profile_id, 'all')
        due_rows = due(db, user, 0, 100)['items']
        wrongs = [w for w in visible(db, user) if not w.is_mastered and w.question.teacher_id == data.teacher_id]
        assignments = db.scalars(select(PracticeRecipient.assignment_id).join(PracticeAssignment).where(
            PracticeRecipient.student_id == user.profile_id, PracticeAssignment.teacher_id == data.teacher_id)).all()
        sources = {'review': [r['plan_id'] for r in due_rows if db.get(ReviewPlan, r['plan_id']).wrong_entry.question.teacher_id == data.teacher_id],
                   'reinforcement': [w.wrong_id for w in wrongs], 'assignment': list(assignments)}
        source_details = {'review': {str(r['plan_id']): {'knowledge_points': r['question']['knowledge_points'], 'count': 1}
                          for r in due_rows if r['plan_id'] in sources['review']},
            'reinforcement': {str(w.wrong_id): {'knowledge_points': w.question.knowledge_points, 'count': 3} for w in wrongs},
            'assignment': {str(a): db.get(PracticeAssignment, a).config for a in assignments}}
        basis = {'basis_hash': stats['basis_hash'], 'mastery': stats['mastery'], 'teacher_id': data.teacher_id,
                 'evidence_updated_at': stats['updated_at'], 'has_evidence': any(m['sample_count'] for m in stats['by_source'].values()),
                 'knowledge_points': data.knowledge_points, 'sources': sources, 'source_details': source_details}
        run, fresh = new_run(db, user, 'plan', data.request_key, data.model_dump(), basis)
        if fresh:
            obj = StudentPlan(account_id=user.account_id, run_id=run.run_id, basis_hash=stats['basis_hash'], basis=jsonable_encoder(basis))
            db.add(obj); db.flush()
        else:
            obj = db.scalar(select(StudentPlan).where(StudentPlan.run_id == run.run_id))
    return plan_info(db, obj)


@router.get('/plans/{plan_id}')
def plan(plan_id: PositiveID, db: DB, user: User):
    return plan_info(db, own(db, StudentPlan, plan_id, user))


@router.post('/plans/{plan_id}/retry')
def retry_plan(plan_id: PositiveID, db: DB, user: User):
    with write_transaction(db):
        obj = own(db, StudentPlan, plan_id, user)
        if obj.origin_kind == 'teacher':
            raise HTTPException(409, '教师推送计划请联系教师更新，不能由学生重生成')
        run = db.get(StudentRun, obj.run_id)
        if run.state not in ('failed', 'interrupted', 'cancelled'):
            raise HTTPException(409, '当前计划不需要重试')
        run.state, run.token, run.error = 'pending', None, None
        run.auth_version = user.token_version
        obj.state = 'generating'
    return plan_info(db, obj)


@router.post('/plans/{plan_id}/activate')
def activate(plan_id: PositiveID, data: Activate, db: DB, user: User):
    with write_transaction(db):
        obj = own(db, StudentPlan, plan_id, user)
        if obj.origin_kind == 'teacher':
            from .agent.tools.plan_tools import teacher_plan_current
            teacher_plan_current(db, obj, check_basis=obj.state != 'active')
        if obj.state == 'active' and obj.revision == data.expected_revision+1:
            return plan_info(db, obj)
        if obj.state != 'draft' or obj.revision != data.expected_revision or (obj.origin_kind != 'teacher' and obj.basis_hash != report(db, user.profile_id, 'all')['basis_hash']):
            raise HTTPException(409, '计划依据或版本已变化，请重新预览生成')
        active = db.scalars(select(StudentPlan).where(StudentPlan.account_id == user.account_id, StudentPlan.state == 'active')).all()
        if active and not data.replace_current:
            raise HTTPException(409, '已有活动计划，请明确确认替换')
        for previous in active:
            previous.state = 'archived'
        obj.state, obj.revision = 'active', obj.revision+1
    return plan_info(db, obj)


@router.post('/plans/{plan_id}/tasks/{task_key}/start')
def start_task(plan_id: PositiveID, task_key: str, db: DB, user: User):
    from .practice_api import new_session, assignment_guard
    from .services.wrong_question_training import create_training
    from .review_api import plan_guard
    with write_transaction(db):
        obj = own(db, StudentPlan, plan_id, user)
        if obj.origin_kind == 'teacher':
            from .agent.tools.plan_tools import teacher_plan_current
            teacher_plan_current(db, obj)
        if obj.state != 'active':
            raise HTTPException(409, '请先确认活动计划')
        task = next((t for t in obj.content['tasks'] if 'd'+str(t['day']) == task_key), None)
        if task is None:
            raise HTTPException(404, '计划任务不存在')
        link = db.scalar(select(StudentPlanLink).where(StudentPlanLink.plan_id == plan_id, StudentPlanLink.task_key == task_key))
        if link:
            session = db.get(PracticeSession, link.session_id)
            practice.guard(db, user, session.session_id)
            return {'session_id': link.session_id}
        key, teacher = f'plan:{plan_id}:{task_key}', obj.basis['teacher_id']
        if not practice.relationship_valid(db, user.profile_id, teacher, user.school_id):
            raise HTTPException(409, '计划教师范围已失效')
        if task['mode'] == 'adaptive':
            session = new_session(db, user, teacher, {'knowledge_points': [task['knowledge_point']],
                'question_types': ['choice', 'fill_blank', 'calculation', 'experiment'], 'target_count': task['count']}, key)
        elif task['mode'] == 'assignment':
            assignment = assignment_guard(db, user, task['source_id'])
            if assignment.teacher_id != teacher:
                raise HTTPException(409, '任务教师与计划不一致')
            session = new_session(db, user, teacher, assignment.config, 'assignment:'+str(assignment.assignment_id), assignment.assignment_id)
        elif task['mode'] == 'review':
            wrong = plan_guard(db, user, task['source_id'], True)
            if wrong.question.teacher_id != teacher or task['knowledge_point'] not in wrong.question.knowledge_points:
                raise HTTPException(409, '复习题源与计划范围不一致')
            session = review.start_review(db, wrong, key, review.plan_info(db, wrong)['revision'])
        else:
            wrong = review.authorized_wrong(db, user, task['source_id'], True)
            if wrong.question.teacher_id != teacher or task['knowledge_point'] not in wrong.question.knowledge_points:
                raise HTTPException(409, '强化题源与计划范围不一致')
            session = create_training(db, wrong, key, review.plan_info(db, wrong)['revision'])
        db.add(StudentPlanLink(plan_id=plan_id, task_key=task_key, session_id=session.session_id))
    return {'session_id': session.session_id}
