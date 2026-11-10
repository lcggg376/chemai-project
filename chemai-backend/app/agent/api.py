"""JWT teacher tool adapter and safe provider operational metadata."""
from fastapi import APIRouter, HTTPException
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
def tools_catalog(db: DB, user: User):
    identity(db, user)
    return {'tools': teacher_tools.catalog()}


@router.post('/tool-runs', status_code=201)
def new_tool_run(data: tc.NewRun, db: DB, user: User):
    return teacher_tools.create_run(db, user, data.persona)


@router.get('/tool-runs/{run_id}')
def tool_run(run_id: str, db: DB, user: User):
    identity(db, user)
    run = db.get(ToolRun, run_id)
    if run is None or run.account_id != user.account_id:
        raise HTTPException(404, '工具运行不存在')
    drafts = db.scalars(select(ToolDraft).where(ToolDraft.run_id == run_id, ToolDraft.account_id == user.account_id).order_by(ToolDraft.created_at, ToolDraft.draft_id))
    actions = db.scalars(select(ToolAction).where(ToolAction.run_id == run_id, ToolAction.account_id == user.account_id))
    calls = {key: {**v, 'result': teacher_tools.visible_observation(Context(db, user, run_id), v.get('result'))}
             for key, v in run.calls.items()}
    return {'run_id': run_id, 'calls': calls, 'drafts': [draft_view(d) for d in drafts],
            'actions': [action_view(a) for a in actions], 'expires_at': run.expires_at}


@router.post('/tool-runs/{run_id}/calls', response_model=tc.Result)
def call_tool(run_id: str, data: tc.Call, db: DB, user: User):
    return teacher_tools.execute(Context(db, user, run_id), data.tool, data.arguments, data.call_id)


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


@router.get('/tool-actions/{action_id}', response_model=tc.ActionResult)
def read_action(action_id: str, db: DB, user: User):
    identity(db, user)
    row = db.get(ToolAction, action_id)
    if row is None or row.account_id != user.account_id:
        raise HTTPException(404, '动作不存在')
    return action_view(row)
