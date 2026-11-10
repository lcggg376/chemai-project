"""Small authorized progress projection shared by Agent adapters and OCR assistant."""
from collections import Counter
from sqlalchemy import select
from ..ocr_models import OCRJob, OCRPage, OCRSheet
from .ocr_common import batch_guard


def progress(db, user, batch_id):
    batch = batch_guard(db, user, batch_id)
    jobs = list(db.scalars(select(OCRJob).where(OCRJob.batch_id == batch_id).order_by(OCRJob.job_id)))
    sheets = list(db.scalars(select(OCRSheet).where(OCRSheet.batch_id == batch_id)))
    pages = list(db.scalars(select(OCRPage).where(OCRPage.batch_id == batch_id)))
    counts = dict(Counter(j.state for j in jobs))
    saved = sum(s.state == 'published' for s in sheets)
    active = any(j.state in ('pending', 'running') for j in jobs)
    status = 'cancelled' if batch.cancelled else 'processing' if active else 'complete' if sheets and saved == len(sheets) else 'partial' if saved else 'failed' if counts.get('failed') else 'needs_review'
    return {'batch_id': batch_id, 'revision': batch.revision, 'batch_state': batch.session_state, 'status': status,
        'saved': saved, 'total': len(sheets), 'counts': {**counts, 'saved': saved, 'total_sheets': len(sheets), 'total_jobs': len(jobs)},
        'jobs': [{'job_id': j.job_id, 'kind': j.kind, 'state': j.state, 'sheet_id': j.sheet_id, 'page_id': j.page_id, 'error': j.error_code} for j in jobs[:100]],
        'pages_ready': sum(bool(p.preview_key) for p in pages), 'detail_path': '/ocr-grading?batch='+str(batch_id)}
