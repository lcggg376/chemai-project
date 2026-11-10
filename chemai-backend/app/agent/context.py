"""Re-authorize references and project only fields students can currently see."""
from fastapi import HTTPException
from dataclasses import replace
from sqlalchemy import select
from ..auth import load_principal
from ..models import Question, Account
from ..practice_models import PracticeItem, PracticeAnswer
from ..services import adaptive_practice as practice
from ..services.student_evidence import identity
from ..student_schemas import LearningContext

VISIBLE = ('content', 'question_type', 'options', 'knowledge_points', 'difficulty')


def principal(db, account_id):
    user = load_principal(db, account_id)
    user = replace(user, token_version=db.get(Account, account_id).token_version)
    identity(db, user)
    return user


def resolve(db, user, value):
    ref = LearningContext.model_validate(value)
    identity(db, user)
    obj = practice.guard(db, user, ref.session_id)
    item = db.get(PracticeItem, ref.item_id)
    if not item or item.session_id != obj.session_id or obj.mode != ref.mode:
        raise HTTPException(404, '题目不存在')
    if item.state != 'available' or not practice.usable(db.get(Question, item.question_id)):
        raise HTTPException(404, '题目不可用')
    if ref.expected_revision is not None and ref.expected_revision != obj.revision:
        raise HTTPException(409, '题目状态已变化，请重新打开助教')
    answer = db.scalar(select(PracticeAnswer).where(PracticeAnswer.item_id == item.item_id))
    opened = bool(answer and answer.submitted_at)
    question = {k: item.snapshot.get(k) for k in VISIBLE}
    if opened:
        question.update({k: item.snapshot.get(k) for k in ('answer', 'analysis')})
    return {'reference': {**ref.model_dump(), 'expected_revision': obj.revision},
            'question': question, 'answer_open': opened,
            'formal_feedback': answer.feedback if opened else None,
            'source': f'practice:{obj.session_id}:{item.item_id}'}


def available(db, user):
    rows = db.execute(select(PracticeItem.item_id, PracticeItem.session_id).join(
        practice.PracticeSession).where(practice.PracticeSession.student_id == user.profile_id,
                                      practice.PracticeSession.school_id == user.school_id)
        .order_by(PracticeItem.item_id.desc()).limit(200)).all()
    result = []
    for item_id, session_id in rows:
        obj = db.get(practice.PracticeSession, session_id)
        try:
            result.append(resolve(db, user, {'mode': obj.mode, 'session_id': session_id, 'item_id': item_id}))
        except HTTPException:
            continue
    return result
