"""Parent-only projections and private chat; generic inbox is owner scoped."""
import asyncio
import base64
from datetime import datetime
import json
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, or_, and_
from .api import DB, PositiveID, Limit, Offset
from .auth import Principal, current_user, authenticate_token
from .models import Student, Account
from .parent_models import (Notification, Announcement, WeeklyReport, ParentConversation, ParentRun,
                           ParentMessage, ParentStreamEvent)
from .parent_schemas import Generate, Read, Title, Send, Publish
from .services import parent_access, parent_evidence, parent_reports, parent_assistant, learning_notifications as notices
from .services.student_evidence import identity
from .services.diagnosis import write_transaction, digest

User = Annotated[Principal, Depends(current_user)]


def parent_role(db: DB, user: User):
    identity(db, user, 'parent')


router = APIRouter(prefix='/api/parent', tags=['家长端'], dependencies=[Depends(parent_role)])
inbox_router = APIRouter(tags=['站内通知'])


@router.get('/children')
def children(db: DB, user: User):
    return parent_access.children(db, user)


@router.get('/children/{student_id}/overview')
@router.get('/children/{student_id}/report')
def overview(student_id: PositiveID, db: DB, user: User):
    parent_access.binding(db, user, student_id)
    return parent_evidence.snapshot(db, student_id)


@router.get('/children/{student_id}/weekly-reports')
def weekly_list(student_id: PositiveID, db: DB, user: User, offset: Offset = 0, limit: Limit = 20):
    parent_access.binding(db, user, student_id)
    rows = db.scalars(select(WeeklyReport).where(WeeklyReport.student_id == student_id)
        .order_by(WeeklyReport.week_start.desc()).offset(offset).limit(limit)).all()
    return {'items': [{'report_id': r.report_id, 'week_start': r.week_start} for r in rows],
            'default_week_start': parent_evidence.week_window()[0].date().isoformat()}


@router.get('/children/{student_id}/weekly-reports/{week_start}')
def weekly(student_id: PositiveID, week_start: str, db: DB, user: User):
    parent_access.binding(db, user, student_id)
    return parent_reports.detail(db, student_id, week_start)


@router.post('/children/{student_id}/weekly-reports/{week_start}/generate', status_code=202)
def generate(student_id: PositiveID, week_start: str, data: Generate, request: Request, db: DB, user: User):
    parent_access.binding(db, user, student_id)
    return parent_reports.enqueue(request.app.state.session_factory, student_id, week_start, user, data.request_key)


@router.post('/children/{student_id}/weekly-reports/{week_start}/retry', status_code=202)
def retry(student_id: PositiveID, week_start: str, data: Generate, request: Request, db: DB, user: User):
    parent_access.binding(db, user, student_id)
    return parent_reports.enqueue(request.app.state.session_factory, student_id, week_start, user, data.request_key, retry=True)


@router.get('/children/{student_id}/assignments/{assignment_id}')
def assignment(student_id: PositiveID, assignment_id: PositiveID, db: DB, user: User):
    from .practice_models import PracticeAssignment, PracticeRecipient, PracticeSession
    parent_access.binding(db, user, student_id)
    if not db.scalar(select(PracticeRecipient.recipient_id).where(PracticeRecipient.student_id == student_id,
            PracticeRecipient.assignment_id == assignment_id)):
        raise HTTPException(404, '事项不可用')
    obj = db.get(PracticeAssignment, assignment_id)
    session = db.scalar(select(PracticeSession).where(PracticeSession.assignment_id == assignment_id,
        PracticeSession.student_id == student_id))
    return {'assignment_id': assignment_id, 'created_at': obj.created_at,
        'config': {k: v for k, v in obj.config.items() if k in ('knowledge_points', 'target_count', 'difficulty', 'question_types')},
        'state': session.state if session else 'not_started', 'read_only': True}


