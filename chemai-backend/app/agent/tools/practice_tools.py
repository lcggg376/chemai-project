"""Complete-roster previews; leased pure computation, one atomic approved publish."""
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4
import threading
from sqlalchemy import select, func, or_
from fastapi import HTTPException
from ...auth import load_principal
from ...database import utcnow, make_session_factory
from ...models import Account, Student
from ...services.diagnosis import write_transaction
from ...services.practice_assignments import preview_student, publish, preview_snapshot
from ...services.learning_plans import teacher_basis
from ..management_models import PracticePreview, PreviewStudent
from ..tool_models import ToolRun, ToolAction
from .common import Context, identity, digest
from .management_access import resolve, people, teacher_student, student_view
from .mutations import new_action


def roster(ctx, row):
    ids = list(ctx.db.scalars(select(PreviewStudent.student_id).where(PreviewStudent.preview_id == row.preview_id).order_by(PreviewStudent.student_id)))
    for ident in ids:
        teacher_student(ctx.db, ctx.user, ident)
    if row.whole_class:
        current = sorted(s.student_id for s in people(ctx.db, ctx.user) if s.class_id == row.class_id)
        if current != ids:
            raise HTTPException(409, '班级名册已变化，请重新预览')
    if row.class_id and any(ctx.db.get(Student, i).class_id != row.class_id for i in ids):
        raise HTTPException(409, '目标学生已离开原班级')
    return ids


def own_preview(ctx, ident):
    identity(ctx.db, ctx.user)
    row = ctx.db.get(PracticePreview, ident)
    if row is None or row.account_id != ctx.user.account_id:
        raise HTTPException(404, '练习预览不存在')
    run = ctx.db.get(ToolRun, row.run_id)
    if run.auth_version != ctx.user.token_version:
        raise HTTPException(409, '预览所属登录已失效')
    roster(ctx, row)
    return row


def view(ctx, row, offset=0, limit=20):
    rows = ctx.db.scalars(select(PreviewStudent).where(PreviewStudent.preview_id == row.preview_id)
        .order_by(PreviewStudent.student_id).offset(offset).limit(limit)).all()
    completed = ctx.db.scalar(select(func.count()).select_from(PreviewStudent).where(
        PreviewStudent.preview_id == row.preview_id, PreviewStudent.basis_hash.is_not(None)))
    action = ctx.db.get(ToolAction, row.action_id) if row.action_id else None
    return {'state': 'pending' if row.state == 'ready' else row.state,
        'code': row.error, 'preview_id': row.preview_id, 'config': row.config,
        'recipient_count': row.recipient_count, 'completed_count': completed,
        'students': [{'student': student_view(ctx.db.get(Student, r.student_id)), 'parameters': r.parameters,
                      'basis_hash': r.basis_hash} for r in rows],
        'action_id': row.action_id, 'expires_at': action.expires_at.isoformat() if action else None,
        'detail_path': '/api/agent/practice-previews/'+row.preview_id,
        'total': row.recipient_count, 'offset': offset, 'limit': limit,
        'next_offset': offset+limit if offset+limit < row.recipient_count else None}


def parameters(ctx, ident, config):
    s = teacher_student(ctx.db, ctx.user, ident)
    params = preview_student(ctx.db, ctx.user, ident, config)
    basis = teacher_basis(ctx.db, ctx.user, s, config['knowledge_points'])
    return params, digest({'parameters': params, 'basis': basis['basis_hash']})


def snapshot(ctx, row, fresh=False):
    ids = roster(ctx, row)
    values = []
    for ident in ids:
        item = ctx.db.get(PreviewStudent, (row.preview_id, ident))
        if item.basis_hash is None:
            raise HTTPException(409, '逐生预览尚未完成')
        hashed = parameters(ctx, ident, row.config)[1] if fresh else item.basis_hash
        values.append((ident, hashed))
    return {'preview_id': row.preview_id, 'class_id': row.class_id, 'whole_class': row.whole_class,
            'config': row.config, 'students': values}


def assign_adaptive_practice(ctx, args):
    classroom = student = None
    if args.class_id or args.class_name or args.student_id or args.student_name:
        student, classroom, error = resolve(ctx, args, allow_class=True)
        if error:
            return error
    ids = args.student_ids or ([student.student_id] if student else
        [s.student_id for s in people(ctx.db, ctx.user) if classroom and s.class_id == classroom.class_id])
    ids = sorted(set(ids))
    if not ids:
        return {'state': 'not_found', 'code': 'missing_prerequisites'}
    if student and args.student_ids and ids != [student.student_id]:
        raise HTTPException(409, '单生定位与接收者集合不一致')
    class_id = classroom.class_id if classroom else None
    for ident in ids:
        s = teacher_student(ctx.db, ctx.user, ident)
        if class_id and s.class_id != class_id:
            raise HTTPException(404, '目标不在指定班级')
    config = {'knowledge_points': args.knowledge_points, 'target_count': args.question_count, 'question_types': args.question_types}
    with write_transaction(ctx.db):
        ctx.guard()
        # Resolve the roster again under the writer, before freezing any recipient.
        if classroom and not args.student_ids and not student:
            current = sorted(s.student_id for s in people(ctx.db, ctx.user) if s.class_id == class_id)
            if current != ids:
                raise HTTPException(409, '班级名册变化，请重试')
        row = PracticePreview(preview_id=str(uuid4()), account_id=ctx.user.account_id,
            run_id=ctx.run_id, class_id=class_id, whole_class=int(bool(classroom and not args.student_ids and not student)),
            config=config, recipient_count=len(ids))
        ctx.db.add(row)
        ctx.db.flush()
        for ident in ids:
            teacher_student(ctx.db, ctx.user, ident)
            ctx.db.add(PreviewStudent(preview_id=row.preview_id, student_id=ident))
        ident = row.preview_id
    if len(ids) <= 50:
        process_one(make_session_factory(ctx.db.get_bind()), ident)
    return view(ctx, own_preview(ctx, ident), args.offset, args.limit)


