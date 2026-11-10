"""Parent projections, private conversations and account-scoped LMS delivery."""
from sqlalchemy import (Integer, String, Text, JSON, ForeignKey, UniqueConstraint,
                        CheckConstraint, Index, text)
from sqlalchemy.orm import mapped_column
from .database import Base, UTCDateTime, utcnow


class WeeklyReport(Base):
    __tablename__ = 'parent_weekly_reports'
    __table_args__ = (UniqueConstraint('student_id', 'week_start', name='uq_parent_report_week'),)
    report_id = mapped_column(Integer, primary_key=True)
    student_id = mapped_column(ForeignKey('students.student_id'), nullable=False, index=True)
    week_start = mapped_column(String(10), nullable=False)
    head_revision = mapped_column(Integer, nullable=False, default=0)
    next_revision = mapped_column(Integer, nullable=False, default=0)
    dirty = mapped_column(Integer, nullable=False, default=0)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ReportVersion(Base):
    __tablename__ = 'parent_report_versions'
    __table_args__ = (UniqueConstraint('report_id', 'revision', name='uq_parent_report_revision'),
        CheckConstraint("state IN ('queued','running','succeeded','failed','interrupted','superseded')", name='report_state'),
        Index('uq_parent_report_active', 'report_id', unique=True,
              sqlite_where=text("state IN ('queued','running')")))
    version_id = mapped_column(Integer, primary_key=True)
    report_id = mapped_column(ForeignKey('parent_weekly_reports.report_id'), nullable=False, index=True)
    revision = mapped_column(Integer, nullable=False)
    basis_hash = mapped_column(String(64), nullable=False)
    facts = mapped_column(JSON, nullable=False)
    interpretation = mapped_column(JSON)
    state = mapped_column(String(20), nullable=False, default='queued', index=True)
    error = mapped_column(String(200))
    error_code = mapped_column(String(60))
    token = mapped_column(String(64))
    lease_until = mapped_column(UTCDateTime())
    started_external = mapped_column(Integer, nullable=False, default=0)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ParentRequest(Base):
    __tablename__ = 'parent_requests'
    __table_args__ = (UniqueConstraint('account_id', 'request_key', name='uq_parent_request_key'),)
    receipt_id = mapped_column(Integer, primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False)
    request_key = mapped_column(String(100), nullable=False)
    request_hash = mapped_column(String(64), nullable=False)
    version_id = mapped_column(ForeignKey('parent_report_versions.version_id'), nullable=False)


class ParentDirty(Base):
    __tablename__ = 'parent_dirty_students'
    student_id = mapped_column(ForeignKey('students.student_id'), primary_key=True)
    revision = mapped_column(Integer, nullable=False, default=0)
    updated_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class PublicState(Base):
    __tablename__ = 'learning_public_states'
    key = mapped_column(String(160), primary_key=True)
    fingerprint = mapped_column(String(64), nullable=False)
    revision = mapped_column(Integer, nullable=False, default=0)


class NotificationEvent(Base):
    __tablename__ = 'learning_notification_events'
    event_id = mapped_column(Integer, primary_key=True)
    domain_key = mapped_column(String(200), nullable=False, unique=True)
    student_id = mapped_column(ForeignKey('students.student_id'), nullable=False, index=True)
    kind = mapped_column(String(40), nullable=False)
    logical_key = mapped_column(String(160), nullable=False)
    source_revision = mapped_column(Integer, nullable=False)
    payload = mapped_column(JSON, nullable=False)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class Delivery(Base):
    __tablename__ = 'learning_notification_deliveries'
    __table_args__ = (UniqueConstraint('event_id', 'account_id', 'scope_key', name='uq_learning_delivery_recipient'),
        CheckConstraint("state IN ('queued','running','delivered','cancelled','failed')", name='delivery_state'))
    delivery_id = mapped_column(Integer, primary_key=True)
    event_id = mapped_column(ForeignKey('learning_notification_events.event_id'), nullable=False)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    scope_key = mapped_column(String(100), nullable=False)
    binding_id = mapped_column(ForeignKey('student_parent_bindings.binding_id'))
    access_epoch = mapped_column(Integer, nullable=False, default=0)
    state = mapped_column(String(20), nullable=False, default='queued', index=True)
    attempts = mapped_column(Integer, nullable=False, default=0)
    next_attempt = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    token = mapped_column(String(64))
    lease_until = mapped_column(UTCDateTime())
    error = mapped_column(String(100))


