"""Self-scoped, read-only formal evidence. Never expands teacher class scope."""
from collections import defaultdict
from datetime import timedelta, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import selectinload, joinedload
from fastapi import HTTPException
from ..database import utcnow
from ..models import Account, Student, ExamRecord, ExamPaper
from ..practice_models import PracticeSession, PracticeItem, PracticeAnswer
from .exam_evidence import times
from .diagnosis import digest

LOCAL = timezone(timedelta(hours=8))
SOURCES = ('exam', 'adaptive', 'review', 'reinforcement', 'legacy_practice')


def identity(db, user, role='student'):
    if user.role != role:
        raise HTTPException(403, '当前角色不能使用此功能')
    account = db.get(Account, user.account_id)
    if not account or account.status != 'active' or account.token_version != user.token_version:
        raise HTTPException(401, '登录已失效，请重新登录')
    return db.get(Student, user.profile_id) if role == 'student' else account


def exam_data(db, student_id):
    records = db.scalars(select(ExamRecord).join(ExamPaper).where(
        ExamRecord.student_id == student_id).options(selectinload(ExamRecord.answers),
        joinedload(ExamRecord.paper).selectinload(ExamPaper.items))).all()
    event_times = times(db, records)
    result = []
    for record in records:
        when = event_times[record.record_id] or record.taken_at
        by_item = {a.item_id: a for a in record.answers}
        complete = bool(record.completed_at and record.paper.items and len(by_item) == len(record.paper.items)
            and when <= utcnow() and all(a.item_id in by_item and 0 <= by_item[a.item_id].score <= a.max_score for a in record.paper.items))
        items = [{'item_id': i.item_id, 'question': i.snapshot, 'max_score': str(i.max_score),
                  'answer': by_item[i.item_id].student_answer, 'score': str(by_item[i.item_id].score),
                  'correct': by_item[i.item_id].score == i.max_score} for i in record.paper.items] if complete else []
        result.append({'record_id': record.record_id, 'paper_id': record.paper_id, 'name': record.paper.name,
            'source': 'legacy_practice' if record.paper.type == 'practice' else 'exam', 'taken_at': when,
            'attempt_number': record.attempt_number, 'state': 'confirmed' if complete else 'pending',
            'score': str(sum((Decimal(i['score']) for i in items), Decimal(0))) if complete else None,
            'max_score': str(sum((Decimal(i['max_score']) for i in items), Decimal(0))) if complete else None,
            'items': items})
    return sorted(result, key=lambda r: (r['taken_at'], r['record_id']), reverse=True)


def metric(rows):
    possible = sum((Decimal(str(r['max_score'])) for r in rows), Decimal(0))
    earned = sum((Decimal(str(r['score'])) for r in rows), Decimal(0))
    return {'sample_count': len(rows), 'correct_count': sum(r['correct'] for r in rows),
            'accuracy': sum(r['correct'] for r in rows) / len(rows) if rows else None,
            'score_rate': float(earned / possible) if possible else None,
            'score': str(earned), 'max_score': str(possible)}


def evidence(db, student_id):
    exams = exam_data(db, student_id)
    rows, completed, dates, pending = [], [], set(), []
    for r in exams:
        for item in r['items']:
            rows.append({**item, 'key': f"exam:{r['record_id']}:{item['item_id']}", 'source': r['source'], 'time': r['taken_at']})
    groups = {}
    for session, item, answer in db.execute(select(PracticeSession, PracticeItem, PracticeAnswer).outerjoin(
            PracticeItem, PracticeItem.session_id == PracticeSession.session_id).outerjoin(
            PracticeAnswer, PracticeAnswer.item_id == PracticeItem.item_id).where(PracticeSession.student_id == student_id)):
        group = groups.setdefault(session.session_id, {'session': session, 'items': [], 'confirmed': []})
        if item:
            group['items'].append(item.item_id)
        if answer and answer.submitted_at and answer.submitted_at <= utcnow():
            if answer.state != 'confirmed':
                pending.append({'source': session.mode, 'time': answer.submitted_at})
            elif answer.score is not None and 0 <= answer.score <= 10:
                row = {'key': f'practice:{answer.answer_id}', 'source': session.mode, 'time': answer.submitted_at,
                    'score': str(answer.score), 'max_score': '10', 'correct': answer.score == 10,
                    'question': item.snapshot, 'revision': answer.revision}
                rows.append(row)
                group['confirmed'].append(row)
    for group in groups.values():
        obj, confirmed = group['session'], group['confirmed']
        if obj.state == 'completed' and len(group['items']) == len(confirmed) == obj.target_count:
            when = max(r['time'] for r in confirmed)
            dates.add(when.astimezone(LOCAL).date())
            completed.append({'session_id': obj.session_id, 'time': when, 'mode': obj.mode})
    return rows, exams, completed, dates, pending


def report(db, student_id, range_name='7d', source=None):
    if range_name not in ('7d', '30d', 'all') or source is not None and source not in SOURCES:
        raise HTTPException(422, '报告范围无效')
    rows, exams, completed, dates, pending = evidence(db, student_id)
    now = utcnow()
    days = {'7d': 7, '30d': 30}.get(range_name)
    start = now.astimezone(LOCAL).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days-1) if days else None
    selected = [r for r in rows if (not start or r['time'] >= start) and (not source or r['source'] == source)]
    selected_pending = [r for r in pending if (not start or r['time'] >= start) and (not source or r['source'] == source)]
    by_kp = defaultdict(list)
    for row in selected:
        for kp in row['question'].get('knowledge_points', []):
            by_kp[kp].append(row)
    mastery = [{'knowledge_point': kp, **metric(values), 'updated_at': max(v['time'] for v in values)}
               for kp, values in sorted(by_kp.items())]
    latest = {}
    for r in exams:
        if r['state'] == 'confirmed' and r['source'] == 'exam':
            old = latest.get(r['paper_id'])
            if old is None or r['attempt_number'] > old['attempt_number']:
                latest[r['paper_id']] = r
    trend = sorted(latest.values(), key=lambda r: (r['taken_at'], r['record_id']), reverse=True)[:5]
    streak, today = 0, now.astimezone(LOCAL).date()
    cursor = today if today in dates else today-timedelta(days=1)
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    comparisons = {}
    for kind in SOURCES:
        current = [r for r in selected if r['source'] == kind]
        prior = [r for r in rows if days and r['source'] == kind and start-timedelta(days=days) <= r['time'] < start]
        comparisons[kind] = {'current': metric(current), 'previous': metric(prior),
            'change': metric(current)['accuracy']-metric(prior)['accuracy'] if current and prior else None}
    return {'range': range_name, 'timezone': 'Asia/Shanghai', 'by_source': {s: {**metric([r for r in selected if r['source'] == s]),
                'pending_count': sum(r['source'] == s for r in selected_pending)} for s in SOURCES},
        'mastery': mastery, 'trend': [{k: v for k, v in r.items() if k != 'items'} for r in reversed(trend)],
        'completed_sessions': len([r for r in completed if (not start or r['time'] >= start) and (not source or r['mode'] == source)]),
        'learning_days': len(dates), 'streak': streak, 'pending_count': len(selected_pending), 'comparisons': comparisons,
        'basis_hash': digest([(r['key'], r['score'], str(r['time']), r.get('revision')) for r in rows]), 'updated_at': now}
