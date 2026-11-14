"""Reauthorize persisted student content before replay in HTTP or background tasks."""
from fastapi import HTTPException
from sqlalchemy import select
from ..student_models import StudentMessage


def visible_tool(db, user, name, result, *, legacy=False):
    if not result:
        return {}
    from ..agent.tools.content_registry import visible
    from ..agent.tools.content_access import StudentContext
    value = visible(StudentContext(db, user, None), name, result.get('result'))
    if legacy and name in ('chemistry_tutor', 'explain_concept', 'simulate_experiment', 'draw_molecule',
                            'step_by_step_solve', 'check_answer', 'summarize_session', 'weekly_digest', 'web_search'):
        from ..agent.guard import obviously_unsafe
        if obviously_unsafe({'guidance': result.get('guidance'), 'result': value}):
            value = None
    if value is not None:
        from ..agent.tools.student import observation_current
        try:
            if not observation_current(db, user, name, value):
                value = None
        except HTTPException:
            value = None
    return result if value is not None else {'status': 'forbidden', 'title': result.get('title', name),
        'guidance': '原结果的依据或授权已变化，请重新查询', 'result': {}}


def visible_run_source(db, user, run):
    """Walk continuation provenance once per run, including historical ancestors."""
    from ..student_models import StudentRun
    pending, checked = [run], set()
    while pending:
        current = pending.pop()
        if current.run_id in checked:
            continue
        checked.add(current.run_id)
        if len(checked) > 1000 or not _visible_run_source(db, user, current):
            return False
        for ident in (current.result or {}).get('teaching_source_run_ids', []):
            previous = db.get(StudentRun, ident)
            if (not previous or previous.run_id >= current.run_id or previous.account_id != user.account_id
                    or previous.conversation_id != current.conversation_id):
                return False
            pending.append(previous)
    return True


def _visible_run_source(db, user, run):
    """Recheck the actual sources before replaying generated assistant text."""
    from ..agent.context import resolve
    from ..student_models import StudentToolInvocation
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
    from ..agent.guard import obviously_unsafe
    if (run.result or {}).get('policy_version'):
        return False
    text = db.scalar(select(StudentMessage.text).where(StudentMessage.run_id == run.run_id,
                                                        StudentMessage.role == 'assistant')) or ''
    return obviously_unsafe(text)


