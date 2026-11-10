"""Transactional event outbox and current-scope inbox; no external sends."""
from datetime import datetime, timedelta
import secrets
from fastapi import HTTPException
from sqlalchemy import select, or_, and_, cast, String
from ..database import utcnow
from ..models import Account, Student, StudentParentBinding, ReviewPlan, WrongBook
from ..analytics_models import WarningLog
from ..parent_models import PublicState, NotificationEvent, Delivery, Notification, Announcement
from .diagnosis import write_transaction, digest
from .student_evidence import identity
from .parent_evidence import safe, LOCAL


def emit(db, student_id, kind, logical_key, payload, audience='parents'):
    """Caller owns transaction. Public fingerprint changes, never scan timestamps."""
    payload = safe(payload)
    hashed = digest(payload)
    state = db.get(PublicState, logical_key)
    if state and state.fingerprint == hashed:
        return None
    if state is None:
        state = PublicState(key=logical_key, fingerprint=hashed, revision=0)
        db.add(state)
    state.fingerprint, state.revision = hashed, state.revision+1
    event = NotificationEvent(domain_key=f'{logical_key}:{state.revision}', student_id=student_id,
        kind=kind, logical_key=logical_key, source_revision=state.revision, payload=payload)
    db.add(event)
    db.flush()
    student_account = db.scalar(select(Account).where(Account.student_id == student_id,
        Account.role == 'student', Account.status == 'active'))
    if student_account is None:
        return event
    if audience in ('students', 'both'):
        db.add(Delivery(event_id=event.event_id, account_id=student_account.account_id,
            scope_key=f'student:{student_id}', access_epoch=0))
    if audience in ('parents', 'both'):
        for b, account in db.execute(select(StudentParentBinding, Account).join(Account,
                Account.parent_id == StudentParentBinding.parent_id).where(
                StudentParentBinding.student_id == student_id, StudentParentBinding.status == 'active',
                Account.role == 'parent', Account.status == 'active')):
            db.add(Delivery(event_id=event.event_id, account_id=account.account_id, binding_id=b.binding_id,
                access_epoch=b.access_epoch, scope_key=f'binding:{b.binding_id}:{b.access_epoch}'))
    return event


def authorized(db, account, student_id, binding_id, epoch, payload):
    if account is None or account.status != 'active':
        return False
    student = db.get(Student, student_id)
    if student is None or payload.get('class_id') is not None and student.class_id != payload['class_id']:
        return False
    if account.role == 'student':
        return binding_id is None and account.student_id == student_id
    if account.role != 'parent' or binding_id is None:
        return False
    b = db.get(StudentParentBinding, binding_id)
    return bool(b and b.status == 'active' and b.parent_id == account.parent_id and b.student_id == student_id
        and b.access_epoch == epoch and db.scalar(select(Account.account_id).where(
            Account.student_id == student_id, Account.status == 'active', Account.role == 'student')))


def due_count(db, student_id, now=None):
    return len(list(db.scalars(select(ReviewPlan.plan_id).join(WrongBook).where(WrongBook.student_id == student_id,
        WrongBook.is_mastered == False, ReviewPlan.status.in_(('pending', 'overdue')),
        ReviewPlan.next_review_at <= (now or utcnow())))))


WARNING_TITLES = {'no_login': '近期暂无平台正式作答', 'score_drop': '考试表现变化需要关注',
    'high_error_rate': '最近学习内容需要巩固', 'consecutive_low_score': '近期考试需要更多支持'}


def warning_payload(w):
    evidence = w.current_evidence or {}
    facts = {k: evidence[k] for k in ('last_answer_at', 'baseline_at', 'error_count', 'sample_count', 'error_rate',
        'drop_rate', 'threshold_hours') if k in evidence}
    return safe({'title': WARNING_TITLES[w.type], 'body': '可以和孩子聊聊最近的学习内容，选择一小步共同改进。',
        'warning_id': w.warning_id, 'warning_type': w.type, 'level': w.level, 'status': w.status,
        'active': w.condition_active and w.status == 'pending', 'facts': facts,
        'target': {'type': 'report'}, 'source': '任课教师学情检查'})


def emit_warning(db, warning):
    return emit(db, warning.student_id, 'warning', f'warning:{warning.warning_id}', warning_payload(warning))


