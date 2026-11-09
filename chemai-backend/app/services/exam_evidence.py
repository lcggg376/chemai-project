"""OCR import time is distinct from student answer time; legacy semantics stay intact."""
from sqlalchemy import select, case
from ..models import ExamRecord
from ..ocr_models import OCRPublication


def time_expression():
    is_ocr = select(OCRPublication.publication_id).where(OCRPublication.record_id == ExamRecord.record_id).exists()
    return case((is_ocr, ExamRecord.taken_at), else_=ExamRecord.completed_at)


def times(db, records):
    rows = {record.record_id: record for record in records}
    if not rows:
        return {}
    ocr = set(db.scalars(select(OCRPublication.record_id).where(OCRPublication.record_id.in_(rows))))
    return {identity: record.taken_at if identity in ocr else record.completed_at for identity, record in rows.items()}


def is_ocr(db, record):
    return bool(db.scalar(select(OCRPublication.publication_id).where(OCRPublication.record_id == record.record_id).limit(1)))
