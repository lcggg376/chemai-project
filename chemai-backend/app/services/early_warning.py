"""Four transparent rules; persistent daily/manual scans with leased execution."""
import logging
import secrets
import threading
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, and_, or_, func

from ..analytics_models import WarningLog, WarningCheckRun, WarningCheckResult, WarningEvent
from ..auth import Principal
from ..database import utcnow
from ..models import Student, Teacher, Account
from .diagnosis import digest, write_transaction
from .learning_analytics import ClassEvidence, classes_for, guard_class, last_activity

TITLES = {'no_login': '连续未作答', 'score_drop': '考试成绩下滑',
          'high_error_rate': '最近学习错题率较高', 'consecutive_low_score': '连续两场低于60%'}
RULE_VERSION = 'learning-warning-v1'
log = logging.getLogger(__name__)


def evaluate(data, student, activity, now):
    def evidence(kind, active, level, **values):
        return {'active': active, 'level': level, 'title': TITLES[kind],
                'rule_version': RULE_VERSION, 'checked_at': now, **values}
    base = activity or student.created_at
    result = {'no_login': evidence('no_login', now-base >= timedelta(days=3), 'warning',
        last_answer_at=activity, baseline_at=base, elapsed_hours=max(0, (now-base).total_seconds()/3600), threshold_hours=72)}
    exams = data.student_exams(student.student_id)[:2]
    drop, applicable = None, len(exams) == 2
    if applicable and Decimal(exams[1]['earned']) > 0:
        previous = Decimal(exams[1]['earned'])/Decimal(exams[1]['possible'])
        current = Decimal(exams[0]['earned'])/Decimal(exams[0]['possible'])
        drop = (previous-current)/previous
    result['score_drop'] = evidence('score_drop', drop is not None and drop >= Decimal('.1'),
        'critical' if drop is not None and drop >= Decimal('.2') else 'warning', records=exams,
        drop_rate=float(drop) if drop is not None else None, thresholds=[.1,.2],
        insufficient_reason=None if drop is not None else '不足两场有效考试或前次得分为0')
    low = data.low_scores(student.student_id)
    result['consecutive_low_score'] = evidence('consecutive_low_score', bool(low), 'warning',
        records=exams, threshold=.6, strict_below=True, insufficient_reason=None if applicable else '不足两场不同正式考试')
    records = sorted((r for r in data.records if r['student_id'] == student.student_id),
                     key=lambda r: (r['time'], r['key']), reverse=True)
    latest = records[0] if records else None
    rate = Decimal(latest['error_count'])/Decimal(latest['sample_count']) if latest else None
    result['high_error_rate'] = evidence('high_error_rate', rate is not None and rate >= Decimal('.5'),
        'warning' if rate is not None and rate >= Decimal('.7') else 'info', records=[latest] if latest else [],
        error_count=latest['error_count'] if latest else 0, sample_count=latest['sample_count'] if latest else 0,
        error_rate=float(rate) if rate is not None else None, thresholds=[.5,.7], minimum_sample_count=1,
        insufficient_reason=None if latest else '没有非空且完整正式确认的考试或练习')
    return jsonable_encoder(result)


def visible_warnings(db, user):
    if user.role != 'teacher':
        raise HTTPException(403, '仅教师可管理预警')
    ids = [c.class_id for c in classes_for(db, user.profile_id)]
    return select(WarningLog).join(Student, Student.student_id == WarningLog.student_id).where(
        WarningLog.teacher_id == user.profile_id, WarningLog.school_id == user.school_id,
        WarningLog.class_id.in_(ids), Student.class_id == WarningLog.class_id,
        Student.school_id == WarningLog.school_id)


def warning_guard(db, user, warning_id):
    obj = db.scalar(visible_warnings(db, user).where(WarningLog.warning_id == warning_id))
    if obj is None:
        raise HTTPException(404, '预警不存在或无权访问')
    return obj