def current_payload(db, obj):
    payload = dict(obj.payload)
    if obj.kind == 'teacher_plan':
        from ..student_models import StudentPlan
        from .adaptive_practice import relationship_valid
        plan = db.get(StudentPlan, payload.get('plan_id'))
        valid = bool(plan and relationship_valid(db, obj.student_id, plan.created_by_teacher_id))
        payload['available'] = valid
        payload['body'] = payload.get('body', '') if valid else '教师计划的任教范围已失效，不能启用或开始新任务。'
    elif obj.kind == 'warning':
        w = db.get(WarningLog, payload.get('warning_id'))
        if w:
            payload = warning_payload(w)
        else:
            payload = {'title': '学情事项已不可用', 'body': '', 'active': False, 'target': {'type': 'report'}}
    elif obj.kind == 'review_due':
        remaining = due_count(db, obj.student_id)
        payload.update(remaining=remaining, body=f'当前还有 {remaining} 道到期错题待复习' if remaining else '本次到期复习已处理')
    elif obj.kind == 'exam_graded':
        from .student_evidence import exam_data
        r = next((r for r in exam_data(db, obj.student_id) if r['record_id'] == payload.get('record_id')), None)
        if r is None or r['state'] != 'confirmed':
            payload.update(body='结果当前待确认或已不可用', score=None, max_score=None, status='pending')
        else:
            payload.update(score=r['score'], max_score=r['max_score'], status='confirmed')
    return payload


def inbox_query(db, user):
    if user.role not in ('parent', 'student'):
        raise HTTPException(403, '当前角色不可读取学习收件箱')
    identity(db, user, user.role)
    query = select(Notification).join(Student, Student.student_id == Notification.student_id).where(
        Notification.account_id == user.account_id,
        or_(Notification.kind != 'announcement', Notification.payload['class_id'].as_integer() == Student.class_id))
    if user.role == 'student':
        return query.where(Notification.student_id == user.profile_id, Notification.binding_id.is_(None))
    consent = select(StudentParentBinding.binding_id).where(
        StudentParentBinding.binding_id == Notification.binding_id,
        StudentParentBinding.student_id == Notification.student_id,
        StudentParentBinding.parent_id == user.profile_id, StudentParentBinding.status == 'active',
        StudentParentBinding.access_epoch == Notification.access_epoch).exists()
    active_student = select(Account.account_id).where(Account.student_id == Notification.student_id,
        Account.role == 'student', Account.status == 'active').exists()
    return query.where(consent, active_student)


def inbox_rows(db, user, limit=20):
    return list(db.scalars(inbox_query(db, user).order_by(Notification.updated_at.desc(),
        Notification.notification_id.desc()).limit(limit)))


def message_info(db, obj):
    return {'notification_id': obj.notification_id, 'student_id': obj.student_id,
        'child_name': db.get(Student, obj.student_id).display_name, 'kind': obj.kind, 'revision': obj.revision,
        'read': obj.read_revision >= obj.revision, 'created_at': obj.created_at, 'updated_at': obj.updated_at,
        'content': current_payload(db, obj)}


