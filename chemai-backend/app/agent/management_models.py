"""Teacher-origin plans and restartable, model-free practice previews."""
from sqlalchemy import Integer, String, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import mapped_column
from ..database import Base, UTCDateTime, utcnow


class PlanDraft(Base):
    __tablename__ = 'agent_plan_drafts'
    draft_id = mapped_column(String(36), primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    run_id = mapped_column(ForeignKey('agent_tool_runs.run_id'), nullable=False)
    teacher_id = mapped_column(ForeignKey('teachers.teacher_id'), nullable=False)
    student_id = mapped_column(ForeignKey('students.student_id'), nullable=False)
    revision = mapped_column(Integer, default=1, nullable=False)
    data = mapped_column(JSON, nullable=False)
    basis = mapped_column(JSON, nullable=False)
    basis_hash = mapped_column(String(64), nullable=False)
    content_hash = mapped_column(String(64), nullable=False)
    created_at = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class PlanDelivery(Base):
    __tablename__ = 'agent_plan_deliveries'
    __table_args__ = (UniqueConstraint('draft_id', 'source_revision', 'student_account_id', name='uq_agent_plan_delivery_version'),)
    delivery_id = mapped_column(String(36), primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    draft_id = mapped_column(ForeignKey('agent_plan_drafts.draft_id'), nullable=False)
    source_revision = mapped_column(Integer, nullable=False)
    student_account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False)
    plan_id = mapped_column(ForeignKey('student_plans.plan_id'), nullable=False)
    event_id = mapped_column(ForeignKey('learning_notification_events.event_id'), nullable=False)
    receipt = mapped_column(JSON, nullable=False)


class PracticePreview(Base):
    __tablename__ = 'agent_practice_previews'
    preview_id = mapped_column(String(36), primary_key=True)
    account_id = mapped_column(ForeignKey('accounts.account_id'), nullable=False, index=True)
    run_id = mapped_column(ForeignKey('agent_tool_runs.run_id'), nullable=False)
    config = mapped_column(JSON, nullable=False)
    class_id = mapped_column(ForeignKey('classes.class_id'))
    whole_class = mapped_column(Integer, nullable=False, default=0)
    state = mapped_column(String(20), nullable=False, default='preparing', index=True)
    recipient_count = mapped_column(Integer, nullable=False)
    action_id = mapped_column(ForeignKey('agent_tool_actions.action_id'))
    token = mapped_column(String(36))
    lease_until = mapped_column(UTCDateTime())
    error = mapped_column(String(200))
    created_at = mapped_column(UTCDateTime(), default=utcnow, nullable=False)


class PreviewStudent(Base):
    __tablename__ = 'agent_preview_students'
    preview_id = mapped_column(ForeignKey('agent_practice_previews.preview_id'), primary_key=True)
    student_id = mapped_column(ForeignKey('students.student_id'), primary_key=True)
    parameters = mapped_column(JSON)
    basis_hash = mapped_column(String(64))