class Notification(Base):
    __tablename__ = 'learning_notifications'
    __table_args__ = (UniqueConstraint('account_id', 'scope_key', 'logical_key', name='uq_learning_notification_logical'),
        CheckConstraint('revision > 0 AND read_revision >= 0 AND read_revision <= revision', name='notification_versions'))
    notification_id = mapped_column(Integer, primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    student_id = mapped_column(ForeignKey('students.student_id'), nullable=False, index=True)
    scope_key = mapped_column(String(100), nullable=False)
    binding_id = mapped_column(ForeignKey('student_parent_bindings.binding_id'))
    access_epoch = mapped_column(Integer, nullable=False, default=0)
    logical_key = mapped_column(String(160), nullable=False)
    kind = mapped_column(String(40), nullable=False)
    source_revision = mapped_column(Integer, nullable=False)
    revision = mapped_column(Integer, nullable=False, default=1)
    read_revision = mapped_column(Integer, nullable=False, default=0)
    payload = mapped_column(JSON, nullable=False)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    updated_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow, index=True)


class Announcement(Base):
    __tablename__ = 'learning_announcements'
    __table_args__ = (UniqueConstraint('account_id', 'request_key', name='uq_learning_announcement_request'),)
    announcement_id = mapped_column(Integer, primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    request_key = mapped_column(String(100), nullable=False)
    request_hash = mapped_column(String(64), nullable=False)
    title = mapped_column(String(120), nullable=False)
    body = mapped_column(Text, nullable=False)
    class_ids = mapped_column(JSON, nullable=False)
    audience = mapped_column(String(20), nullable=False)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ActivityClock(Base):
    __tablename__ = 'student_activity_clocks'
    active = mapped_column(Integer, nullable=False, default=1)
    account_id = mapped_column(ForeignKey('accounts.account_id'), primary_key=True)
    last_seen = mapped_column(UTCDateTime(), nullable=False)


class ActivityDay(Base):
    __tablename__ = 'student_activity_days'
    __table_args__ = (UniqueConstraint('account_id', 'day', name='uq_student_activity_day'),
        CheckConstraint('seconds >= 0 AND seconds <= 86400', name='activity_seconds'))
    activity_id = mapped_column(Integer, primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False)
    day = mapped_column(String(10), nullable=False)
    seconds = mapped_column(Integer, nullable=False, default=0)


class ParentConversation(Base):
    __tablename__ = 'parent_conversations'
    conversation_id = mapped_column(Integer, primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    student_id = mapped_column(ForeignKey('students.student_id'), nullable=False)
    binding_id = mapped_column(ForeignKey('student_parent_bindings.binding_id'), nullable=False)
    access_epoch = mapped_column(Integer, nullable=False)
    title = mapped_column(String(100), nullable=False, default='孩子的学习近况')
    deleted = mapped_column(Integer, nullable=False, default=0)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ParentRun(Base):
    __tablename__ = 'parent_runs'
    __table_args__ = (UniqueConstraint('account_id', 'request_key', name='uq_parent_run_request'),
        CheckConstraint("state IN ('queued','running','succeeded','failed','cancelled','interrupted')", name='parent_run_state'),
        Index('uq_parent_conversation_active', 'conversation_id', unique=True,
              sqlite_where=text("state IN ('queued','running')")))
    run_id = mapped_column(Integer, primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    conversation_id = mapped_column(ForeignKey('parent_conversations.conversation_id'), nullable=False)
    request_key = mapped_column(String(100), nullable=False)
    request_hash = mapped_column(String(64), nullable=False)
    text = mapped_column(Text, nullable=False)
    auth_version = mapped_column(Integer, nullable=False)
    state = mapped_column(String(20), nullable=False, default='queued', index=True)
    token = mapped_column(String(64))
    lease_until = mapped_column(UTCDateTime())
    error = mapped_column(String(200))
    error_code = mapped_column(String(60))
    started_external = mapped_column(Integer, nullable=False, default=0)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ParentMessage(Base):
    __tablename__ = 'parent_messages'
    message_id = mapped_column(Integer, primary_key=True)
    conversation_id = mapped_column(ForeignKey('parent_conversations.conversation_id'), nullable=False, index=True)
    run_id = mapped_column(ForeignKey('parent_runs.run_id'), nullable=False)
    role = mapped_column(String(20), nullable=False)
    text = mapped_column(Text, nullable=False)


class ParentStreamEvent(Base):
    __tablename__ = 'parent_stream_events'
    __table_args__ = (UniqueConstraint('run_id', 'sequence', name='uq_parent_stream_sequence'),)
    event_id = mapped_column(Integer, primary_key=True)
    run_id = mapped_column(ForeignKey('parent_runs.run_id'), nullable=False, index=True)
    sequence = mapped_column(Integer, nullable=False)
    kind = mapped_column(String(30), nullable=False)
    data = mapped_column(JSON, nullable=False)
