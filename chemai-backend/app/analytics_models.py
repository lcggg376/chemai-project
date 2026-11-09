"""Teacher-scoped warnings, resumable scans and append-only audit facts."""
from sqlalchemy import (Boolean, CheckConstraint, ForeignKey, ForeignKeyConstraint,
                        Index, Integer, JSON, String, Text, UniqueConstraint, event, text)
from sqlalchemy.orm import Mapped, mapped_column, Session
from .database import Base, UTCDateTime, utcnow


class WarningLog(Base):
    __tablename__ = 'warning_logs'
    __table_args__ = (
        ForeignKeyConstraint(['teacher_id', 'school_id'], ['teachers.teacher_id', 'teachers.school_id']),
        ForeignKeyConstraint(['student_id', 'school_id'], ['students.student_id', 'students.school_id']),
        ForeignKeyConstraint(['class_id', 'school_id'], ['classes.class_id', 'classes.school_id']),
        CheckConstraint("status IN ('pending','processed','ignored')", name='warning_status'),
        CheckConstraint("level IN ('info','warning','critical')", name='warning_level'),
        CheckConstraint("type IN ('no_login','score_drop','high_error_rate','consecutive_low_score')", name='warning_type'),
        CheckConstraint('revision >= 0', name='warning_revision'),
        Index('uq_warning_pending', 'teacher_id', 'student_id', 'type', unique=True,
              sqlite_where=text("status = 'pending'")),
        Index('ix_warning_scope', 'teacher_id', 'class_id', 'status'))
    warning_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer)
    teacher_id: Mapped[int] = mapped_column(Integer)
    class_id: Mapped[int] = mapped_column(Integer)
    student_id: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(40))
    level: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default='pending')
    original_evidence: Mapped[dict] = mapped_column(JSON)
    current_evidence: Mapped[dict] = mapped_column(JSON)
    condition_active: Mapped[bool] = mapped_column(Boolean, default=True)
    first_detected_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)
    last_checked_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)
    processed_by: Mapped[int | None] = mapped_column(ForeignKey('accounts.account_id'))
    processed_at: Mapped[object | None] = mapped_column(UTCDateTime())
    note: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, default=0)


class WarningCheckRun(Base):
    __tablename__ = 'warning_check_runs'
    __table_args__ = (
        ForeignKeyConstraint(['teacher_id', 'school_id'], ['teachers.teacher_id', 'teachers.school_id']),
        ForeignKeyConstraint(['class_id', 'school_id'], ['classes.class_id', 'classes.school_id']),
        CheckConstraint("state IN ('queued','running','completed','failed','cancelled')", name='warning_run_state'),
        CheckConstraint("origin IN ('daily','manual')", name='warning_run_origin'),
        Index('ix_warning_run_queue', 'state', 'lease_until'))
    run_id: Mapped[int] = mapped_column(primary_key=True)
    request_key: Mapped[str] = mapped_column(String(250), unique=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    scope: Mapped[list] = mapped_column(JSON, default=list)
    origin: Mapped[str] = mapped_column(String(10))
    teacher_id: Mapped[int] = mapped_column(Integer)
    school_id: Mapped[int] = mapped_column(Integer)
    class_id: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default='queued')
    cursor: Mapped[int] = mapped_column(Integer, default=0)
    student_ids: Mapped[list | None] = mapped_column(JSON)
    token: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[object | None] = mapped_column(UTCDateTime())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)
    as_of: Mapped[object | None] = mapped_column(UTCDateTime())
    finished_at: Mapped[object | None] = mapped_column(UTCDateTime())


class WarningCheckResult(Base):
    __tablename__ = 'warning_check_results'
    __table_args__ = (UniqueConstraint('run_id', 'student_id', 'type', name='uq_warning_check_result'),)
    result_id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('warning_check_runs.run_id'), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.student_id'))
    type: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(30))
    warning_id: Mapped[int | None] = mapped_column(ForeignKey('warning_logs.warning_id'))
    evidence: Mapped[dict] = mapped_column(JSON)
    checked_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class WarningEvent(Base):
    __tablename__ = 'warning_events'
    __table_args__ = (UniqueConstraint('actor_account_id', 'request_key', name='uq_warning_process_request'),)
    event_id: Mapped[int] = mapped_column(primary_key=True)
    warning_id: Mapped[int] = mapped_column(ForeignKey('warning_logs.warning_id'), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey('warning_check_runs.run_id'))
    actor_account_id: Mapped[int | None] = mapped_column(ForeignKey('accounts.account_id'))
    request_key: Mapped[str | None] = mapped_column(String(100))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


@event.listens_for(Session, 'before_flush')
def audit_is_append_only(db, *_):
    for obj in db.dirty.union(db.deleted):
        if isinstance(obj, WarningEvent) and (obj in db.deleted or db.is_modified(obj)):
            raise ValueError('预警审计只允许追加')
