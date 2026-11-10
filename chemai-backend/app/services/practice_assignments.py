"""Transaction-free shared assignment services; REST keeps its own input limits."""
from fastapi import HTTPException
from contextlib import contextmanager
from sqlalchemy import select
from ..practice_models import PracticeAssignment, PracticeRecipient, PracticeReviewEvent, PracticeSession
from . import adaptive_practice as engine


def validate(db, user, ids, config):
    engine.role(user, 'teacher')
    if not ids:
        raise HTTPException(422, '未选择学生')
    for ident in set(ids):
        if not engine.relationship_valid(db, ident, user.profile_id, user.school_id):
            raise HTTPException(404, '学生不在当前任教范围')
    return config


def preview_student(db, user, ident, config):
    obj = PracticeSession(student_id=ident, teacher_id=user.profile_id, school_id=user.school_id,
                          config=config, revision=0, session_id=-1, mode='adaptive')
    params = engine.parameters(db, obj)
    cache = db.info.get('_agent_practice_preview')
    count = cache['candidate_count'] if cache and cache['teacher_id'] == user.profile_id and cache['config'] == config else len(engine.candidates(db, obj, params))
    return {'student_id': ident, 'parameters': params, 'candidate_count': count}


@contextmanager
def preview_snapshot(db, user, ids, config):
    """No new algorithm: negative preview sessions have no used items, so seen
    evidence only changes candidate order, never candidate count."""
    evidence, versions = engine.evidence_many(db, ids, user.profile_id)
    previous = db.info.get('_agent_practice_preview')
    cache = {'teacher_id': user.profile_id, 'config': config, 'evidence': evidence, 'versions': versions}
    db.info['_agent_practice_preview'] = cache
    try:
        obj = PracticeSession(student_id=ids[0], teacher_id=user.profile_id, school_id=user.school_id,
                              config=config, revision=0, session_id=-1, mode='adaptive')
        cache['candidate_count'] = len(engine.candidates(db, obj, engine.parameters(db, obj)))
        yield
    finally:
        if previous is None:
            db.info.pop('_agent_practice_preview', None)
        else:
            db.info['_agent_practice_preview'] = previous


def publish(db, user, ids, config, key, hashed):
    validate(db, user, ids, config)
    obj = db.scalar(select(PracticeAssignment).where(PracticeAssignment.teacher_id == user.profile_id,
                                                   PracticeAssignment.request_key == key))
    if obj:
        if obj.request_hash != hashed:
            raise HTTPException(409, '发布标识参数冲突')
        return obj
    obj = PracticeAssignment(school_id=user.school_id, teacher_id=user.profile_id, config=config,
                             request_key=key, request_hash=hashed)
    db.add(obj)
    db.flush()
    for ident in dict.fromkeys(ids):
        db.add(PracticeRecipient(assignment_id=obj.assignment_id, student_id=ident))
    db.add(PracticeReviewEvent(session_id=None, teacher_id=user.profile_id,
        detail={'action': 'assign_practice', 'assignment_id': obj.assignment_id, 'students': list(ids)}))
    return obj