def warning_info(db, obj, history=False):
    student = db.get(Student, obj.student_id)
    result = {'warning_id': obj.warning_id, 'student_id': obj.student_id, 'name': student.display_name,
        'class_id': obj.class_id, 'type': obj.type, 'title': TITLES[obj.type], 'level': obj.level,
        'status': obj.status, 'condition_active': obj.condition_active, 'original_evidence': obj.original_evidence,
        'current_evidence': obj.current_evidence, 'revision': obj.revision, 'first_detected_at': obj.first_detected_at,
        'last_checked_at': obj.last_checked_at, 'processed_by': obj.processed_by, 'processed_at': obj.processed_at, 'note': obj.note}
    if history:
        result['events'] = [{'kind': e.kind, 'detail': e.detail, 'time': e.created_at, 'actor': e.actor_account_id}
            for e in db.scalars(select(WarningEvent).where(WarningEvent.warning_id == obj.warning_id).order_by(WarningEvent.event_id))]
    return result


def run_guard(db, user, run_id):
    obj = db.get(WarningCheckRun, run_id)
    if not obj or obj.teacher_id != user.profile_id:
        raise HTTPException(404, '检查不存在')
    guard_class(db, user, obj.class_id)
    return obj


def run_info(db, obj):
    counts = Counter(dict(db.execute(select(WarningCheckResult.outcome, func.count()).where(
        WarningCheckResult.run_id == obj.run_id).group_by(WarningCheckResult.outcome)).all()))
    return {'run_id': obj.run_id, 'class_id': obj.class_id, 'origin': obj.origin, 'state': obj.state,
        'progress': obj.cursor, 'total_students': len(obj.student_ids or []), 'counts': dict(counts),
        'error_code': obj.error_code, 'created_at': obj.created_at, 'finished_at': obj.finished_at}


def check_times(db, user, class_id=None):
    ids = [c.class_id for c in classes_for(db, user.profile_id)]
    if class_id is not None:
        guard_class(db, user, class_id)
        ids = [class_id]
    runs = db.scalars(select(WarningCheckRun).where(WarningCheckRun.teacher_id == user.profile_id,
        WarningCheckRun.class_id.in_(ids)).order_by(WarningCheckRun.created_at.desc(), WarningCheckRun.run_id.desc())).all()
    return [{'class_id': ident,
        'last_success_at': next((r.finished_at for r in runs if r.class_id == ident and r.state == 'completed'), None),
        'latest': next((run_info(db, r) for r in runs if r.class_id == ident), None)} for ident in ids]


def enqueue_manual(db, user, class_id, request_key):
    with write_transaction(db):
        if user.role != 'teacher':
            raise HTTPException(403, '仅教师可检查预警')
        body_hash = digest({'class_id': class_id})
        prefix = f'manual:{user.account_id}:{request_key}:'
        existing = db.scalars(select(WarningCheckRun).where(WarningCheckRun.teacher_id == user.profile_id,
            WarningCheckRun.request_key.startswith(prefix, autoescape=True))).all()
        if existing:
            if any(r.request_hash != body_hash for r in existing):
                raise HTTPException(409, '请求键已用于其他检查范围')
            for run in existing:
                guard_class(db, user, run.class_id)
            return [run_info(db, r) for r in existing]
        classrooms = [guard_class(db, user, class_id)] if class_id else classes_for(db, user.profile_id)
        if len(classrooms) > 100:
            raise HTTPException(422, '请分班检查，每次最多100班')
        scope = [c.class_id for c in classrooms]
        result = []
        for classroom in classrooms:
            obj = WarningCheckRun(request_key=prefix+str(classroom.class_id), request_hash=body_hash, scope=scope,
                origin='manual', teacher_id=user.profile_id, school_id=classroom.school_id, class_id=classroom.class_id)
            db.add(obj)
            db.flush()
            result.append(run_info(db, obj))
        return result


def enqueue_daily(factory, now=None):
    now = now or utcnow()
    with factory() as db:
        # Read candidates before the short enqueue transaction; revalidate within it.
        teachers = list(db.scalars(select(Teacher.teacher_id).join(Account, Account.teacher_id == Teacher.teacher_id).where(
            Teacher.status == 'approved', Account.status == 'active')))
        candidates = [(tid, c.class_id) for tid in teachers for c in classes_for(db, tid)]
    created = 0
    for tid, class_id in candidates:
        with factory() as db, write_transaction(db):
            classroom = next((c for c in classes_for(db, tid) if c.class_id == class_id), None)
            if not classroom:
                continue
            key = f'daily:{now.date().isoformat()}:{tid}:{class_id}'
            if db.scalar(select(WarningCheckRun.run_id).where(WarningCheckRun.request_key == key)):
                continue
            db.add(WarningCheckRun(request_key=key, request_hash=digest(key), scope=[class_id], origin='daily',
                teacher_id=tid, school_id=classroom.school_id, class_id=class_id, created_at=now))
            created += 1
    return created


