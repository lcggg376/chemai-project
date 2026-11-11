"""Revision-bound question import using the existing chemistry audit and ownership."""
import json
from fastapi import HTTPException
from sqlalchemy import select
from ..auth import owned_banks
from ..models import ExamBank
from ..ocr_models import OCRQuestionDraft, OCRImportReceipt, OCRPage
from ..question_contracts import QuestionData
from .question_authoring import run_audit
from .ocr_common import transaction, digest, batch_guard, version, audit
from .ocr_grading import checked_question


def guard(db, user, draft_id):
    draft = db.get(OCRQuestionDraft, draft_id)
    if not draft:
        raise HTTPException(404, '题目草稿不存在')
    return draft, batch_guard(db, user, draft.batch_id, True)


def edit(db, user, batch_id, data, draft_id=None):
    if len(json.dumps(data.data, ensure_ascii=False)) > 80000 or set(data.data) - set(QuestionData.model_fields):
        raise HTTPException(422, '题目字段超限或不受支持')
    with transaction(db):
        batch = batch_guard(db, user, batch_id, True)
        if batch.purpose != 'question_paper':
            raise HTTPException(409, '请选择试卷导入用途')
        draft = db.get(OCRQuestionDraft, draft_id) if draft_id else None
        if draft_id:
            if not draft or draft.batch_id != batch_id:
                raise HTTPException(404, '题目草稿不存在')
            version(draft, data.revision)
        else:
            if data.revision != 0:
                raise HTTPException(409, '新草稿版本必须为0')
            draft = OCRQuestionDraft(batch_id=batch_id, data={})
            db.add(draft)
            db.flush()
        source_ids = list(dict.fromkeys(data.source_page_ids))
        pages = list(db.scalars(select(OCRPage).where(OCRPage.batch_id == batch_id, OCRPage.page_id.in_(source_ids))))
        if len(pages) != len(source_ids):
            raise HTTPException(404, '来源页面不存在')
        previous_sources = {source['page_id']: source for source in draft.sources}
        origins = dict(draft.field_origins)
        for name, value in data.data.items():
            if name not in draft.data or value != draft.data[name]:
                origins[name] = 'teacher'
        draft.field_origins = {name: origins.get(name, 'teacher') for name in data.data}
        draft.data, draft.label = data.data, data.label
        draft.sources = [previous_sources.get(page.page_id) or {'page_id': page.page_id, 'origin': 'teacher', 'snippet': page.text[:2000]} for page in pages]
        draft.audit, draft.audit_hash = None, None
        draft.revision += 1
        batch.revision += 1
        audit(db, user, batch_id, 'question_edit', draft.draft_id, {'revision': draft.revision, 'sources': source_ids})
    return draft.draft_id


def audit_draft(db, user, draft_id, data):
    with transaction(db):
        draft, batch = guard(db, user, draft_id)
        version(draft, data.revision)
        normalized = QuestionData.model_validate(draft.data)
        report = run_audit(normalized.content, normalized.analysis)
        draft.audit, draft.audit_hash = report, digest(draft.data)
    return report


def import_one(db, user, batch_id, selected):
    with transaction(db):
        draft, batch = guard(db, user, selected.draft_id)
        if batch.batch_id != batch_id:
            raise HTTPException(404, '草稿不属于所选批次')
        previous = db.scalar(select(OCRImportReceipt).where(OCRImportReceipt.draft_id == draft.draft_id,
                                                           OCRImportReceipt.revision == selected.revision))
        if previous:
            if previous.bank_id != selected.bank_id:
                raise HTTPException(409, '该版本已入其他题库，请通过题库管理加入')
            return {'draft_id': draft.draft_id, 'status': 'saved', 'question_id': previous.question_id}
        version(draft, selected.revision)
        if not draft.label.strip() or db.scalar(select(OCRQuestionDraft.draft_id).where(
            OCRQuestionDraft.batch_id == batch_id, OCRQuestionDraft.label == draft.label,
            OCRQuestionDraft.draft_id != draft.draft_id)):
            raise HTTPException(409, '请先明确题号，重复片段须合并或改为不同题号')
        if db.scalar(owned_banks(user).where(ExamBank.bank_id == selected.bank_id)) is None:
            raise HTTPException(404, '本人可写题库不存在')
        earlier = db.scalar(select(OCRImportReceipt).where(OCRImportReceipt.draft_id == draft.draft_id))
        if earlier and not selected.new_version:
            raise HTTPException(409, '该草稿已有正式题目，请明确确认创建新题版本')
        normalized = QuestionData.model_validate(draft.data)
        if draft.audit_hash != digest(draft.data) or not draft.audit:
            raise HTTPException(409, '请先审核当前草稿')
        question = checked_question(db, user, normalized, selected.confirm_review, selected.bank_id, source='ocr')
        db.add(OCRImportReceipt(draft_id=draft.draft_id, revision=draft.revision, bank_id=selected.bank_id, question_id=question.question_id,
            source_snapshot={'sources': draft.sources, 'field_origins': draft.field_origins, 'data': draft.data}))
        batch.revision += 1
        audit(db, user, batch_id, 'question_import', draft.draft_id, {'question_id': question.question_id, 'revision': draft.revision})
        return {'draft_id': draft.draft_id, 'status': 'saved', 'question_id': question.question_id}


def import_batch(db, user, batch_id, data):
    with transaction(db):
        batch = batch_guard(db, user, batch_id, True)
        batch.session_state = 'IMPORTING'
    results = []
    for selected in data.drafts:
        try:
            results.append(import_one(db, user, batch_id, selected))
        except HTTPException as error:
            results.append({'draft_id': selected.draft_id, 'status': 'failed', 'error': error.detail, 'code': error.status_code})
        except ValueError:
            results.append({'draft_id': selected.draft_id, 'status': 'failed', 'error': '题目必填字段不完整或无效', 'code': 422})
    with transaction(db):
        batch = batch_guard(db, user, batch_id)
        if not batch.cancelled:
            drafts = list(db.scalars(select(OCRQuestionDraft).where(OCRQuestionDraft.batch_id == batch_id)))
            all_imported = bool(drafts) and all(db.scalar(select(OCRImportReceipt.receipt_id).where(
                OCRImportReceipt.draft_id == draft.draft_id, OCRImportReceipt.revision == draft.revision)) for draft in drafts)
            batch.session_state = 'IMPORTED' if all_imported else 'READY'
    return {'items': results, 'saved': sum(r['status'] == 'saved' for r in results)}
