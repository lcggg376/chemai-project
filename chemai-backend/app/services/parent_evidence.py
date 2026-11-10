"""Explicit parent DTOs. Raw questions, answers and private notes never escape."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException
from sqlalchemy import select
from ..database import utcnow
from ..models import Account, Diagnosis
from ..parent_models import ActivityDay
from .student_evidence import evidence, metric, SOURCES
from .diagnosis import digest

try:
    LOCAL = ZoneInfo('Asia/Shanghai')
except ZoneInfoNotFoundError:
    # Windows may omit IANA data; every supported report date is >=2000.
    LOCAL = timezone(timedelta(hours=8), name='Asia/Shanghai')
POLICY = 'parent-evidence-v1'


def safe(value):
    return json.loads(json.dumps(value, default=lambda v: v.isoformat() if hasattr(v, 'isoformat') else str(v), ensure_ascii=False))


def week_window(value=None, now=None):
    now = now or utcnow()
    today = now.astimezone(LOCAL).date()
    monday = today-timedelta(days=today.weekday())
    try:
        start = date.fromisoformat(value) if value else monday-timedelta(days=7)
    except (TypeError, ValueError):
        raise HTTPException(422, '周日期无效') from None
    if start.weekday() != 0 or start >= monday or start < date(2000, 1, 3):
        raise HTTPException(422, '请选择已经结束的完整周')
    return (datetime.combine(start, time(), LOCAL), datetime.combine(start+timedelta(days=7), time(), LOCAL))


def mastery(rows):
    groups = defaultdict(list)
    for row in rows:
        for kp in row['question'].get('knowledge_points', []):
            if isinstance(kp, str):
                groups[kp].append(row)
    return [{'knowledge_point': kp, **metric(values), 'updated_at': max(v['time'] for v in values)}
            for kp, values in sorted(groups.items())]


def traits(db, student_id):
    obj = db.scalar(select(Diagnosis).where(Diagnosis.student_id == student_id).order_by(Diagnosis.diagnosis_id.desc()))
    if not obj:
        return []
    labels = {'concept': '概念理解', 'reading': '读题习惯', 'expression': '表达习惯', 'calculation': '计算过程',
              'conceptual': '概念理解', 'procedural': '解题过程', 'application': '知识应用'}
    return [{'name': labels[k], 'weight': float(v)} for k, v in (obj.barrier_profile or {}).items()
            if k in labels and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1]


def snapshot(db, student_id, week=None, now=None):
    now = now or utcnow()
    if week:
        start, end = week_window(week, now)
    else:
        day = now.astimezone(LOCAL).date()
        start = datetime.combine(day-timedelta(days=day.weekday()), time(), LOCAL)
        end = now
    rows, exams, completed, _, pending = evidence(db, student_id)
    rows = [r for r in rows if r['time'] <= now]
    selected = [r for r in rows if start <= r['time'] < end]
    prior = [r for r in rows if start-timedelta(days=7) <= r['time'] < start]
    by_source = {kind: {**metric([r for r in selected if r['source'] == kind]),
        'pending_count': sum(r['source'] == kind and start <= r['time'] < end for r in pending)} for kind in SOURCES}
    comparisons = {}
    for kind in SOURCES:
        current, previous = by_source[kind], metric([r for r in prior if r['source'] == kind])
        comparisons[kind] = {'current': current, 'previous': previous,
            'change': current['accuracy']-previous['accuracy'] if current['sample_count'] and previous['sample_count'] else None}
    dates = {r['time'].astimezone(LOCAL).date() for r in completed if r['time'] < end}
    today = (end-timedelta(microseconds=1)).astimezone(LOCAL).date()
    cursor = today if today in dates else today-timedelta(days=1)
    streak = 0
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    current_mastery = mastery(selected if week else rows)
    latest = {}
    for r in exams:
        if r['state'] != 'confirmed' or r['source'] != 'exam' or r['taken_at'] >= end:
            continue
        old = latest.get(r['paper_id'])
        if old is None or r['attempt_number'] > old['attempt_number']:
            latest[r['paper_id']] = r
    trend = []
    for r in sorted(latest.values(), key=lambda r: (r['taken_at'], r['record_id']))[-5:]:
        trend.append({'record_id': r['record_id'], 'paper_id': r['paper_id'], 'name': r['name'],
            'taken_at': r['taken_at'], 'score': r['score'], 'max_score': r['max_score'],
            'score_rate': float(Decimal(r['score'])/Decimal(r['max_score'])) if Decimal(r['max_score']) else None})
    account_id = db.scalar(select(Account.account_id).where(Account.student_id == student_id, Account.role == 'student'))
    days = list(db.scalars(select(ActivityDay).where(ActivityDay.account_id == account_id,
        ActivityDay.day >= start.date().isoformat(), ActivityDay.day < (start.date()+timedelta(days=7)).isoformat())))
    activity_seconds = sum(d.seconds for d in days) if days else None
    timeline = []
    for offset in range(7):
        day = start.date()+timedelta(days=offset)
        if day > now.astimezone(LOCAL).date():
            break
        timeline.append({'day': day.isoformat(), 'by_source': {kind: metric([r for r in selected
            if r['source'] == kind and r['time'].astimezone(LOCAL).date() == day]) for kind in SOURCES},
            'completed_sessions': sum(r['time'].astimezone(LOCAL).date() == day for r in completed),
            'has_record': any(r['time'].astimezone(LOCAL).date() == day for r in selected)})
    facts = {'policy_version': POLICY, 'timezone': 'Asia/Shanghai', 'week_start': start.date().isoformat(),
        'window_start': start, 'window_end': end, 'snapshot_as_of': now, 'by_source': by_source,
        'comparisons': comparisons, 'mastery': current_mastery,
        'weak_points': sorted((k for k in current_mastery if k['correct_count'] < k['sample_count']),
            key=lambda x: (x['score_rate'] is None, x['score_rate'] or 0))[:3],
        'traits': [] if week else traits(db, student_id), 'trend': trend, 'latest_exam': trend[-1] if trend else None,
        'learning_days': sum(start.date() <= d <= today for d in dates), 'total_learning_days': len(dates),
        'streak': streak, 'practice_count': sum(v['sample_count'] for k, v in by_source.items() if k != 'exam'),
        'total_practice_count': sum(r['source'] != 'exam' and r['time'] < end for r in rows),
        'completed_sessions': sum(start <= r['time'] < end for r in completed), 'timeline': timeline,
        'active_seconds': activity_seconds, 'active_minutes': round(activity_seconds/60, 1) if days else None,
        'comparison_notice': '仅比较同来源正式样本，题量和难度可能不同',
        'no_data': not selected}
    basis = [(r['key'], str(r['time']), r['score'], r['max_score'], r.get('revision'),
              r['question'].get('knowledge_points', [])) for r in rows if start-timedelta(days=7) <= r['time'] < end]
    facts['basis_hash'] = digest({'policy': POLICY, 'evidence': sorted(basis),
        'activity': [(r.day, r.seconds) for r in days], 'completed': [safe(r) for r in completed if start <= r['time'] < end]})
    return safe(facts)


def model_facts(facts):
    """Exclude exam titles/names, any identities and task details from provider input."""
    return {k: facts[k] for k in ('week_start', 'window_start', 'window_end', 'by_source', 'comparisons',
        'mastery', 'traits', 'learning_days', 'streak', 'practice_count', 'active_minutes', 'no_data', 'comparison_notice')}
