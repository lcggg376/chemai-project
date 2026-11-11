"""JWT teacher tool adapter and safe provider operational metadata."""
from fastapi import APIRouter, HTTPException, Query
from typing import Literal
from ..api import DB
from ..student_api import User
from ..services.diagnosis import write_transaction
from ..student_api import allowed
from .provider import health
from .audit import logger
from .tools import teacher as teacher_tools
from .tools import contracts as tc
from .tools.common import Context, identity, own_draft, draft_view
from .tools import authoring, mutations
from .tool_models import ToolRun, ToolDraft, ToolAction
from .tools.management_access import ManagementContext, actor
from .tools import management_contracts as mc, diagnostics, plan_tools, practice_tools
from .management_models import PlanDraft
from sqlalchemy import select

router = APIRouter(prefix='/api/agent', tags=['Agent运行状态'])


def teacher(user):
    if user.role != 'teacher':
        raise HTTPException(403, '仅教师可查看运行状态')


@router.get('/providers/health')
def snapshot(user: User):
    teacher(user)
    return {'providers': health(), 'audit_dropped': logger().dropped}


@router.post('/providers/probe')
def probe(db: DB, user: User):
    teacher(user)
    with write_transaction(db):
        if not allowed(db, f'agent:probe:{user.account_id}', 2, consume=True):
            raise HTTPException(429, '健康探测过于频繁', headers={'Retry-After': '60'})
    return {'providers': health(probe=True), 'audit_dropped': logger().dropped}


@router.get('/tools')
def tools_catalog(db: DB, user: User, persona: Literal['Teacher', 'Tutor', 'Parent'] | None = None):
    actor(db, user)
    selected = persona or ('Parent' if user.role == 'parent' else 'Teacher')
    if selected not in (('Teacher', 'Tutor') if user.role == 'teacher' else ('Parent',)):
        raise HTTPException(403, '工具角色与当前身份不匹配')
    return {'tools': teacher_tools.catalog(selected)}


@router.post('/tool-runs', status_code=201)
def new_tool_run(data: tc.NewRun, db: DB, user: User):
    return teacher_tools.create_run(db, user, data.persona)


@router.get('/tool-runs/{run_id}')
def tool_run(run_id: str, db: DB, user: User):
    ctx = ManagementContext(db, user, run_id)
    run = ctx.current(allow_expired=True)
    drafts = db.scalars(select(ToolDraft).where(ToolDraft.run_id == run_id, ToolDraft.account_id == user.account_id).order_by(ToolDraft.created_at, ToolDraft.draft_id))
    actions = db.scalars(select(ToolAction).where(ToolAction.run_id == run_id, ToolAction.account_id == user.account_id))
    calls = {}
    for key, value in run.calls.items():
        observed = teacher_tools.visible_observation(ctx, value.get('result'))
        # Arguments can contain a former child identifier or private query.
        # If the result has lost authorization, do not leak its old scope via
        # the call metadata either.
        original = value.get('result') or {}
        hidden = bool(original and observed and observed.get('status') == 'not_found'
                      and (observed.get('data') != original.get('data') or observed.get('error') != original.get('error')))
        calls[key] = {**value, **({'arguments': {}} if hidden else {}), 'result': observed}
    plans = db.scalars(select(PlanDraft).where(PlanDraft.account_id == user.account_id, PlanDraft.run_id == run_id)).all() if user.role == 'teacher' else []
    return {'run_id': run_id, 'calls': calls, 'drafts': [draft_view(d) for d in drafts],
            'plan_drafts': [plan_tools.view(ctx, p) for p in plans if safe_plan(ctx, p)],
            'actions': [action_view(a) for a in actions if safe_action(ctx, a)], 'expires_at': run.expires_at}


@router.post('/tool-runs/{run_id}/calls', response_model=tc.Result)
def call_tool(run_id: str, data: tc.Call, db: DB, user: User):
    return teacher_tools.execute(ManagementContext(db, user, run_id), data.tool, data.arguments, data.call_id)


@router.get('/tool-drafts/{draft_id}', response_model=tc.DraftView)
def read_draft(draft_id: str, db: DB, user: User):
    identity(db, user)
    return draft_view(own_draft(Context(db, user, ''), draft_id))


@router.put('/tool-drafts/{draft_id}', response_model=tc.DraftView)
def edit_draft(draft_id: str, data: tc.EditDraft, db: DB, user: User):
    identity(db, user)
    row = own_draft(Context(db, user, ''), draft_id)
    return authoring.edit(Context(db, user, row.run_id), draft_id, data)


