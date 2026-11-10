"""Observe supported ORM writes before commit: event and source share a transaction.

No network, no nested commit and no historical score backfill. Rollback clears
the collected objects as well as all outbox writes.
"""
import weakref
from decimal import Decimal
from sqlalchemy import event, select, inspect
from sqlalchemy.orm import Session
from ..models import ExamRecord, StudentAnswer, ExamPaperQuestion, Student
from ..practice_models import PracticeAnswer, PracticeItem, PracticeSession, PracticeRecipient, PracticeAssignment
from ..student_models import StudentPlan
from ..analytics_models import WarningLog
from ..parent_models import ParentDirty, PublicState, ActivityDay
from ..database import utcnow

WATCHED = (ExamRecord, StudentAnswer, ExamPaperQuestion, PracticeAnswer, PracticeItem,
           PracticeSession, PracticeRecipient, StudentPlan, WarningLog, ActivityDay)


@event.listens_for(Session, 'before_flush')
def collect(db, *_):
    objects = [o for o in db.new.union(db.dirty).union(db.deleted) if isinstance(o, WATCHED)
        and (o in db.new or o in db.deleted or db.is_modified(o, include_collections=False))]
    if not objects:
        return
    if '_parent_schema' not in db.info:
        db.info['_parent_schema'] = inspect(db.connection()).has_table('learning_notification_events')
    if not db.info['_parent_schema']:
        return  # Historical migration fixtures have no notification domain yet.
    db.info.setdefault('_parent_pending', weakref.WeakSet()).update(objects)


@event.listens_for(Session, 'after_flush')
def remember_ids(db, *_):
    # Holding source ORM objects across flush changes their normal weak identity
    # lifecycle (including Numeric normalization used by diagnosis fingerprints).
    changed = db.info.setdefault('_parent_changed', set())
    for obj in db.info.pop('_parent_pending', ()):
        if isinstance(obj, (ExamRecord, StudentAnswer)):
            changed.add(('record', obj.record_id))
        elif isinstance(obj, ExamPaperQuestion):
            changed.add(('paper', obj.paper_id))
        elif isinstance(obj, PracticeSession):
            changed.add(('student', obj.student_id))
        elif isinstance(obj, PracticeItem):
            changed.add(('session', obj.session_id))
        elif isinstance(obj, PracticeAnswer):
            changed.add(('item', obj.item_id))
        elif isinstance(obj, ActivityDay):
            changed.add(('account', obj.account_id))
        elif isinstance(obj, WarningLog):
            changed.add(('warning', obj.warning_id))
        elif isinstance(obj, PracticeRecipient):
            changed.add(('recipient', obj.recipient_id))
        elif isinstance(obj, StudentPlan):
            changed.add(('plan', obj.plan_id))


@event.listens_for(Session, 'after_rollback')
@event.listens_for(Session, 'after_commit')
def clear(db):
    db.info.pop('_parent_changed', None)
    db.info.pop('_parent_pending', None)


@event.listens_for(Session, 'before_commit')
def publish_changes(db):
    db.flush()
    changed = db.info.pop('_parent_changed', set())
    if not changed:
        return
    from .learning_notifications import emit, emit_warning
    from .exam_evidence import times
    from ..models import Account
    records, students = set(), set()
    for kind, ident in changed:
        if kind == 'record':
            records.add(ident)
        elif kind == 'paper':
            records.update(db.scalars(select(ExamRecord.record_id).where(ExamRecord.paper_id == ident)))
        elif kind == 'student':
            students.add(ident)
        elif kind in ('session', 'item'):
            item = db.get(PracticeItem, ident) if kind == 'item' else None
            session = db.get(PracticeSession, item.session_id if item else ident) if kind == 'session' or item else None
            if session:
                students.add(session.student_id)
        elif kind == 'account':
            student_id = db.scalar(select(Account.student_id).where(Account.account_id == ident))
            students.add(student_id)
        elif kind == 'warning':
            obj = db.get(WarningLog, ident)
            if obj is not None:
                emit_warning(db, obj)
        elif kind == 'recipient':
            obj = db.get(PracticeRecipient, ident)
            if obj is None:
                continue
            assignment = db.get(PracticeAssignment, obj.assignment_id)
            if assignment:
                emit(db, obj.student_id, 'practice_assigned', f'assignment:{obj.assignment_id}:{obj.student_id}',
                    {'title': '老师布置了新的练习', 'body': '可在学生练习页面查看并完成。',
                     'assignment_id': obj.assignment_id, 'target': {'type': 'assignment', 'id': obj.assignment_id}})
        elif kind == 'plan':
            obj = db.get(StudentPlan, ident)
            if obj is None or obj.state != 'active':
                continue
            student_id = db.scalar(select(Account.student_id).where(Account.account_id == obj.account_id))
            if student_id:
                emit(db, student_id, 'learning_plan', f'plan:{obj.plan_id}:activated',
                    {'title': '孩子启用了新的学习计划', 'body': (obj.content or {}).get('title', '个人学习计划'),
                     'plan_id': obj.plan_id, 'target': {'type': 'plan', 'id': obj.plan_id}})
    for ident in records:
        record = db.get(ExamRecord, ident)
        if record is None:
            continue
        students.add(record.student_id)
        # Query scalar facts without expiring or mutating the caller's answers.
        items = list(db.execute(select(ExamPaperQuestion.item_id, ExamPaperQuestion.max_score).where(
            ExamPaperQuestion.paper_id == record.paper_id)))
        answers = dict(db.execute(select(StudentAnswer.item_id, StudentAnswer.score).where(StudentAnswer.record_id == ident)).all())
        when = times(db, [record])[ident] or record.taken_at
        confirmed = bool(record.completed_at and items and len(answers) == len(items) and when <= utcnow()
            and all(i in answers and 0 <= answers[i] <= maximum for i, maximum in items))
        row = {'source': 'legacy_practice' if record.paper.type == 'practice' else 'exam',
            'state': 'confirmed' if confirmed else 'pending', 'name': record.paper.name, 'taken_at': when,
            'score': str(sum(answers.values(), Decimal(0))) if confirmed else None,
            'max_score': str(sum((m for _, m in items), Decimal(0))) if confirmed else None}
        key = f'exam:{ident}'
        if row and row['source'] == 'exam' and (row['state'] == 'confirmed' or db.get(PublicState, key)):
            emit(db, record.student_id, 'exam_graded', key, {'title': f"考试结果：{row['name']}",
                'body': '正式考试结果已更新' if row['state'] == 'confirmed' else '结果当前待确认',
                'record_id': ident, 'score': row['score'], 'max_score': row['max_score'],
                'taken_at': row['taken_at'], 'status': row['state'], 'target': {'type': 'report'}})
    for student_id in students-{None}:
        if db.get(Student, student_id) is None:
            continue
        dirty = db.get(ParentDirty, student_id)
        if dirty is None:
            db.add(ParentDirty(student_id=student_id, revision=1, updated_at=utcnow()))
        else:
            dirty.revision += 1
            dirty.updated_at = utcnow()
