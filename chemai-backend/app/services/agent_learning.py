"""Shared authorized projections; never expose raw answers or teacher notes to models."""
from collections import Counter
from fastapi import HTTPException
from sqlalchemy import select
from ..auth import managed_exams
from ..database import utcnow
from ..models import ExamRecord, ExamPaper, Student
from .diagnosis import report_for, REASONS
from . import adaptive_practice as practice
from . import parent_evidence
from ..agent.tools.common import digest
from ..agent.tools.management_access import student_view


def diagnosis(db, user, student, paper_id=None):
    query = select(ExamRecord).where(ExamRecord.student_id == student.student_id,
        ExamRecord.completed_at.is_not(None), ExamRecord.completed_at <= utcnow())
    if user.role == 'teacher':
        allowed = managed_exams(user).with_only_columns(ExamPaper.paper_id)
        query = query.where(ExamRecord.paper_id.in_(allowed))
        if paper_id is not None and db.scalar(managed_exams(user).where(ExamPaper.paper_id == paper_id, ExamPaper.class_id == student.class_id)) is None:
            raise HTTPException(404, '考试不存在')
    if paper_id is not None:
        query = query.where(ExamRecord.paper_id == paper_id)
    records = db.scalars(query.order_by(ExamRecord.completed_at.desc(), ExamRecord.record_id.desc())).all()
    chosen, record = None, None
    for item in records:
        result = report_for(db, item, False)
        if chosen is None:
            chosen, record = result, item
        if not result['stale']:
            chosen, record = result, item
            break
    counts = dict.fromkeys(REASONS, 0)
    pending, samples = 0, 0
    if chosen and not chosen['stale']:
        samples = len(chosen['answers'])
        for item in chosen['answers']:
            detail = item['diagnosis']
            if not item['is_correct'] and detail and detail.get('reason_type') in counts:
                if detail.get('needs_review'):
                    pending += 1
                else:
                    counts[detail['reason_type']] += 1
    total = sum(counts.values())
    maxima = [k for k, v in counts.items() if v and v == max(counts.values())]
    state = 'stale' if chosen and chosen['stale'] else 'pending' if pending or chosen and chosen.get('job') and chosen['job']['state'] in ('pending', 'running') else 'mixed' if len(maxima) > 1 else 'ready' if total else 'unknown'
    points = [{'name': p['name'], 'total': p['total'], 'correct': p['correct'], 'level': p['level']}
              for p in chosen['knowledge_points'] if p['level'] == 'weak'] if chosen and not chosen['stale'] else []
    value = {'student': student_view(student), 'profile': {k: v/total for k, v in counts.items()} if total else None,
             'legacy_profile': student.barrier_profile, 'dominant_reason': maxima[0] if len(maxima) == 1 else None,
             'weak_points': points, 'evidence_count': samples, 'record_id': record.record_id if record else None,
             'paper_id': record.paper_id if record else None, 'as_of': record.completed_at.isoformat() if record else None,
             'state': state}
    value['basis_hash'] = digest(value)
    return value


def formal_rows(db, user, student_id):
    rows = practice.evidence(db, student_id, user.profile_id)
    # Exclude future-dated evidence and retain the original teacher-scoped policy.
    return [r for r in rows if r['time'] and r['time'] <= utcnow()]


def diagnosis_history(db, user, student_id):
    from ..models import Diagnosis
    query = select(Diagnosis, ExamRecord).join(ExamRecord, ExamRecord.record_id == Diagnosis.record_id).where(
        Diagnosis.student_id == student_id, ExamRecord.completed_at.is_not(None), ExamRecord.completed_at <= utcnow())
    if user.role == 'teacher':
        query = query.where(ExamRecord.paper_id.in_(managed_exams(user).with_only_columns(ExamPaper.paper_id)))
    values = []
    for obj, record in db.execute(query.order_by(ExamRecord.completed_at.desc(), Diagnosis.diagnosis_id.desc())):
        current = report_for(db, record, False)
        if current['stale']:
            continue
        counts = Counter(a['diagnosis']['reason_type'] for a in current['answers'] if not a['is_correct'] and a['diagnosis']
            and not a['diagnosis'].get('needs_review') and a['diagnosis'].get('reason_type') in REASONS)
        total = sum(counts.values())
        values.append({'diagnosis_id': obj.diagnosis_id, 'record_id': record.record_id, 'paper_id': record.paper_id,
            'profile_schema': 'diagnosis-four-v1', 'profile': {k: counts[k]/total for k in REASONS} if total else None,
            'legacy_schema': 'legacy-three-v1', 'legacy_profile': obj.barrier_profile, 'completed_at': record.completed_at.isoformat()})
        if len(values) == 5:
            break
    return values


def weekly_facts(db, user, student_id, week_start=None):
    start, end = parent_evidence.week_window(week_start)
    if user.role == 'parent':
        raw = parent_evidence.snapshot(db, student_id, week_start=start.date().isoformat())
        facts = {k: raw[k] for k in ('by_source', 'comparisons', 'weak_points', 'practice_count', 'completed_sessions')}
        basis = digest(facts)
    else:
        rows = formal_rows(db, user, student_id)
        current = [r for r in rows if start <= r['time'] < end]
        prior = [r for r in rows if start-(end-start) <= r['time'] < start]
        weak = Counter(k for r in current if not r['correct'] for k in set(r['tags']))
        def metric(values):
            return {'sample_count': len(values), 'correct_count': sum(r['correct'] for r in values),
                    'accuracy': sum(r['correct'] for r in values)/len(values) if values else None}
        facts = {'by_source': {kind: metric([r for r in current if r['key'].startswith(kind+':')]) for kind in ('exam', 'practice')},
                 'current': metric(current), 'previous': metric(prior),
                 'weak_points': [{'knowledge_point': k, 'error_count': v} for k, v in weak.most_common(3)],
                 'metric_policy': '本人负责范围正式判分的满分正确率；不等于部分得分率'}
        basis = digest([(r['key'], r['correct'], r['time'], r['tags']) for r in rows if start-(end-start) <= r['time'] < end])
    facts['sample_count'] = sum(r['sample_count'] for r in facts['by_source'].values())
    return {'start': start.isoformat(), 'end_exclusive': end.isoformat(), 'as_of': utcnow().isoformat(), 'timezone': 'Asia/Shanghai'}, parent_evidence.safe(facts), basis
