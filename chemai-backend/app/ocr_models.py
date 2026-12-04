"""Private OCR evidence, revisioned drafts and durable processing receipts."""
from sqlalchemy import (Boolean, CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, Integer,
                        JSON, Numeric, String, Text, UniqueConstraint, event)
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base, UTCDateTime, utcnow


class OCRBatch(Base):
    __tablename__ = 'ocr_batches'
    __table_args__ = (UniqueConstraint('account_id', 'request_key'),
                     CheckConstraint("purpose IN ('answer_sheet','question_paper')", name='ocr_purpose'))
    batch_id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.account_id'))
    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.teacher_id'), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey('schools.school_id'))
    class_id: Mapped[int] = mapped_column(ForeignKey('classes.class_id'))
    purpose: Mapped[str] = mapped_column(String(20))
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(default=0)
    generation: Mapped[int] = mapped_column(default=0)
    paper_groups: Mapped[list[list[int]] | None] = mapped_column(JSON(none_as_null=True))
    session_state: Mapped[str] = mapped_column(String(20), default='UPLOADED')
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRFile(Base):
    __tablename__ = 'ocr_files'
    __table_args__ = (UniqueConstraint('batch_id', 'position'), UniqueConstraint('file_id', 'batch_id'))
    file_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(40))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int] = mapped_column(Integer)


class OCRPage(Base):
    __tablename__ = 'ocr_pages'
    __table_args__ = (ForeignKeyConstraint(['file_id', 'batch_id'], ['ocr_files.file_id', 'ocr_files.batch_id']),
                     UniqueConstraint('file_id', 'number'), UniqueConstraint('page_id', 'batch_id'))
    page_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'), index=True)
    file_id: Mapped[int] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    preview_key: Mapped[str | None] = mapped_column(String(100))
    geometry: Mapped[dict] = mapped_column(JSON, default=dict)
    text: Mapped[str] = mapped_column(Text, default='')
    revision: Mapped[int] = mapped_column(default=0)
    provider: Mapped[str | None] = mapped_column(String(50))
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    fallback_reason: Mapped[str | None] = mapped_column(String(200))
    extracted: Mapped[dict | None] = mapped_column(JSON)
    content_document: Mapped[dict | None] = mapped_column(JSON)


class OCREvidence(Base):
    __tablename__ = 'ocr_evidence'
    evidence_id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey('ocr_pages.page_id'), index=True)
    provider: Mapped[str] = mapped_column(String(50))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


@event.listens_for(OCREvidence, 'before_update')
def immutable_evidence(*_):
    raise ValueError('原始OCR证据不能覆盖，请追加新结果')


class OCRPaperConfiguration(Base):
    __tablename__ = 'ocr_paper_configurations'
    paper_id: Mapped[int] = mapped_column(ForeignKey('exam_papers.paper_id'), primary_key=True)
    revision: Mapped[int] = mapped_column(default=0)
    frozen_hash: Mapped[str | None] = mapped_column(String(64))
    items: Mapped[list] = mapped_column(JSON)


class OCRSheet(Base):
    __tablename__ = 'ocr_sheets'
    __table_args__ = (UniqueConstraint('sheet_id', 'batch_id'),)
    sheet_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.student_id'))
    paper_id: Mapped[int] = mapped_column(ForeignKey('exam_papers.paper_id'))
    taken_at: Mapped[object] = mapped_column(UTCDateTime())
    revision: Mapped[int] = mapped_column(default=0)
    grouping_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    state: Mapped[str] = mapped_column(String(20), default='review')
    issues: Mapped[list] = mapped_column(JSON, default=list)
    record_id: Mapped[int | None] = mapped_column(ForeignKey('exam_records.record_id'))


class OCRSheetPage(Base):
    __tablename__ = 'ocr_sheet_pages'
    __table_args__ = (
        ForeignKeyConstraint(['sheet_id', 'batch_id'], ['ocr_sheets.sheet_id', 'ocr_sheets.batch_id']),
        ForeignKeyConstraint(['page_id', 'batch_id'], ['ocr_pages.page_id', 'ocr_pages.batch_id']))
    page_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(Integer)
    sheet_id: Mapped[int] = mapped_column(Integer, index=True)


