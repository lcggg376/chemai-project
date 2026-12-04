"""Authorized projections rebuilt from saved evidence, never provider calls."""
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from ..ocr_models import OCRBatch, OCRFile, OCRPage, OCREvidence, OCRJob, OCRQuestionDraft, OCRImportReceipt, OCRAudit
from ..ocr_document import ContentDocument, VisualContent
from ..ocr_schemas import PageEdit
from .ocr_common import batch_guard, version, transaction, audit
from .ocr_providers import BaiduOCR, ProviderError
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
    doc['regions'] = (page.content_document or {}).get('regions', [])
    if page.preview_key:
        from .ocr_fidelity import apply_pdf_text
        from .ocr_layout import suggest
        from .ocr_media import native_pdf_text, private_path
        native = result.get('native_pdf_lines')
        if native is None and db.get(OCRBatch, page.batch_id).purpose == 'question_paper':
            source = db.get(OCRFile, page.file_id)
            if source.media_type == 'application/pdf':
                native = native_pdf_text(private_path(source.storage_key), page.number, result['size'])
        if native:
            doc = apply_pdf_text(doc, native)
        doc = suggest(private_path(page.preview_key), doc)
    doc['evidence_id'] = evidence.evidence_id
    return {'revision': page.revision, 'document': ContentDocument.model_validate(doc).model_dump(mode='json'),
            'text': '\n'.join(b['text'] for b in doc['blocks'])}


def adopt(db, user, page_id, expected):
    page_guard(db, user, page_id, expected)
    candidate = rebuild(db, user, page_id)
    return ocr_pipeline.edit_page(db, user, page_id, PageEdit(revision=expected, text=candidate['text']),
                                  document=candidate['document'], extract=False)


def refresh_draft_content(db, user, page_id, expected):
    """Refresh derived visuals from saved evidence, preserving teacher work."""
    from copy import deepcopy
    from .ocr_layout import strip_visual_source_text
    candidate = rebuild(db, user, page_id)
    with transaction(db):
        page = page_guard(db, user, page_id, expected)
        batch = batch_guard(db, user, page.batch_id, True)
        if candidate['revision'] != expected:
            raise HTTPException(409, '原页已变化，请刷新后重新检查')
        if batch.purpose != 'question_paper':
            raise HTTPException(409, '图文草稿修复仅用于试卷导入，不更改学生作答')
        if db.scalar(select(OCRJob.job_id).where(OCRJob.batch_id == batch.batch_id,
                OCRJob.state.in_(['pending', 'running'])).limit(1)):
            raise HTTPException(409, '当前批次仍在处理，请完成后再修复草稿')
        previous_document = deepcopy(page.content_document or {})
        legacy_edit = None if previous_document else db.scalar(select(OCRAudit).where(
            OCRAudit.batch_id == batch.batch_id, OCRAudit.target_id == page_id,
            OCRAudit.kind == 'page_edit').order_by(OCRAudit.audit_id.desc()).limit(1))
        legacy_changed = legacy_edit and legacy_edit.detail.get('after') == page.text and (
            legacy_edit.detail.get('before') != page.text)
        if previous_document.get('text_override') is not None or legacy_changed:
            raise HTTPException(409, '本页有人工文字修正，请先在原页修正工具中比较版本，避免覆盖')
        previous_text = page.text
        page.content_document, page.text = candidate['document'], candidate['text']
        page.revision += 1
        page.needs_review = True
        before = []
        for draft in db.scalars(select(OCRQuestionDraft).where(OCRQuestionDraft.batch_id == batch.batch_id)):
            if not any(s['page_id'] == page_id for s in draft.sources):
                continue
            if db.scalar(select(OCRImportReceipt.draft_id).where(OCRImportReceipt.draft_id == draft.draft_id).limit(1)):
                continue
            data = deepcopy(draft.data)
            refreshed_sources = {}
            if draft.field_origins.get('visual_content') != 'teacher':
                visuals = []
                for source in draft.sources:
                    original = page_guard(db, user, source['page_id'])
                    if original.batch_id != batch.batch_id:
                        raise HTTPException(409, '草稿来源不属于当前批次')
                    try:
                        visuals.extend(ocr_pipeline.materialize_page_visuals(db, user, original, draft.label))
                    except ProviderError as error:
                        raise HTTPException(422, '本题图表数量超限，请先调整原页区域') from error
                    refreshed_sources[original.page_id] = original
                    if len(visuals) > 20:
                        raise HTTPException(422, '每题最多保留20个图表，请先调整原页区域')
                if visuals:
                    try:
                        VisualContent.model_validate({'blocks': visuals})
                    except ValidationError as error:
                        raise HTTPException(422, '本题图表内容超限，请先调整原页区域') from error
                    data['visual_content'] = {'blocks': visuals}
                    if draft.field_origins.get('content') != 'teacher':
                        data = strip_visual_source_text(data, page.content_document, previous_document)
            before.append({'draft_id': draft.draft_id, 'revision': draft.revision,
                           'content': draft.data.get('content'), 'visual_content': draft.data.get('visual_content'),
                           'sources': deepcopy(draft.sources)})
            draft.data = data
            refreshed_sources[page_id] = page
            draft.sources = [{**s, 'revision': refreshed_sources[s['page_id']].revision,
                              'snippet': refreshed_sources[s['page_id']].text[:2000]}
                             if s['page_id'] in refreshed_sources else s for s in draft.sources]
            draft.audit, draft.audit_hash = None, None
            draft.revision += 1
        batch.revision += 1
        audit(db, user, batch.batch_id, 'content_refresh', page_id,
              {'before_text': previous_text, 'before_document': previous_document,
               'drafts': before, 'after_page_revision': page.revision})
    return batch.batch_id