@router.get('/children/{student_id}/plans/{plan_id}')
def plan(student_id: PositiveID, plan_id: PositiveID, db: DB, user: User):
    from .student_models import StudentPlan
    parent_access.binding(db, user, student_id)
    obj = db.get(StudentPlan, plan_id)
    if obj is None or not db.scalar(select(Account.account_id).where(Account.account_id == obj.account_id,
            Account.student_id == student_id)) or obj.state not in ('active', 'archived'):
        raise HTTPException(404, '事项不可用')
    content = obj.content or {}
    return {'plan_id': plan_id, 'state': obj.state, 'title': content.get('title'), 'read_only': True,
        'origin': '教师推送' if obj.origin_kind == 'teacher' else '个人AI建议',
        'tasks': [{k: t.get(k) for k in ('day', 'knowledge_point', 'count', 'mode')} for t in content.get('tasks', [])]}


def filtered_query(db, user, child_id=None, unread=False):
    query = notices.inbox_query(db, user)
    if child_id is not None:
        if user.role == 'parent':
            parent_access.binding(db, user, child_id)
        elif child_id != user.profile_id:
            raise HTTPException(404, '内容不存在')
    if child_id is not None:
        query = query.where(Notification.student_id == child_id)
    if unread:
        query = query.where(Notification.read_revision < Notification.revision)
    return query


@inbox_router.get('/notifications/unread-count')
def unread_count(db: DB, user: User, child_id: PositiveID | None = None):
    all_query = filtered_query(db, user, unread=True)
    selected = filtered_query(db, user, child_id, unread=True)
    return {'global_unread': db.scalar(select(func.count()).select_from(all_query.subquery())),
            'filtered_unread': db.scalar(select(func.count()).select_from(selected.subquery()))}


@inbox_router.get('/notifications')
def notifications(db: DB, user: User, child_id: PositiveID | None = None, unread: bool = False,
        cursor: Annotated[str | None, Query(max_length=200)] = None, limit: Limit = 20):
    query = filtered_query(db, user, child_id, unread)
    if cursor:
        try:
            timestamp, ident = json.loads(base64.urlsafe_b64decode(cursor+'='*(-len(cursor)%4)))
            when = datetime.fromisoformat(timestamp)
            if when.tzinfo is None or type(ident) is not int or ident < 1:
                raise ValueError()
            query = query.where(or_(Notification.updated_at < when,
                and_(Notification.updated_at == when, Notification.notification_id < ident)))
        except (ValueError, TypeError, json.JSONDecodeError):
            raise HTTPException(422, '分页位置无效') from None
    rows = list(db.scalars(query.order_by(Notification.updated_at.desc(), Notification.notification_id.desc()).limit(limit+1)))
    page = rows[:limit]
    next_cursor = base64.urlsafe_b64encode(json.dumps([page[-1].updated_at.isoformat(), page[-1].notification_id]).encode()).decode().rstrip('=') if len(rows) > limit else None
    return {'items': [notices.message_info(db, r) for r in page], 'next_cursor': next_cursor}


def notice_guard(db, user, ident):
    obj = db.scalar(notices.inbox_query(db, user).where(Notification.notification_id == ident))
    if obj is None:
        raise HTTPException(404, '消息不存在或授权已撤销')
    return obj


@inbox_router.get('/notifications/{notification_id}')
def notification(notification_id: PositiveID, db: DB, user: User):
    return notices.message_info(db, notice_guard(db, user, notification_id))


@inbox_router.post('/notifications/{notification_id}/read')
def read(notification_id: PositiveID, data: Read, db: DB, user: User):
    with write_transaction(db):
        obj = notice_guard(db, user, notification_id)
        if data.expected_revision > obj.revision:
            raise HTTPException(409, '消息版本无效，请刷新')
        obj.read_revision = max(obj.read_revision, data.expected_revision)
        return {'saved': True, 'revision': obj.revision, 'read': obj.read_revision >= obj.revision}


@inbox_router.get('/notification-announcements')
def announcements(db: DB, user: User, offset: Offset = 0, limit: Limit = 20):
    from .services.learning_analytics import classes_for
    identity(db, user, 'teacher')
    return {'items': [notices.announcement_info(o) for o in db.scalars(select(Announcement)
        .where(Announcement.account_id == user.account_id).order_by(Announcement.announcement_id.desc()).offset(offset).limit(limit))],
        'classes': [{'class_id': c.class_id, 'name': c.name} for c in classes_for(db, user.profile_id)]}