def apply_detection(db, run, student, kind, evidence, now):
    prior = db.scalar(select(WarningCheckResult).where(WarningCheckResult.run_id == run.run_id,
        WarningCheckResult.student_id == student.student_id, WarningCheckResult.type == kind))
    if prior:
        return
    warning = db.scalar(select(WarningLog).where(WarningLog.teacher_id == run.teacher_id,
        WarningLog.student_id == student.student_id, WarningLog.type == kind, WarningLog.status == 'pending'))
    outcome = 'not_applicable' if evidence.get('insufficient_reason') else 'not_triggered'
    if warning and warning.last_checked_at > now:
        outcome = 'stale'
    elif evidence['active']:
        if warning is None:
            warning = WarningLog(school_id=run.school_id, class_id=run.class_id, teacher_id=run.teacher_id,
                student_id=student.student_id, type=kind, level=evidence['level'], original_evidence=evidence,
                current_evidence=evidence, first_detected_at=now, last_checked_at=now)
            db.add(warning)
            db.flush()
            outcome = 'created'
            db.add(WarningEvent(warning_id=warning.warning_id, run_id=run.run_id, kind='created', detail=evidence, created_at=now))
        else:
            previous = warning.current_evidence
            # Ignore detection timestamps when distinguishing real evidence changes.
            changed = ({k:v for k,v in previous.items() if k != 'checked_at'} !=
                       {k:v for k,v in evidence.items() if k != 'checked_at'})
            outcome = 'updated' if changed or not warning.condition_active else 'deduplicated'
            if outcome == 'updated':
                db.add(WarningEvent(warning_id=warning.warning_id, run_id=run.run_id, kind='evidence_updated',
                    detail={'before': previous, 'after': evidence}, created_at=now))
            warning.level, warning.current_evidence, warning.condition_active = evidence['level'], evidence, True
            warning.last_checked_at, warning.revision = now, warning.revision+1
    elif warning:
        if warning.condition_active:
            db.add(WarningEvent(warning_id=warning.warning_id, run_id=run.run_id,
                kind='condition_cleared', detail={'before': warning.current_evidence, 'after': evidence}, created_at=now))
        warning.condition_active, warning.current_evidence = False, evidence
        warning.last_checked_at, warning.revision = now, warning.revision+1
        outcome = 'cleared'
    db.add(WarningCheckResult(run_id=run.run_id, student_id=student.student_id, type=kind,
        outcome=outcome, warning_id=warning.warning_id if warning else None, evidence=evidence, checked_at=now))


