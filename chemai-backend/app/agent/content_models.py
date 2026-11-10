"""Derived tutoring content only; no grades, profiles or published parent reports."""
from sqlalchemy import Integer, String, JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import mapped_column
from ..database import Base, UTCDateTime, utcnow


class TutoringState(Base):
    __tablename__ = 'agent_tutoring_states'
    __table_args__ = (UniqueConstraint('account_id', 'conversation_id', 'material_hash', 'subject', name='uq_agent_tutoring_material'),)
    tutoring_id = mapped_column(String(36), primary_key=True)
    account_id = mapped_column(Integer, ForeignKey('accounts.account_id'), nullable=False, index=True)
    conversation_id = mapped_column(Integer, ForeignKey('student_conversations.conversation_id'), nullable=False)
    material_hash = mapped_column(String(64), nullable=False)
    subject = mapped_column(String(30), nullable=False)
    revision = mapped_column(Integer, nullable=False, default=1)
    step = mapped_column(Integer, nullable=False, default=1)
    last_message_id = mapped_column(Integer, ForeignKey('student_messages.message_id'), nullable=False)
    data = mapped_column(JSON, nullable=False)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class ContentMixin:
    content_id = mapped_column(String(36), primary_key=True)
    account_id = mapped_column(Integer, ForeignKey('accounts.account_id'), nullable=False, index=True)
    student_id = mapped_column(Integer, ForeignKey('students.student_id'))
    kind = mapped_column(String(30), nullable=False)
    basis_hash = mapped_column(String(64), nullable=False)
    source = mapped_column(JSON, nullable=False)
    data = mapped_column(JSON, nullable=False)
    revision = mapped_column(Integer, nullable=False, default=1)
    created_at = mapped_column(UTCDateTime(), nullable=False, default=utcnow)


class SessionSummary(ContentMixin, Base):
    __tablename__ = 'agent_session_summaries'
    __table_args__ = (UniqueConstraint('account_id', 'kind', 'basis_hash', name='uq_agent_summary_basis'),)


class ContentPreview(ContentMixin, Base):
    __tablename__ = 'agent_content_previews'
    __table_args__ = (UniqueConstraint('account_id', 'kind', 'basis_hash', name='uq_agent_content_basis'),)