@inbox_router.post('/notification-announcements', status_code=201)
def publish_announcement(data: Publish, db: DB, user: User):
    return notices.publish(db, user, data)


@router.get('/children/{student_id}/conversations')
def conversations(student_id: PositiveID, db: DB, user: User, offset: Offset = 0, limit: Limit = 20):
    b = parent_access.binding(db, user, student_id)
    rows = db.scalars(select(ParentConversation).where(ParentConversation.account_id == user.account_id,
        ParentConversation.student_id == student_id, ParentConversation.binding_id == b.binding_id,
        ParentConversation.access_epoch == b.access_epoch, ParentConversation.deleted == 0)
        .order_by(ParentConversation.conversation_id.desc()).offset(offset).limit(limit))
    return {'items': [{'conversation_id': c.conversation_id, 'title': c.title, 'created_at': c.created_at} for c in rows]}


@router.post('/children/{student_id}/conversations', status_code=201)
def create_conversation(student_id: PositiveID, data: Title, db: DB, user: User):
    with write_transaction(db):
        b = parent_access.binding(db, user, student_id)
        obj = ParentConversation(account_id=user.account_id, student_id=student_id,
            binding_id=b.binding_id, access_epoch=b.access_epoch, title=data.title)
        db.add(obj)
        db.flush()
        return {'conversation_id': obj.conversation_id, 'title': obj.title}


@router.get('/conversations/{conversation_id}')
def get_conversation(conversation_id: PositiveID, db: DB, user: User,
        before: PositiveID | None = None, limit: Limit = 50):
    obj = parent_access.conversation(db, user, conversation_id)
    query = select(ParentMessage).where(ParentMessage.conversation_id == conversation_id)
    if before is not None:
        query = query.where(ParentMessage.message_id < before)
    found = list(db.scalars(query.order_by(ParentMessage.message_id.desc()).limit(limit+1)))
    messages = found[:limit]
    legacy = {m.run_id: parent_assistant.legacy_status(db, m.run_id) for m in messages if m.role == 'assistant'}
    sources = {m.run_id: parent_assistant.source_current(db, user, db.get(ParentRun, m.run_id)) for m in messages if m.role == 'assistant'}
    run = db.scalar(select(ParentRun).where(ParentRun.conversation_id == conversation_id).order_by(ParentRun.run_id.desc()).limit(1))
    return {'conversation_id': obj.conversation_id, 'title': obj.title,
        'messages': [{'message_id': m.message_id, 'run_id': m.run_id, 'role': m.role,
                      'text': ('旧回复包含需重新核查的内容。' if m.role == 'assistant' and legacy.get(m.run_id, (False, False))[1]
                               else '原结果的依据或授权已变化，请重新查询。' if m.role == 'assistant' and not sources.get(m.run_id, False) else m.text),
                      'legacy_unreviewed': bool(m.role == 'assistant' and legacy.get(m.run_id, (False, False))[0])} for m in reversed(messages)],
        'next_before': messages[-1].message_id if len(found) > limit else None,
        'run': parent_assistant.run_info(run) if run else None,
        'last_sequence': (db.scalar(select(func.max(ParentStreamEvent.sequence)).where(ParentStreamEvent.run_id == run.run_id)) or 0) if run else 0}


@router.delete('/conversations/{conversation_id}', status_code=204)
def delete_conversation(conversation_id: PositiveID, db: DB, user: User):
    with write_transaction(db):
        obj = parent_access.conversation(db, user, conversation_id)
        obj.deleted = 1
        for run in db.scalars(select(ParentRun).where(ParentRun.conversation_id == conversation_id, ParentRun.state.in_(('queued', 'running')))):
            run.state, run.error = 'cancelled', '会话已删除'


