"""Teacher-owned durable conversations, independent of short-lived tool runs."""
from sqlalchemy import Integer, String, Text, JSON, ForeignKey, UniqueConstraint, Index, text
from sqlalchemy.orm import mapped_column
from .database import Base, UTCDateTime, utcnow

class Conversation(Base):
    __tablename__='teacher_chat_conversations'
    conversation_id=mapped_column(Integer,primary_key=True)
    account_id=mapped_column(ForeignKey('accounts.account_id'),nullable=False,index=True)
    request_key=mapped_column(String(100),nullable=False)
    title=mapped_column(String(100),nullable=False,default='新对话')
    created_at=mapped_column(UTCDateTime(),nullable=False,default=utcnow)
    __table_args__=(UniqueConstraint('account_id','request_key'),)

class Message(Base):
    __tablename__='teacher_chat_messages'
    message_id=mapped_column(Integer,primary_key=True)
    conversation_id=mapped_column(ForeignKey('teacher_chat_conversations.conversation_id'),nullable=False,index=True)
    role=mapped_column(String(20),nullable=False)
    text=mapped_column(Text,nullable=False)

class Run(Base):
    __tablename__='teacher_chat_runs'
    run_id=mapped_column(Integer,primary_key=True)
    account_id=mapped_column(ForeignKey('accounts.account_id'),nullable=False)
    conversation_id=mapped_column(ForeignKey('teacher_chat_conversations.conversation_id'),nullable=False)
    question_id=mapped_column(ForeignKey('teacher_chat_messages.message_id'),nullable=False)
    answer_id=mapped_column(ForeignKey('teacher_chat_messages.message_id'),nullable=False,unique=True)
    request_key=mapped_column(String(100),nullable=False)
    fingerprint=mapped_column(String(64),nullable=False)
    state=mapped_column(String(20),nullable=False,default='queued')
    auth_version=mapped_column(Integer,nullable=False)
    token=mapped_column(String(64))
    lease_until=mapped_column(UTCDateTime())
    error=mapped_column(String(200))
    created_at=mapped_column(UTCDateTime(),nullable=False,default=utcnow)
    __table_args__=(UniqueConstraint('account_id','request_key'),Index('uq_teacher_chat_active','conversation_id',unique=True,sqlite_where=text("state IN ('queued','running')")))

class Event(Base):
    __tablename__='teacher_chat_events'
    event_id=mapped_column(Integer,primary_key=True)
    run_id=mapped_column(ForeignKey('teacher_chat_runs.run_id'),nullable=False,index=True)
    sequence=mapped_column(Integer,nullable=False)
    kind=mapped_column(String(30),nullable=False)
    data=mapped_column(JSON,nullable=False)
    __table_args__=(UniqueConstraint('run_id','sequence'),)