class OCRAnswerDraft(Base):
    __tablename__ = 'ocr_answer_drafts'
    __table_args__ = (UniqueConstraint('sheet_id', 'item_id'),
                     CheckConstraint('max_score > 0', name='ocr_max_score'),
                     CheckConstraint('final_score IS NULL OR (final_score >= 0 AND final_score <= max_score)', name='ocr_final_score'))
    draft_id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey('ocr_sheets.sheet_id'), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey('exam_paper_questions.item_id'))
    label: Mapped[str] = mapped_column(String(50))
    max_score: Mapped[object] = mapped_column(Numeric(8, 2))
    source: Mapped[list] = mapped_column(JSON, default=list)
    answer: Mapped[str] = mapped_column(Text, default='')
    observed: Mapped[bool] = mapped_column(Boolean, default=False)
    blank_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(default=0)
    suggestion: Mapped[dict | None] = mapped_column(JSON)
    final_score: Mapped[object | None] = mapped_column(Numeric(8, 2))
    reason: Mapped[str] = mapped_column(Text, default='')
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)


class OCRJob(Base):
    __tablename__ = 'ocr_jobs'
    __table_args__ = (UniqueConstraint('batch_id', 'kind', 'target_key', 'input_key'),
                     ForeignKeyConstraint(['page_id', 'batch_id'], ['ocr_pages.page_id', 'ocr_pages.batch_id']),
                     ForeignKeyConstraint(['file_id', 'batch_id'], ['ocr_files.file_id', 'ocr_files.batch_id']),
                     ForeignKeyConstraint(['sheet_id', 'batch_id'], ['ocr_sheets.sheet_id', 'ocr_sheets.batch_id']),
                     Index('ix_ocr_jobs_state_retry_at', 'state', 'retry_at'))
    job_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    target_key: Mapped[str] = mapped_column(String(60))
    input_key: Mapped[str] = mapped_column(String(64))
    page_id: Mapped[int | None] = mapped_column(Integer)
    file_id: Mapped[int | None] = mapped_column(Integer)
    sheet_id: Mapped[int | None] = mapped_column(Integer)
    generation: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20), default='pending', index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON)
    token: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[object | None] = mapped_column(UTCDateTime())
    attempts: Mapped[int] = mapped_column(default=0)
    retry_at: Mapped[object | None] = mapped_column(UTCDateTime())
    rate_retries: Mapped[int] = mapped_column(default=0, server_default='0')
    error_code: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRPublication(Base):
    __tablename__ = 'ocr_publications'
    __table_args__ = (UniqueConstraint('sheet_id', 'revision', name='uq_ocr_publication_sheet_revision'),
                     UniqueConstraint('sheet_id', 'request_key', name='uq_ocr_publication_sheet_request'))
    publication_id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey('ocr_sheets.sheet_id'))
    record_id: Mapped[int] = mapped_column(ForeignKey('exam_records.record_id'), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRAudit(Base):
    __tablename__ = 'ocr_audits'
    audit_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.account_id'))
    kind: Mapped[str] = mapped_column(String(30))
    target_id: Mapped[int] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRQuestionDraft(Base):
    __tablename__ = 'ocr_question_drafts'
    draft_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'), index=True)
    label: Mapped[str] = mapped_column(String(50), default='')
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    field_origins: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    source_fingerprint: Mapped[str | None] = mapped_column(String(64))
    paper_scope: Mapped[str | None] = mapped_column(String(120))
    revision: Mapped[int] = mapped_column(default=0)
    audit: Mapped[dict | None] = mapped_column(JSON)
    audit_hash: Mapped[str | None] = mapped_column(String(64))


class OCRImportReceipt(Base):
    __tablename__ = 'ocr_import_receipts'
    __table_args__ = (UniqueConstraint('draft_id', 'revision'),)
    receipt_id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey('ocr_question_drafts.draft_id'))
    revision: Mapped[int] = mapped_column(Integer)
    bank_id: Mapped[int] = mapped_column(ForeignKey('exam_banks.bank_id'))
    question_id: Mapped[int] = mapped_column(ForeignKey('questions.question_id'))
    source_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRConversation(Base):
    __tablename__ = 'ocr_conversations'
    conversation_id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('ocr_batches.batch_id'))
    account_id: Mapped[int] = mapped_column(ForeignKey('accounts.account_id'))
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRMessage(Base):
    __tablename__ = 'ocr_messages'
    __table_args__ = (UniqueConstraint('conversation_id', 'request_key'),)
    message_id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey('ocr_conversations.conversation_id'))
    request_key: Mapped[str] = mapped_column(String(100))
    content: Mapped[str] = mapped_column(Text)
    response: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class OCRAction(Base):
    __tablename__ = 'ocr_actions'
    action_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey('ocr_conversations.conversation_id'))
    kind: Mapped[str] = mapped_column(String(20))
    scope: Mapped[dict] = mapped_column(JSON)
    fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20), default='pending')
    result: Mapped[dict | None] = mapped_column(JSON)
    expires_at: Mapped[object] = mapped_column(UTCDateTime())
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)
    lease_until: Mapped[object | None] = mapped_column(UTCDateTime())
    lease_token: Mapped[str | None] = mapped_column(String(64))
