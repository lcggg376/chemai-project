"""Student-owned learning experience. Credentials remain on Account."""
from sqlalchemy import Integer, String, Text, JSON, ForeignKey, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import mapped_column
from .database import Base, UTCDateTime, utcnow


class Owned:
    account_id = mapped_column(Integer, ForeignKey('accounts.account_id'), nullable=False, index=True)
    created_at = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class StudentConversation(Owned, Base):
    __tablename__ = 'student_conversations'
    conversation_id = mapped_column(Integer, primary_key=True)
    title = mapped_column(String(100), nullable=False, default='新的化学问题')
    deleted = mapped_column(Integer, nullable=False, default=0)


class StudentRun(Owned, Base):
    __tablename__ = 'student_runs'
    __table_args__ = (UniqueConstraint('account_id', 'request_key', name='uq_student_runs_account_request'),)
    run_id = mapped_column(Integer, primary_key=True)
    conversation_id = mapped_column(Integer, ForeignKey('student_conversations.conversation_id'), index=True)
    kind = mapped_column(String(20), nullable=False)
    request_key = mapped_column(String(100), nullable=False)
    request_hash = mapped_column(String(64), nullable=False)
    payload = mapped_column(JSON, nullable=False, default=dict)
    result = mapped_column(JSON)
    state = mapped_column(String(20), nullable=False, default='pending', index=True)
    error = mapped_column(String(200))
    token = mapped_column(String(64))
    lease_until = mapped_column(UTCDateTime())
    auth_version = mapped_column(Integer, nullable=False, default=0)
    protocol_version = mapped_column(Integer, nullable=False, default=1, server_default='1')


class StudentToolInvocation(Base):
    __tablename__ = 'student_tool_invocations'
    __table_args__ = (UniqueConstraint('run_id', 'tool_call_id', name='uq_student_tool_run_call'),)
    invocation_id = mapped_column(Integer, primary_key=True)
    run_id = mapped_column(Integer, ForeignKey('student_runs.run_id'), nullable=False, index=True)
    tool_call_id = mapped_column(String(100), nullable=False)
    step = mapped_column(Integer, nullable=False)
    name = mapped_column(String(80), nullable=False)
    args_hash = mapped_column(String(64), nullable=False)
    arguments = mapped_column(JSON, nullable=False)
    state = mapped_column(String(20), nullable=False, default='started')
    result = mapped_column(JSON)
    started_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)
    ended_at = mapped_column(UTCDateTime())


class StudentMessage(Owned, Base):
    __tablename__ = 'student_messages'
    message_id = mapped_column(Integer, primary_key=True)
    conversation_id = mapped_column(Integer, ForeignKey('student_conversations.conversation_id'), nullable=False, index=True)
    run_id = mapped_column(Integer, ForeignKey('student_runs.run_id'), nullable=False, index=True)
    role = mapped_column(String(20), nullable=False)
    text = mapped_column(Text, nullable=False, default='')


class StudentChatEvent(Base):
    __tablename__ = 'student_chat_events'
    __table_args__ = (UniqueConstraint('run_id', 'sequence', name='uq_student_events_run_sequence'),)
    event_id = mapped_column(Integer, primary_key=True)
    run_id = mapped_column(Integer, ForeignKey('student_runs.run_id'), nullable=False, index=True)
    sequence = mapped_column(Integer, nullable=False)
    kind = mapped_column(String(30), nullable=False)
    data = mapped_column(JSON, nullable=False)


class StudentAttachment(Owned, Base):
    __tablename__ = 'student_attachments'
    attachment_id = mapped_column(Integer, primary_key=True)
    storage_key = mapped_column(String(80), nullable=False, unique=True)
    state = mapped_column(String(20), nullable=False, default='pending')
    raw_text = mapped_column(Text, nullable=False, default='')
    text = mapped_column(Text, nullable=False, default='')
    revision = mapped_column(Integer, nullable=False, default=0)
    error = mapped_column(String(200))


class StudentPlan(Owned, Base):
    __tablename__ = 'student_plans'
    __table_args__ = (
        UniqueConstraint('source_draft_id', 'source_revision', 'account_id', name='uq_student_plan_teacher_version'),
        CheckConstraint("(origin_kind = 'personal' AND run_id IS NOT NULL AND source_draft_id IS NULL AND created_by_teacher_id IS NULL AND source_revision IS NULL) OR (origin_kind = 'teacher' AND run_id IS NULL AND source_draft_id IS NOT NULL AND created_by_teacher_id IS NOT NULL AND source_revision IS NOT NULL AND source_revision > 0)", name='plan_origin'),)
    plan_id = mapped_column(Integer, primary_key=True)
    run_id = mapped_column(Integer, ForeignKey('student_runs.run_id'), unique=True)
    origin_kind = mapped_column(String(20), nullable=False, default='personal', server_default='personal')
    created_by_teacher_id = mapped_column(ForeignKey('teachers.teacher_id'))
    source_draft_id = mapped_column(ForeignKey('agent_plan_drafts.draft_id'))
    source_revision = mapped_column(Integer)
    state = mapped_column(String(20), nullable=False, default='generating')
    revision = mapped_column(Integer, nullable=False, default=0)
    basis_hash = mapped_column(String(64), nullable=False)
    basis = mapped_column(JSON, nullable=False)
    content = mapped_column(JSON)


class StudentPlanLink(Base):
    __tablename__ = 'student_plan_links'
    __table_args__ = (UniqueConstraint('plan_id', 'task_key', name='uq_student_plan_links_task'),)
    link_id = mapped_column(Integer, primary_key=True)
    plan_id = mapped_column(Integer, ForeignKey('student_plans.plan_id'), nullable=False, index=True)
    task_key = mapped_column(String(40), nullable=False)
    session_id = mapped_column(Integer, ForeignKey('practice_sessions.session_id'), nullable=False)


class StudentInvite(Owned, Base):
    __tablename__ = 'student_invites'
    invite_id = mapped_column(Integer, primary_key=True)
    student_id = mapped_column(Integer, ForeignKey('students.student_id'), nullable=False, index=True)
    code_hash = mapped_column(String(64), nullable=False, unique=True)
    expires_at = mapped_column(UTCDateTime(), nullable=False)
    consumed_by = mapped_column(Integer, ForeignKey('accounts.account_id'))
    binding_id = mapped_column(Integer, ForeignKey('student_parent_bindings.binding_id'))
    revoked = mapped_column(Integer, nullable=False, default=0)


class StudentAudit(Owned, Base):
    __tablename__ = 'student_audits'
    audit_id = mapped_column(Integer, primary_key=True)
    kind = mapped_column(String(30), nullable=False, index=True)
    detail = mapped_column(JSON, nullable=False, default=dict)


class StudentRateLimit(Base):
    __tablename__ = 'student_rate_limits'
    key = mapped_column(String(160), primary_key=True)
    expires_at = mapped_column(UTCDateTime(), nullable=False)
    count = mapped_column(Integer, nullable=False, default=0)


class FamilyReceipt(Owned, Base):
    __tablename__ = 'family_receipts'
    __table_args__ = (UniqueConstraint('account_id', 'request_key', name='uq_family_receipts_account_request'),)
    receipt_id = mapped_column(Integer, primary_key=True)
    request_key = mapped_column(String(100), nullable=False)
    request_hash = mapped_column(String(64), nullable=False)
    binding_id = mapped_column(Integer, ForeignKey('student_parent_bindings.binding_id'), nullable=False)