@router.post('/tool-actions/{action_id}/confirm', response_model=tc.ActionResult)
def confirm_action(action_id: str, data: tc.Confirm, db: DB, user: User):
    result = mutations.confirm(Context(db, user, ''), action_id, data)
    logger().emit(event='teacher_tool_action', account_id=user.account_id, action_id=action_id, status=result['state'])
    return result


def action_view(row):
    return {'action_id': row.action_id, 'state': row.state, 'preview': row.payload['_preview'],
            'receipt': row.receipt, 'expires_at': row.expires_at.isoformat()}


def safe_action(ctx, row):
    if row.kind != 'assign_adaptive_practice':
        return True
    try:
        practice_tools.own_preview(ctx, row.payload['preview_id'])
        return True
    except HTTPException:
        return False


@router.get('/tool-actions/{action_id}', response_model=tc.ActionResult)
def read_action(action_id: str, db: DB, user: User):
    identity(db, user)
    row = db.get(ToolAction, action_id)
    if row is None or row.account_id != user.account_id:
        raise HTTPException(404, '动作不存在')
    if row.kind == 'assign_adaptive_practice':
        practice_tools.own_preview(Context(db, user, row.run_id), row.payload['preview_id'])
    return action_view(row)


def safe_plan(ctx, row):
    try:
        plan_tools.own(ctx, row.draft_id)
        return True
    except HTTPException:
        return False


@router.get('/plan-drafts/{draft_id}', response_model=mc.PlanResult)
def read_plan_draft(draft_id: str, db: DB, user: User):
    identity(db, user)
    ctx = Context(db, user, '')
    return plan_tools.view(ctx, plan_tools.own(ctx, draft_id))


@router.put('/plan-drafts/{draft_id}', response_model=mc.PlanResult)
def edit_plan_draft(draft_id: str, data: mc.EditPlan, db: DB, user: User):
    return plan_tools.edit(Context(db, user, ''), draft_id, data)


@router.get('/practice-previews/{preview_id}', response_model=mc.AssignmentResult)
def practice_preview(preview_id: str, db: DB, user: User, offset: int = Query(0, ge=0, le=2**31-1), limit: int = Query(20, ge=1, le=100)):
    page = mc.Page(offset=offset, limit=limit)
    ctx = Context(db, user, '')
    return practice_tools.view(ctx, practice_tools.own_preview(ctx, preview_id), page.offset, page.limit)


@router.post('/student-query', response_model=mc.StudentsResult)
def students_page(data: mc.Students, db: DB, user: User):
    """Trusted read pagination, not an extra model tool or an invocation quota bypass."""
    identity(db, user)
    # A short-lived run is unnecessary for a pure authorized page read.
    class ReadContext(Context):
        def guard(self):
            identity(self.db, self.user)
    return diagnostics.show_students(ReadContext(db, user, ''), data)


def content_read_context(db, user, binding_scope=None):
    from types import SimpleNamespace
    from .tools.content_access import StudentContext
    if user.role == 'student':
        return StudentContext(db, user, None)
    class ReadContext(Context):
        def guard(self):
            actor(self.db, self.user)
            if self.user.role == 'parent':
                if not binding_scope:
                    raise HTTPException(404, '孩子范围不存在')
                from ..services.parent_access import binding
                binding(self.db, self.user, binding_scope['student_id'], binding_scope['access_epoch'], binding_scope['binding_id'])
            return SimpleNamespace(scope=binding_scope or {}, persona='Parent' if self.user.role == 'parent' else 'Teacher')
    return ReadContext(db, user, '')


@router.get('/session-summaries/{content_id}')
def session_summary(content_id: str, db: DB, user: User):
    from .tools.memory_reports import read_summary
    return read_summary(content_read_context(db, user), content_id)


@router.get('/content-previews/{content_id}')
def content_preview(content_id: str, db: DB, user: User):
    from .content_models import ContentPreview
    from .tools.memory_reports import read_preview
    row = db.get(ContentPreview, content_id)
    if not row or row.account_id != user.account_id:
        raise HTTPException(404, '预览不存在')
    return read_preview(content_read_context(db, user, row.source['scope'].get('binding')), content_id)


@router.get('/tutoring-states/{tutoring_id}')
def tutoring_state(tutoring_id: str, db: DB, user: User):
    from .tools.tutoring import read_state
    return read_state(content_read_context(db, user), tutoring_id)
