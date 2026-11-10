"""Durable teacher tool state, separate from student conversations."""
from datetime import datetime
from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from ..database import Base, UTCDateTime, utcnow


class ToolRun(Base):
    __tablename__ = 'agent_tool_runs'
    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.account_id'), index=True)
    auth_version: Mapped[int] = mapped_column()
    persona: Mapped[str] = mapped_column(String(20))
    calls: Mapped[dict] = mapped_column(JSON, default=dict)
    scope: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())


class ToolDraft(Base):
    __tablename__ = 'agent_tool_drafts'
    draft_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.account_id'), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey('agent_tool_runs.run_id'))
    revision: Mapped[int] = mapped_column(default=1)
    data: Mapped[dict] = mapped_column(JSON)
    audit: Mapped[dict] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    question_id: Mapped[int | None] = mapped_column(ForeignKey('questions.question_id', ondelete='SET NULL'))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ToolAction(Base):
    __tablename__ = 'agent_tool_actions'
    action_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.account_id'), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey('agent_tool_runs.run_id'))
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20), default='pending')
    receipt: Mapped[dict | None] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
