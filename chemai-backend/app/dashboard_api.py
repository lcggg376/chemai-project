"""Teacher dashboard aggregation and object-scoped warning management."""
import base64
import json
from collections import Counter
from datetime import datetime
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import select

from .api import DB, PositiveID, Offset, Limit
from .auth import Principal, current_user
from .models import Student
from .analytics_models import WarningLog, WarningCheckRun
from .services import learning_analytics as analytics, early_warning as warnings
from .services.diagnosis import write_transaction

router = APIRouter(prefix='/api/dashboard', tags=['教师学情'])
warning_router = APIRouter(prefix='/api/warning', tags=['学情预警'])
User = Annotated[Principal, Depends(current_user)]
Source = Literal['exam', 'adaptive', 'review', 'reinforcement', 'legacy_practice']
WarningType = Literal['no_login', 'score_drop', 'high_error_rate', 'consecutive_low_score']
Level = Literal['info', 'warning', 'critical']
Status = Literal['pending', 'processed', 'ignored']
ClassID = Annotated[int | None, Query(gt=0, le=2**63-1)]


def class_items(db, user):
    if user.role != 'teacher':
        raise HTTPException(403, '仅教师可查看学情')
    return [{'class_id': c.class_id, 'name': c.name} for c in analytics.classes_for(db, user.profile_id)]


def evidence(db, user, class_id, student_id=None):
    return analytics.ClassEvidence(db, user.profile_id, analytics.guard_class(db, user, class_id), student_id=student_id)


@router.get('/')
def dashboard(db: DB, user: User, class_id: ClassID = None, source: Source = 'exam'):
    items = class_items(db, user)
    ident = class_id if class_id is not None else (items[0]['class_id'] if items else None)
    return {'classes': items, 'selected_class_id': ident,
            'panel': evidence(db, user, ident).overview(db, source) if ident else None}


@router.get('/classes')
def classes(db: DB, user: User):
    items = class_items(db, user)
    return {'items': items, 'total': len(items)}


@router.get('/class/{class_id}')
def panel(class_id: PositiveID, db: DB, user: User, source: Source = 'exam'):
    return evidence(db, user, class_id).overview(db, source)


@router.get('/class/{class_id}/trend')
def trend(class_id: PositiveID, db: DB, user: User):
    data = evidence(db, user, class_id)
    return {'items': data.trend(), 'meta': data.meta('exam')}


@router.get('/class/{class_id}/knowledge')
def knowledge(class_id: PositiveID, db: DB, user: User, source: Source = 'exam', offset: Offset = 0, limit: Limit = 20):
    data = evidence(db, user, class_id)
    rows = data.knowledge(source)
    return {'items': rows[offset:offset+limit], 'total': len(rows), 'offset': offset, 'limit': limit, 'meta': data.meta(source)}


@router.get('/class/{class_id}/heatmap')
def heatmap(class_id: PositiveID, db: DB, user: User, source: Source = 'exam', offset: Offset = 0, limit: Limit = 20):
    return evidence(db, user, class_id).heatmap(source, offset, limit)


@router.get('/class/{class_id}/student/{student_id}')
def student_detail(class_id: PositiveID, student_id: PositiveID, db: DB, user: User, source: Source = 'exam'):
    data = evidence(db, user, class_id, student_id)
    result = data.student_info(student_id, source)
    result['last_answer_at'] = analytics.last_activity(db, data.by_student[student_id], data.now)
    return result


@router.get('/class/{class_id}/student/{student_id}/activities')
def activities(class_id: PositiveID, student_id: PositiveID, db: DB, user: User,
               cursor: Annotated[str | None, Query(max_length=1000)] = None, limit: Limit = 20):
    data = evidence(db, user, class_id, student_id)
    data.student_info(student_id)
    rows = sorted((r for r in data.activities if r['student_id'] == student_id and r['time'] <= data.now),
                  key=lambda r: (r['time'], r['key']), reverse=True)
    if cursor:
        try:
            time, key = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            time = datetime.fromisoformat(time)
            if not time.tzinfo or not isinstance(key, str):
                raise ValueError()
            rows = [r for r in rows if (r['time'], r['key']) < (time, key)]
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise HTTPException(422, '活动分页游标无效')
    items = rows[:limit]
    next_cursor = (base64.urlsafe_b64encode(json.dumps([items[-1]['time'].isoformat(), items[-1]['key']]).encode()).decode()
                   if len(rows) > limit else None)
    return {'items': items, 'next_cursor': next_cursor, 'meta': data.meta('exam')}