def process_one(factory, now=None):
    now = now or utcnow()
    with factory() as db, write_transaction(db):
        obj = db.scalar(select(Delivery).where(or_(and_(Delivery.state == 'queued', Delivery.next_attempt <= now),
            and_(Delivery.state == 'running', Delivery.lease_until <= now))).order_by(Delivery.delivery_id).limit(1))
        if obj is None:
            return False
        if obj.attempts >= 5:
            obj.state, obj.error, obj.token, obj.lease_until = 'failed', 'delivery_attempts_exhausted', None, None
            return True
        ident, token = obj.delivery_id, secrets.token_hex(16)
        obj.state, obj.token, obj.lease_until = 'running', token, now+timedelta(seconds=60)
        obj.attempts += 1
    try:
        with factory() as db, write_transaction(db):
            obj = db.get(Delivery, ident)
            if obj.state != 'running' or obj.token != token:
                return True
            event, account = db.get(NotificationEvent, obj.event_id), db.get(Account, obj.account_id)
            state = db.get(PublicState, event.logical_key)
            if (not authorized(db, account, event.student_id, obj.binding_id, obj.access_epoch, event.payload)
                    or state is not None and state.revision > event.source_revision):
                obj.state, obj.error = 'cancelled', 'authorization_or_source_changed'
                return True
            notice = db.scalar(select(Notification).where(Notification.account_id == obj.account_id,
                Notification.scope_key == obj.scope_key, Notification.logical_key == event.logical_key))
            if event.kind == 'warning' and not event.payload.get('active') and notice is None:
                obj.state, obj.error = 'cancelled', 'source_cleared_before_delivery'
                return True
            if notice is None:
                notice = Notification(account_id=obj.account_id, student_id=event.student_id, scope_key=obj.scope_key,
                    binding_id=obj.binding_id, access_epoch=obj.access_epoch, logical_key=event.logical_key,
                    kind=event.kind, source_revision=event.source_revision, payload=event.payload,
                    revision=1, read_revision=0, created_at=event.created_at, updated_at=now)
                db.add(notice)
            elif notice.source_revision < event.source_revision:
                notice.payload, notice.source_revision = event.payload, event.source_revision
                notice.revision, notice.updated_at = notice.revision+1, now
            obj.state, obj.error = 'delivered', None
            obj.token, obj.lease_until = None, None
    except Exception as exc:
        with factory() as db, write_transaction(db):
            obj = db.get(Delivery, ident)
            if obj.token == token and obj.state == 'running':
                obj.state = 'failed' if obj.attempts >= 5 else 'queued'
                obj.next_attempt = now+timedelta(seconds=min(300, 5*2**obj.attempts))
                obj.error = type(exc).__name__[:100]
    return True


def enqueue_reviews(factory, now=None):
    now = now or utcnow()
    local = now.astimezone(LOCAL)
    if local.hour < 8:
        return 0
    with factory() as db:
        due = select(ReviewPlan.plan_id).join(WrongBook).where(WrongBook.student_id == Account.student_id,
            WrongBook.is_mastered == False, ReviewPlan.status.in_(('pending', 'overdue')),
            ReviewPlan.next_review_at <= now).exists()
        sent = select(PublicState.key).where(PublicState.key == 'review:'+cast(Account.student_id, String)+':'+local.date().isoformat()).exists()
        ids = list(db.scalars(select(Account.student_id).where(Account.role == 'student', Account.status == 'active',
            due, ~sent).order_by(Account.student_id).limit(100)))
    created = 0
    for student_id in ids:
        with factory() as db, write_transaction(db):
            logical = f'review:{student_id}:{local.date().isoformat()}'
            if db.get(PublicState, logical):
                continue
            count = due_count(db, student_id, now)
            if count:
                emit(db, student_id, 'review_due', logical, {'title': '今天的复习已到期',
                    'body': f'有 {count} 道错题可以复习', 'target': {'type': 'review'},
                    'day': local.date().isoformat()}, 'students')
                created += 1
    return created


def announcement_info(obj):
    return {'announcement_id': obj.announcement_id, 'title': obj.title, 'body': obj.body,
        'class_ids': obj.class_ids, 'audience': obj.audience, 'created_at': obj.created_at}


def publish(db, user, data):
    from .learning_analytics import classes_for
    with write_transaction(db):
        identity(db, user, 'teacher')
        allowed = {c.class_id for c in classes_for(db, user.profile_id)}
        if not set(data.class_ids) <= allowed:
            raise HTTPException(404, '班级不存在或无发布权限')
        hashed = digest(data.model_dump())
        old = db.scalar(select(Announcement).where(Announcement.account_id == user.account_id,
            Announcement.request_key == data.request_key))
        if old:
            if old.request_hash != hashed:
                raise HTTPException(409, '发布标识内容不同')
            return announcement_info(old)
        obj = Announcement(account_id=user.account_id, request_key=data.request_key, request_hash=hashed,
            title=data.title, body=data.body, class_ids=data.class_ids, audience=data.audience)
        db.add(obj)
        db.flush()
        for student in db.scalars(select(Student).where(Student.class_id.in_(data.class_ids))):
            emit(db, student.student_id, 'announcement', f'announcement:{obj.announcement_id}:{student.student_id}',
                {'title': obj.title, 'body': obj.body, 'class_id': student.class_id,
                 'announcement_id': obj.announcement_id, 'target': {'type': 'message'}, 'source': '任课教师公告'}, data.audience)
        return announcement_info(obj)
