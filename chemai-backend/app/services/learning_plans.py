"""One structural/source validator for personal and teacher-origin learning plans."""
from sqlalchemy import select
from ..database import utcnow
from ..models import WrongBook, ReviewPlan, Account, Student, Question
from ..practice_models import PracticeAssignment, PracticeRecipient, PracticeAnswer, PracticeItem, PracticeSession
from ..student_schemas import PlanContent
from ..agent.tools.common import digest
from . import adaptive_practice as practice
from .agent_learning import diagnosis, formal_rows


def validate_content(raw, basis):
    result = PlanContent.model_validate(raw).model_dump(mode='json')
    for task in result['tasks']:
        mode, source = task['mode'], task['source_id']
        if task['knowledge_point'] not in basis['knowledge_points'] or (mode == 'adaptive' and source is not None):
            raise ValueError('计划范围或任务来源无效')
        if mode != 'adaptive':
            if source not in basis['sources'].get(mode, []):
                raise ValueError('计划来源不可用')
            detail = basis['source_details'][mode][str(source)]
            if task['knowledge_point'] not in detail['knowledge_points'] or task['count'] != detail.get('target_count', detail.get('count')):
                raise ValueError('计划目标与真实题源不一致')
        if mode == 'review' and task['count'] != 1 or mode == 'reinforcement' and task['count'] != 3:
            raise ValueError('计划来源题量不一致')
    return result


def sources_for(db, student_id, teacher_id):
    wrongs = db.scalars(select(WrongBook).join(Question, Question.question_id == WrongBook.question_id).where(
        WrongBook.student_id == student_id, WrongBook.is_mastered == False, Question.teacher_id == teacher_id)).all()
    wrongs = [w for w in wrongs if practice.usable(w.question)]
    allowed = {w.wrong_id: w for w in wrongs}
    reviews = db.scalars(select(ReviewPlan).where(ReviewPlan.wrong_id.in_(allowed),
        ReviewPlan.status.in_(('pending', 'overdue')), ReviewPlan.next_review_at <= utcnow())).all()
    assignments = db.scalars(select(PracticeAssignment).join(PracticeRecipient).where(
        PracticeRecipient.student_id == student_id, PracticeAssignment.teacher_id == teacher_id)).all()
    details = {'review': {str(p.plan_id): {'knowledge_points': allowed[p.wrong_id].question.knowledge_points, 'count': 1} for p in reviews},
               'reinforcement': {str(w.wrong_id): {'knowledge_points': w.question.knowledge_points, 'count': 3} for w in wrongs},
               'assignment': {str(a.assignment_id): a.config for a in assignments}}
    return {k: [int(i) for i in v] for k, v in details.items()}, details


def teacher_basis(db, user, student, topics):
    summary = diagnosis(db, user, student)
    rows = formal_rows(db, user, student.student_id)
    sources, details = sources_for(db, student.student_id, user.profile_id)
    # Revision/score changes matter even when full-mark correctness stays false.
    cache = db.info.get('_agent_practice_preview')
    changes = (cache['versions'][student.student_id] if cache and cache['teacher_id'] == user.profile_id and student.student_id in cache['versions']
               else practice.evidence_many(db, [student.student_id], user.profile_id)[1][student.student_id])
    facts = {'teacher_id': user.profile_id, 'student_id': student.student_id, 'class_id': student.class_id,
             'knowledge_points': list(dict.fromkeys(topics)), 'sources': sources, 'source_details': details,
             'diagnosis': summary, 'has_evidence': bool(rows or summary['evidence_count']),
             'sample_count': len(rows), 'policy': 'teacher-plan-v1'}
    hashed = digest({'facts': facts, 'formal': [(r['key'], r['correct'], r['time'], r['tags']) for r in rows],
                     'formal_revisions': [tuple(r) for r in changes]})
    return {**facts, 'basis_hash': hashed, 'evidence_updated_at': utcnow().isoformat()}