@router.post('/conversations/{conversation_id}/messages', status_code=202)
def send(conversation_id: PositiveID, data: Send, db: DB, user: User):
    from .student_api import allowed
    with write_transaction(db):
        parent_access.conversation(db, user, conversation_id)
        hashed = digest([conversation_id, data.text])
        old = db.scalar(select(ParentRun).where(ParentRun.account_id == user.account_id, ParentRun.request_key == data.request_key))
        if old:
            if old.request_hash != hashed:
                raise HTTPException(409, '发送标识内容不同')
            return parent_assistant.run_info(old)
        if db.scalar(select(ParentRun.run_id).where(ParentRun.conversation_id == conversation_id, ParentRun.state.in_(('queued', 'running')))):
            raise HTTPException(409, '请等待当前回复或先取消')
        pending = db.scalar(select(func.count()).select_from(ParentRun).where(ParentRun.account_id == user.account_id, ParentRun.state == 'queued'))
        total = db.scalar(select(func.count()).select_from(ParentRun).where(ParentRun.state == 'queued'))
        if pending >= 2 or total >= 100 or not allowed(db, f'parent-chat:{user.account_id}', 10, True):
            raise HTTPException(429, '请求较多，请稍后重试', headers={'Retry-After': '60'})
        run = ParentRun(account_id=user.account_id, conversation_id=conversation_id, request_key=data.request_key,
            request_hash=hashed, text=data.text, auth_version=user.token_version, state='queued')
        db.add(run)
        db.flush()
        db.add(ParentMessage(conversation_id=conversation_id, run_id=run.run_id, role='user', text=data.text))
        return parent_assistant.run_info(run)


def run_guard(db, user, ident):
    identity(db, user, 'parent')
    obj = db.get(ParentRun, ident)
    if obj is None or obj.account_id != user.account_id:
        raise HTTPException(404, '运行不存在')
    parent_access.conversation(db, user, obj.conversation_id)
    return obj


@router.post('/runs/{run_id}/cancel')
def cancel(run_id: PositiveID, db: DB, user: User):
    with write_transaction(db):
        run = run_guard(db, user, run_id)
        if run.state in ('queued', 'running'):
            run.state, run.error = 'cancelled', '已取消'
            parent_assistant.event(db, run, 'done', parent_assistant.run_info(run))
        return parent_assistant.run_info(run)


@router.get('/runs/{run_id}/events')
def stream(run_id: PositiveID, request: Request, db: DB, user: User,
        after: Annotated[int, Query(ge=0, le=2**31-1)] = 0):
    run_guard(db, user, run_id)
    from .services.event_stream import event_cursor
    after = event_cursor(request, after)
    factory = request.app.state.session_factory
    token = request.headers['authorization'].split()[1]
    async def events():
        cursor = after
        while not await request.is_disconnected():
            try:
                current = authenticate_token(token, request.app.state.auth_settings, factory)
                with factory() as session:
                    run = run_guard(session, current, run_id)
                    if not parent_assistant.source_current(session, current, run):
                        raise HTTPException(409, '原结果的依据或授权已变化')
                    if parent_assistant.legacy_status(session, run_id)[1]:
                        raise HTTPException(409, '旧回复包含需重新核查的内容')
                    # At most one piece per authorization check, including replay.
                    item = session.scalar(select(ParentStreamEvent).where(ParentStreamEvent.run_id == run_id,
                        ParentStreamEvent.sequence > cursor).order_by(ParentStreamEvent.sequence).limit(1))
                    terminal = run.state not in ('queued', 'running')
                    result = (item.sequence, item.kind, item.data) if item else None
            except HTTPException:
                yield 'event: error\ndata: {"message":"登录或授权已失效"}\n\n'
                return
            if result:
                cursor, kind, value = result
                yield f'id: {cursor}\nevent: {kind}\ndata: '+json.dumps(value, ensure_ascii=False, default=str)+'\n\n'
            elif terminal:
                return
            else:
                yield ': heartbeat\n\n'
                await asyncio.sleep(.3)
    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


router.include_router(inbox_router)