def process_one(factory, ident=None):
    """Lease one batch of read-only ZPD work; resume only uncomputed rows."""
    # An empty scheduler must not compete with request transactions for SQLite's
    # writer. This scan is advisory; the leased state is rechecked below.
    available = select(PracticePreview.preview_id).where(or_(PracticePreview.state == 'preparing',
        (PracticePreview.state == 'running') & (PracticePreview.lease_until < utcnow())))
    if ident:
        available = available.where(PracticePreview.preview_id == ident)
    with factory() as scan:
        if scan.scalar(available.limit(1)) is None:
            return False
    token = str(uuid4())
    with factory() as db, write_transaction(db):
        query = select(PracticePreview).where(or_(PracticePreview.state == 'preparing',
            (PracticePreview.state == 'running') & (PracticePreview.lease_until < utcnow())))
        if ident:
            query = query.where(PracticePreview.preview_id == ident)
        row = db.scalar(query.order_by(PracticePreview.created_at).limit(1))
        if row is None:
            return False
        ident = row.preview_id
        run = db.get(ToolRun, row.run_id)
        try:
            account = db.get(Account, row.account_id)
            user = replace(load_principal(db, row.account_id), token_version=run.auth_version)
            if account.token_version != run.auth_version or run.expires_at <= utcnow():
                raise ValueError('预览运行已失效')
            Context(db, user, run.run_id).guard()
        except (HTTPException, ValueError):
            row.state, row.error = 'failed', '预览身份或运行已失效'
            return True
        row.state, row.token, row.lease_until = 'running', token, utcnow()+timedelta(seconds=120)
        config, run_id = row.config, row.run_id
        ids = list(db.scalars(select(PreviewStudent.student_id).where(
            PreviewStudent.preview_id == ident, PreviewStudent.basis_hash.is_(None)).order_by(PreviewStudent.student_id).limit(50)))
    try:
        with factory() as db:
            ctx = Context(db, user, run_id)
            row = own_preview(ctx, ident)
            with preview_snapshot(db, user, ids, config):
                results = [(i, *parameters(ctx, i, config)) for i in ids]
        with factory() as db, write_transaction(db):
            ctx = Context(db, user, run_id)
            ctx.guard()
            row = own_preview(ctx, ident)
            if row.token != token or row.state != 'running':
                return True
            for i, value, hashed in results:
                item = db.get(PreviewStudent, (ident, i))
                item.parameters, item.basis_hash = value, hashed
            db.flush()
            remaining = db.scalar(select(func.count()).select_from(PreviewStudent).where(
                PreviewStudent.preview_id == ident, PreviewStudent.basis_hash.is_(None)))
            row.state, row.token, row.lease_until = 'preparing' if remaining else 'ready', None, None
            if not remaining:
                frozen = snapshot(ctx, row)
                header = {'preview_id': ident, 'recipient_count': row.recipient_count,
                          'config': row.config, 'detail_path': '/api/agent/practice-previews/'+ident,
                          'message': '请核对全部接收学生及逐生ZPD参数；确认后发布，实际开始时按最新证据生成并审核。'}
                action = new_action(ctx, 'assign_adaptive_practice', {'preview_id': ident}, frozen, header)
                row.action_id = action['action_id']
        return True
    except Exception:
        with factory() as db, write_transaction(db):
            row = db.get(PracticePreview, ident)
            if row and row.token == token:
                row.state, row.error, row.token = 'failed', '预览依据或权限变化，请重新预览', None
        return True


def confirm_inside(ctx, action):
    row = own_preview(ctx, action.payload['preview_id'])
    ids = roster(ctx, row)
    with preview_snapshot(ctx.db, ctx.user, ids, row.config):
        if row.state != 'ready' or digest(snapshot(ctx, row, fresh=True)) != action.fingerprint:
            raise HTTPException(409, '名册或逐生依据已变化，请重新预览')
    assignment = publish(ctx.db, ctx.user, ids, row.config, 'agent:'+action.action_id, action.fingerprint)
    ctx.db.flush()
    action.state = 'succeeded'
    action.receipt = {'assignment_id': assignment.assignment_id, 'recipient_count': len(ids),
                      'preview_id': row.preview_id, 'path': '/practice/manage', 'published': True,
                      'questions_generated': False}
    return {'action_id': action.action_id, 'state': 'succeeded', 'receipt': action.receipt}


class PreviewWorker:
    def __init__(self, factory):
        self.factory, self.stop_event = factory, threading.Event()
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self.loop, name='agent-preview', daemon=True)
        self.thread.start()

    def loop(self):
        while not self.stop_event.is_set():
            try:
                if process_one(self.factory):
                    continue
            except Exception:
                pass  # Durable lease/status governs retry; never log raw student data.
            self.stop_event.wait(1)

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