def process_job(factory, run_id=None, clock=utcnow):
    with factory() as db, write_transaction(db):
        now = clock()
        query = select(WarningCheckRun).where(or_(WarningCheckRun.state == 'queued',
            and_(WarningCheckRun.state == 'running', WarningCheckRun.lease_until < now),
            and_(WarningCheckRun.state == 'failed', WarningCheckRun.attempts < 3)))
        if run_id is not None:
            query = query.where(WarningCheckRun.run_id == run_id)
        run = db.scalar(query.order_by(WarningCheckRun.run_id).limit(1))
        if run is None:
            return False
        token = secrets.token_hex(16)
        run.token, run.state, run.lease_until = token, 'running', now+timedelta(seconds=180)
        run.attempts += 1
        run.as_of, run.error_code, run.finished_at = now, None, None
        if run.student_ids is None:
            run.student_ids = list(db.scalars(select(Student.student_id).where(Student.class_id == run.class_id).order_by(Student.student_id)))
        ident, student_ids = run.run_id, list(run.student_ids)
        # A failed student can be retried without replaying successful rules.
        for failure in db.scalars(select(WarningCheckResult).where(WarningCheckResult.run_id == ident,
                WarningCheckResult.outcome == 'failed')):
            db.delete(failure)
    for index, sid in enumerate(student_ids):
        try:
            with factory() as db, write_transaction(db):
                run = db.get(WarningCheckRun, ident)
                now = clock()
                if run.state != 'running' or run.token != token or run.lease_until < now:
                    return False
                classroom = next((c for c in classes_for(db, run.teacher_id) if c.class_id == run.class_id), None)
                if classroom is None:
                    run.state, run.error_code, run.lease_until = 'cancelled', 'permission_revoked', None
                    return True
                existing = set(db.scalars(select(WarningCheckResult.type).where(WarningCheckResult.run_id == ident,
                    WarningCheckResult.student_id == sid)))
                if set(TITLES).issubset(existing):
                    continue
                student = db.get(Student, sid)
                if student and student.class_id == run.class_id and student.school_id == run.school_id:
                    # The writer is acquired before evidence reads: grades cannot change
                    # between calculation and commit. Only this student's records are loaded.
                    data = ClassEvidence(db, run.teacher_id, classroom, now, student_id=sid)
                    for kind, evidence in evaluate(data, student, last_activity(db, student, now), now).items():
                        apply_detection(db, run, student, kind, evidence, now)
                run.cursor, run.lease_until = index+1, now+timedelta(seconds=180)
        except Exception:
            # Do not log student data or exception payloads from evidence.
            log.warning('预警检查学生项失败 run=%s', ident)
            with factory() as db, write_transaction(db):
                run = db.get(WarningCheckRun, ident)
                if run.token != token or run.state != 'running':
                    return False
                db.add(WarningCheckResult(run_id=ident, student_id=sid, type='student', outcome='failed',
                    evidence={'error_code': 'student_check_failed'}, checked_at=clock()))
    with factory() as db, write_transaction(db):
        run = db.get(WarningCheckRun, ident)
        if run.token != token or run.state != 'running' or run.lease_until < clock():
            return False
        failures = db.scalar(select(func.count()).select_from(WarningCheckResult).where(
            WarningCheckResult.run_id == ident, WarningCheckResult.outcome == 'failed'))
        run.state, run.error_code = ('failed', 'student_check_failed') if failures else ('completed', None)
        run.cursor, run.finished_at, run.lease_until = len(student_ids), clock(), None
    return True


def process_warning(db, user, warning_id, data):
    with write_transaction(db):
        obj = warning_guard(db, user, warning_id)
        request_hash = digest([warning_id, data.action, data.note, data.expected_revision])
        prior = db.scalar(select(WarningEvent).where(WarningEvent.actor_account_id == user.account_id,
            WarningEvent.request_key == data.request_key))
        if prior:
            if prior.request_hash != request_hash:
                raise HTTPException(409, '请求键已用于其他处理动作')
            return warning_info(db, obj, True)
        if obj.status != 'pending' or obj.revision != data.expected_revision:
            raise HTTPException(409, '预警已更新或已处理，请刷新后确认')
        obj.status, obj.note = data.action, data.note
        obj.processed_by, obj.processed_at = user.account_id, utcnow()
        obj.revision += 1
        db.add(WarningEvent(warning_id=warning_id, actor_account_id=user.account_id, request_key=data.request_key,
            request_hash=request_hash, kind=data.action, detail={'note': data.note, 'revision': obj.revision}))
        db.flush()
        return warning_info(db, obj, True)


class WarningWorker:
    def __init__(self, factory):
        self.factory, self.closed, self.signal = factory, threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self.loop, name='learning-warnings', daemon=True)

    def start(self):
        self.thread.start()

    def wake(self):
        self.signal.set()

    def stop(self):
        self.closed.set()
        self.signal.set()
        self.thread.join(timeout=10)

    def loop(self):
        last_enqueue = None
        while not self.closed.is_set():
            try:
                now = utcnow()
                if last_enqueue is None or now-last_enqueue >= timedelta(seconds=60):
                    enqueue_daily(self.factory, now)
                    last_enqueue = now
                if process_job(self.factory):
                    continue
            except Exception:
                log.warning('预警任务暂不可用，请检查迁移与数据库状态')
            self.signal.wait(3)
            self.signal.clear()
