"""Immutable cropped question illustrations, independent of OCR page access."""
from sqlalchemy import ForeignKey, String, event, JSON
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


class QuestionAsset(Base):
    __tablename__ = 'question_assets'
    asset_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.teacher_id'), index=True)
    page_id: Mapped[int] = mapped_column(ForeignKey('ocr_pages.page_id'))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    digest: Mapped[str] = mapped_column(String(64))
    evidence_id: Mapped[int | None] = mapped_column(ForeignKey('ocr_evidence.evidence_id'))
    source_geometry: Mapped[dict] = mapped_column(JSON)


@event.listens_for(QuestionAsset, 'before_update')
def immutable(*_):
    raise ValueError('正式插图不可原地修改')
