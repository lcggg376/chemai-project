"""Bounded, authorized teaching context; never accepts client-supplied history."""
import re
from sqlalchemy import select
from ..student_models import StudentRun, StudentMessage

SCAFFOLD = ('学生说看不出、不知道、不会或没懂是在求助，不是正确作答。'
            '先回应困难，补一条必要规则或局部示范，再只问一个更容易回答的问题。'
            '连续不会时依据上次提示进一步具体化，不重复原问题，不要求换个问法。'
            '独立概念可用简单例子；当前未开放题不以多轮提示拼出完整解答，必要时改用不同的简单示例。')


def stuck(text):
    return re.sub(r'[\s，。！？,.!?～~]+', '', text or '') in {
        '看不出', '看不出来', '不知道', '我不知道', '不会', '我不会', '不会做',
        '没懂', '没看懂', '不懂', '还是不会', '还是不懂', '还是不知道'}


def recent(db, user, run):
    from ..services.student_visibility import visible_run_source, legacy_unsafe_text
    runs = db.scalars(select(StudentRun).where(
        StudentRun.account_id == user.account_id,
        StudentRun.conversation_id == run.conversation_id,
        StudentRun.run_id < run.run_id, StudentRun.state == 'succeeded'
    ).order_by(StudentRun.run_id.desc()).limit(10)).all()
    reference = (run.payload or {}).get('learning_context')
    groups, used = [], 0
    for previous in runs:
        # A changed/removed question starts a new context; never bridge it.
        if (previous.payload or {}).get('learning_context') != reference:
            break
        if not visible_run_source(db, user, previous) or legacy_unsafe_text(db, previous):
            break
        messages = db.scalars(select(StudentMessage).where(
            StudentMessage.run_id == previous.run_id,
            StudentMessage.account_id == user.account_id,
            StudentMessage.conversation_id == run.conversation_id
        ).order_by(StudentMessage.message_id)).all()
        pair = [{'role': m.role, 'content': m.text} for m in messages if m.text and m.role in ('user','assistant')]
        if {m['role'] for m in pair} != {'user','assistant'}:
            continue
        size = sum(len(m['content']) for m in pair)
        if used + size > 6000:
            break
        groups.append((previous.run_id, pair)); used += size
        if len(groups) == 3:
            break
    return {'messages': [m for _, pair in reversed(groups) for m in pair],
            'source_run_ids': [rid for rid, _ in groups]}