def warning_list(db, user, class_id=None, status='pending', type=None, level=None, student_id=None, offset=0, limit=20):
    query = warnings.visible_warnings(db, user)
    if class_id:
        analytics.guard_class(db, user, class_id)
        query = query.where(WarningLog.class_id == class_id)
    if student_id:
        student = db.get(Student, student_id)
        if student is None:
            raise HTTPException(404, '学生不存在')
        analytics.guard_class(db, user, student.class_id)
        query = query.where(WarningLog.student_id == student_id)
    for column, value in [(WarningLog.status, status), (WarningLog.type, type), (WarningLog.level, level)]:
        if value:
            query = query.where(column == value)
    from sqlalchemy import case, func
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    objects = db.scalars(query.order_by(case((WarningLog.level == 'critical', 3),
        (WarningLog.level == 'warning', 2), else_=1).desc(), WarningLog.last_checked_at.desc(),
        WarningLog.warning_id.desc()).offset(offset).limit(limit)).all()
    return {'items': [warnings.warning_info(db, w) for w in objects], 'total': total, 'offset': offset, 'limit': limit}


@warning_router.get('')
def warning_all(db: DB, user: User, class_id: ClassID = None, status: Status | None = 'pending',
                type: WarningType | None = None, level: Level | None = None, offset: Offset = 0, limit: Limit = 20):
    return warning_list(db, user, class_id, status, type, level, offset=offset, limit=limit)


@warning_router.get('/pending')
def pending(db: DB, user: User, class_id: ClassID = None,
            type: WarningType | None = None, level: Level | None = None, offset: Offset = 0, limit: Limit = 20):
    return warning_list(db, user, class_id, 'pending', type, level, offset=offset, limit=limit)


@warning_router.get('/student/{student_id}')
def student_history(student_id: PositiveID, db: DB, user: User, status: Status | None = None, offset: Offset = 0, limit: Limit = 20):
    return warning_list(db, user, status=status, student_id=student_id, offset=offset, limit=limit)


def summary(db, user, class_id=None):
    query = warnings.visible_warnings(db, user)
    if class_id:
        analytics.guard_class(db, user, class_id)
        query = query.where(WarningLog.class_id == class_id)
    rows = db.scalars(query).all()
    pending = [r for r in rows if r.status == 'pending']
    return {'total': len(pending), 'by_type': dict(Counter(r.type for r in pending)),
        'by_level': dict(Counter(r.level for r in pending)), 'critical_count': sum(r.level == 'critical' for r in pending),
        'archived_count': len(rows)-len(pending), 'checks': warnings.check_times(db, user, class_id),
        'schedule': '每天00:00 UTC（北京时间08:00）'}


@warning_router.get('/summary')
def all_summary(db: DB, user: User):
    return summary(db, user)


@warning_router.get('/class/{class_id}/summary')
def class_summary(class_id: PositiveID, db: DB, user: User):
    return summary(db, user, class_id)


class ProcessBody(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    action: Literal['processed', 'ignored']
    note: str | None = Field(default=None, max_length=1000)
    expected_revision: Annotated[StrictInt, Field(ge=0)]
    request_key: str = Field(min_length=8, max_length=100, pattern=r'^[a-zA-Z0-9_-]+$')


@warning_router.put('/{warning_id}/process')
def process(warning_id: PositiveID, body: ProcessBody, db: DB, user: User):
    return warnings.process_warning(db, user, warning_id, body)


class CheckBody(BaseModel):
    model_config = ConfigDict(extra='forbid')
    class_id: Annotated[StrictInt | None, Field(gt=0, le=2**63-1)] = None
    request_key: str = Field(min_length=8, max_length=100, pattern=r'^[a-zA-Z0-9_-]+$')


@warning_router.post('/check', status_code=202)
def check(body: CheckBody, request: Request, db: DB, user: User):
    result = warnings.enqueue_manual(db, user, body.class_id, body.request_key)
    worker = getattr(request.app.state, 'warning_worker', None)
    if worker:
        worker.wake()
    return {'items': result}


@warning_router.get('/check/{run_id}')
def check_state(run_id: PositiveID, db: DB, user: User):
    return warnings.run_info(db, warnings.run_guard(db, user, run_id))


@warning_router.post('/check/{run_id}/retry', status_code=202)
def check_retry(run_id: PositiveID, request: Request, db: DB, user: User):
    with write_transaction(db):
        obj = warnings.run_guard(db, user, run_id)
        if obj.state == 'failed':
            obj.state, obj.attempts, obj.error_code, obj.finished_at = 'queued', 0, None, None
        elif obj.state not in ('queued', 'running'):
            raise HTTPException(409, '此检查已结束，请发起新的检查')
        result = warnings.run_info(db, obj)
    worker = getattr(request.app.state, 'warning_worker', None)
    if worker:
        worker.wake()
    return result


@warning_router.get('/{warning_id}')
def warning_detail(warning_id: PositiveID, db: DB, user: User):
    return warnings.warning_info(db, warnings.warning_guard(db, user, warning_id), True)
