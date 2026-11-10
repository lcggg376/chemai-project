"""Request working/episodic memory; AsyncSqliteStore holds derived facts only."""
import asyncio
import threading
from sqlalchemy import select
from ..database import utcnow
from ..models import Student, Diagnosis, ExamRecord
from ..student_models import StudentPlan
from ..services.diagnosis import digest, report_for
from ..services.student_evidence import report
from .storage import root

_lock = threading.Lock()


async def exchange(path, namespace, value):
    from langgraph.store.sqlite.aio import AsyncSqliteStore
    async with AsyncSqliteStore.from_conn_string(str(path)) as store:
        old = await store.aget(namespace, 'profile')
        if old is None or old.value.get('basis_hash') != value['basis_hash']:
            await store.aput(namespace, 'profile', value)
            return value
        return old.value


def profile(db, user):
    student = db.get(Student, user.profile_id)
    evidence = report(db, user.profile_id, 'all')
    from ..services.agent_learning import diagnosis_history
    summaries = diagnosis_history(db, user, user.profile_id)
    plans = list(db.scalars(select(StudentPlan).where(StudentPlan.account_id == user.account_id,
                    StudentPlan.state == 'active').order_by(StudentPlan.plan_id.desc()).limit(1)))
    # Recompute current formal evidence before accepting a derived cache entry.
    value = {'student_name': student.display_name, 'diagnosis_ids': [d['diagnosis_id'] for d in summaries],
             'diagnoses': summaries,
             'profile_schema': 'diagnosis-four-v1', 'diagnosis_profile': summaries[0]['profile'] if summaries else None,
             'legacy_schema': 'legacy-three-v1', 'legacy_profile': student.barrier_profile,
             'completed_practice_sessions': evidence['completed_sessions'],
             'active_plan_ids': [p.plan_id for p in plans], 'sample_count': sum(
                 v['sample_count'] for v in evidence['by_source'].values()),
             'mastery': evidence['mastery'][:30], 'updated_at': utcnow().isoformat()}
    value['basis_hash'] = digest({'evidence': evidence['basis_hash'], 'diagnosis_revision': student.diagnosis_revision,
                                  'completed_sessions': evidence['completed_sessions'],
                                  'student_name': student.display_name, 'legacy_profile': student.barrier_profile,
                                  'diagnoses': summaries, 'plans': [(p.plan_id, p.revision) for p in plans]})
    # Store only bounded scalar facts, no answers, drafts or private dialogue.
    for row in value['mastery']:
        for k, v in list(row.items()):
            if hasattr(v, 'isoformat'):
                row[k] = v.isoformat()
    return value


def refresh(value, school_id, student_id):
    try:
        with _lock:
            cached = asyncio.run(exchange(root()/'memory.sqlite', ('school', str(school_id), 'student', str(student_id)), value))
        return {'status': 'ok', 'profile': cached}
    except Exception:
        return {'status': 'database_fallback', 'profile': value}
