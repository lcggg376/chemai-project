"""Fixed-difficulty source-linked variants using the existing practice worker."""
import re
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Question
from ..practice_models import PracticeSession, PracticeItem
from ..review_models import ReinforcementLink
from . import adaptive_practice as practice
from .spaced_review import ensure_plan, source_snapshot


def fingerprint(content):
    return re.sub(r'[\W_]+', '', content).casefold()


def validate_variant(draft, payload):
    if set(draft.knowledge_points) != set(payload['knowledge_points']):
        raise ValueError('变式知识点不匹配')
    originals = [payload['variant_source']['content']] + payload.get('existing_variants', [])
    if fingerprint(draft.content) in {fingerprint(s) for s in originals}:
        raise ValueError('变式与原题或已有题目重复')


def parameters(db, session):
    link = db.scalar(select(ReinforcementLink).where(ReinforcementLink.session_id==session.session_id))
    snapshot = link.snapshot
    return {'knowledge_point':snapshot['knowledge_points'][0], 'knowledge_points':snapshot['knowledge_points'],
        'difficulty':snapshot['difficulty'], 'question_type':snapshot['question_type'],
        'strategy':'同知识点变式强化', 'instruction':'保持难度，改变情境或数据',
        'variant_source':snapshot, 'existing_variants':[s['content'] for s in db.scalars(select(PracticeItem.snapshot).where(
            PracticeItem.session_id==session.session_id))], 'rule_version':'review-28-v2', 'basis_revision':session.revision}


def create_training(db, wrong, key, revision):
    plan = ensure_plan(db, wrong)
    old = db.scalar(select(PracticeSession).where(PracticeSession.student_id==wrong.student_id, PracticeSession.request_key==key))
    if old:
        link = db.scalar(select(ReinforcementLink).where(ReinforcementLink.session_id==old.session_id))
        if not link or link.plan_id!=plan.plan_id or old.request_hash!=practice.digest({'wrong_id':wrong.wrong_id,'revision':revision}):
            raise HTTPException(409,'请求标识参数冲突')
        return old
    if revision != plan.revision:
        raise HTTPException(409,'错题状态已变化，请刷新')
    q = db.get(Question, wrong.question_id)
    if not practice.usable(q):
        raise HTTPException(409,'原题不可用')
    snapshot,_,_ = source_snapshot(db,wrong)
    snapshot = {**snapshot, 'difficulty':snapshot.get('difficulty',q.difficulty)}
    session = PracticeSession(school_id=wrong.school_id, student_id=wrong.student_id, teacher_id=q.teacher_id,
        request_key=key, request_hash=practice.digest({'wrong_id':wrong.wrong_id,'revision':revision}), mode='reinforcement', target_count=3,
        config={'knowledge_points':snapshot['knowledge_points'], 'question_types':[snapshot['question_type']], 'target_count':3})
    db.add(session); db.flush()
    db.add(ReinforcementLink(plan_id=plan.plan_id, session_id=session.session_id, cycle=plan.cycle,snapshot=snapshot))
    db.flush()
    practice.next_item(db,session,session.revision)
    return session
