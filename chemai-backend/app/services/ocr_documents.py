"""Authorized projections rebuilt from saved evidence, never provider calls."""
from fastapi import HTTPException
from sqlalchemy import select

from ..ocr_models import OCRPage, OCREvidence
from ..ocr_document import ContentDocument
from ..ocr_schemas import PageEdit
from .ocr_common import batch_guard, version
from .ocr_providers import BaiduOCR
from . import ocr_pipeline


def page_guard(db, user, page_id, expected=None):
    page = db.get(OCRPage, page_id)
    if not page:
        raise HTTPException(404, '页面不存在')
    batch_guard(db, user, page.batch_id, expected is not None)
    if expected is not None:
        version(page, expected)
    return page


def rebuild(db, user, page_id):
    page = page_guard(db, user, page_id)
    evidence = db.scalar(select(OCREvidence).where(OCREvidence.page_id == page_id)
                         .order_by(OCREvidence.evidence_id.desc()).limit(1))
    if not evidence or evidence.provider != 'baidu:doc_analysis':
        raise HTTPException(409, '此页没有可重建的百度识别证据，原材料仍可人工核对')
    result = evidence.result
    doc = BaiduOCR.normalize(result['raw'], result['size'])['content_document']
    if page.preview_key:
        from .ocr_layout import suggest
        from .ocr_media import private_path
        doc = suggest(private_path(page.preview_key), doc)
    doc['evidence_id'] = evidence.evidence_id
    doc['regions'] = (page.content_document or {}).get('regions', [])
    return {'revision': page.revision, 'document': ContentDocument.model_validate(doc).model_dump(mode='json'),
            'text': '\n'.join(b['text'] for b in doc['blocks'])}


def adopt(db, user, page_id, expected):
    page_guard(db, user, page_id, expected)
    candidate = rebuild(db, user, page_id)
    return ocr_pipeline.edit_page(db, user, page_id, PageEdit(revision=expected, text=candidate['text']),
                                  document=candidate['document'], extract=False)
