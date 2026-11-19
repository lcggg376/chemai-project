"""Authenticated teacher OCR API. File paths and credentials never leave the server."""
from typing import Annotated, Literal
from fastapi import APIRouter, Form, File, UploadFile, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select, func

from .api import DB, BankUser, PositiveID, Offset, Limit
from .auth import managed_exams
from .models import ExamPaper, ExamRecord, Student, DiagnosisJob
from .ocr_models import (OCRBatch, OCRFile, OCRPage, OCRSheet, OCRSheetPage, OCRJob,
    OCRPaperConfiguration, OCRQuestionDraft, OCRImportReceipt, OCREvidence)
from .ocr_schemas import (Command, Version, PageEdit, PaperBody, GroupBody, AnswerEdit,
                          GradeBody, PublishBody, DraftEdit, ImportBody, SheetEdit, ChatBody)
from .services import ocr_pipeline as pipeline, ocr_grading as grading, ocr_import as importing
from .services.ocr_common import batch_guard, sheet_guard, answers, version, transaction, audit
from .services import ocr_media as media, ocr_providers as providers, diagnosis
from pydantic import Field
from fastapi.responses import Response
from .ocr_document import Region


class RegionEdit(Version):
    regions: list[Region] = Field(max_length=100)

router = APIRouter(prefix='/api/ocr', tags=['答题卡OCR批改'])


@router.get('/questions/{question_id}/source')
def question_source(question_id: PositiveID, db: DB, user: BankUser):
    from .banks import owned_questions
    from .models import Question
    if db.scalar(owned_questions(user).where(Question.question_id == question_id)) is None:
        raise HTTPException(404, '题目来源不存在')
    row = db.scalar(select(OCRImportReceipt).where(OCRImportReceipt.question_id == question_id))
    if not row:
        raise HTTPException(404, '题目没有OCR导入来源')
    draft = db.get(OCRQuestionDraft, row.draft_id)
    batch_guard(db, user, draft.batch_id)
    return {'batch_id': draft.batch_id, 'draft_id': draft.draft_id, 'revision': row.revision,
            'sources': row.source_snapshot.get('sources', draft.sources),
            'field_origins': row.source_snapshot.get('field_origins', {})}


def sheet_info(db, sheet):
    student = db.get(Student, sheet.student_id)
    paper = db.get(ExamPaper, sheet.paper_id)
    items = {item.item_id: item for item in paper.items}
    records = list(db.scalars(select(ExamRecord).where(ExamRecord.paper_id == sheet.paper_id,
        ExamRecord.student_id == sheet.student_id).order_by(ExamRecord.attempt_number)))
    jobs = list(db.scalars(select(DiagnosisJob).where(DiagnosisJob.record_id == sheet.record_id).order_by(DiagnosisJob.job_id.desc()))) if sheet.record_id else []
    return {'sheet_id': sheet.sheet_id, 'revision': sheet.revision, 'student_id': sheet.student_id,
        'student_name': student.display_name, 'student_number': student.student_number, 'paper_id': sheet.paper_id,
        'paper_name': paper.name, 'taken_at': sheet.taken_at, 'grouping_confirmed': sheet.grouping_confirmed,
        'state': sheet.state, 'issues': sheet.issues, 'record_id': sheet.record_id,
        'diagnosis': {'state': jobs[0].state, 'error': jobs[0].error_code} if jobs else None,
        'page_ids': list(db.scalars(select(OCRSheetPage.page_id).where(OCRSheetPage.sheet_id == sheet.sheet_id))),
        'attempts': [{'record_id': r.record_id, 'attempt_number': r.attempt_number, 'taken_at': r.taken_at,
                      'fingerprint': diagnosis.record_fingerprint(r)} for r in records],
        'answers': [{'draft_id': a.draft_id, 'label': a.label, 'item_id': a.item_id, 'answer': a.answer,
            'observed': a.observed, 'blank_confirmed': a.blank_confirmed, 'revision': a.revision,
            'max_score': str(a.max_score), 'suggestion': a.suggestion, 'final_score': str(a.final_score) if a.final_score is not None else None,
            'reason': a.reason, 'confirmed': a.confirmed, 'source': a.source, 'question': items[a.item_id].snapshot} for a in answers(db, sheet)]}


def draft_info(db, draft):
    receipts = list(db.scalars(select(OCRImportReceipt).where(OCRImportReceipt.draft_id == draft.draft_id)))
    return {'draft_id': draft.draft_id, 'revision': draft.revision, 'label': draft.label, 'data': draft.data,
            'sources': draft.sources, 'field_origins': draft.field_origins, 'audit': draft.audit,
            'imports': [{'revision': r.revision, 'question_id': r.question_id, 'bank_id': r.bank_id} for r in receipts]}


def batch_info(db, batch):
    jobs = list(db.scalars(select(OCRJob).where(OCRJob.batch_id == batch.batch_id).order_by(OCRJob.job_id)))
    active = any(j.state in ('pending', 'running') for j in jobs)
    failed = any(j.state == 'failed' and j.generation == batch.generation for j in jobs)
    sheets = [sheet_info(db, s) for s in db.scalars(select(OCRSheet).where(OCRSheet.batch_id == batch.batch_id).order_by(OCRSheet.sheet_id))]
    drafts = [draft_info(db, d) for d in db.scalars(select(OCRQuestionDraft).where(OCRQuestionDraft.batch_id == batch.batch_id).order_by(OCRQuestionDraft.draft_id))]
    saved = sum(s['state'] == 'published' for s in sheets) if batch.purpose == 'answer_sheet' else sum(any(r['revision'] == d['revision'] for r in d['imports']) for d in drafts)
    total = len(sheets) if batch.purpose == 'answer_sheet' else len(drafts)
    status = ('cancelled' if batch.cancelled else 'processing' if active else 'complete' if total and saved == total
              else 'partial' if saved else 'failed' if failed else 'needs_review')
    return {'batch_id': batch.batch_id, 'revision': batch.revision, 'class_id': batch.class_id,
        'purpose': batch.purpose, 'session_state': batch.session_state, 'status': status, 'created_at': batch.created_at,
        'active': active, 'cancelled': batch.cancelled, 'saved': saved, 'total': total,
        'graded_at': max(((j.result or {}).get('completed_at', '') for j in jobs if j.kind == 'grade' and j.state == 'succeeded'), default='') or None,
        'files': [{'file_id': f.file_id, 'name': f.name, 'page_count': f.page_count, 'media_type': f.media_type}
                  for f in db.scalars(select(OCRFile).where(OCRFile.batch_id == batch.batch_id).order_by(OCRFile.position))],
        'pages': [{'page_id': p.page_id, 'file_id': p.file_id, 'number': p.number, 'preview_ready': bool(p.preview_key),
            'text': p.text, 'revision': p.revision, 'provider': p.provider, 'needs_review': p.needs_review,
            'fallback_reason': p.fallback_reason, 'geometry': p.geometry, 'extracted': p.extracted,
            'content_document': p.content_document}
            for p in db.scalars(select(OCRPage).where(OCRPage.batch_id == batch.batch_id).order_by(OCRPage.file_id, OCRPage.number))],
        'jobs': [{'job_id': j.job_id, 'kind': j.kind, 'state': j.state, 'page_id': j.page_id, 'file_id': j.file_id,
                  'sheet_id': j.sheet_id, 'error': j.error_code, 'attempts': j.attempts} for j in jobs],
        'sheets': sheets, 'drafts': drafts}


@router.get('/capabilities')
def capabilities(user: BankUser):
    return providers.capabilities()


@router.post('/batches', status_code=201)
async def upload(db: DB, user: BankUser, files: Annotated[list[UploadFile], File()],
                 class_id: Annotated[int, Form(gt=0)], purpose: Annotated[Literal['answer_sheet', 'question_paper'], Form()],
                 request_key: Annotated[str, Form(min_length=1, max_length=100)], reprocess: Annotated[bool, Form()] = False):
    identity = await pipeline.upload(db, user, files, class_id, purpose, request_key, reprocess)
    return batch_info(db, batch_guard(db, user, identity))


@router.get('/batches')
def batches(db: DB, user: BankUser, offset: Offset = 0, limit: Limit = 20,
            purpose: Literal['answer_sheet', 'question_paper'] | None = None):
    from .models import TeacherClassSubject
    classes = select(TeacherClassSubject.class_id).where(TeacherClassSubject.teacher_id == user.profile_id,
        TeacherClassSubject.school_id == user.school_id, TeacherClassSubject.subject == '化学')
    query = select(OCRBatch).where(OCRBatch.account_id == user.account_id, OCRBatch.class_id.in_(classes),
                                   OCRBatch.session_state != 'DELETED')
    if purpose is not None:
        query = query.where(OCRBatch.purpose == purpose)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(OCRBatch.batch_id.desc()).offset(offset).limit(limit))
    return {'items': [{'batch_id': b.batch_id, 'purpose': b.purpose, 'created_at': b.created_at,
                       'session_state': b.session_state, 'class_id': b.class_id} for b in rows], 'total': total}


@router.get('/batches/{batch_id}')
def batch(batch_id: PositiveID, db: DB, user: BankUser):
    return batch_info(db, batch_guard(db, user, batch_id))


@router.delete('/batches/{batch_id}')
def delete_batch(batch_id: PositiveID, data: Version, db: DB, user: BankUser):
    return pipeline.delete_batch(db, user, batch_id, data)


@router.post('/batches/{batch_id}/restore')
def restore_batch(batch_id: PositiveID, data: Version, db: DB, user: BankUser):
    pipeline.restore_batch(db, user, batch_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.get('/files/{file_id}/content')
def content(file_id: PositiveID, db: DB, user: BankUser):
    file = db.get(OCRFile, file_id)
    if not file:
        raise HTTPException(404, '文件不存在')
    batch_guard(db, user, file.batch_id)
    return FileResponse(media.private_path(file.storage_key), filename=file.name, media_type=file.media_type,
                        headers={'Cache-Control': 'no-store'})


@router.get('/pages/{page_id}/preview')
def preview(page_id: PositiveID, db: DB, user: BankUser):
    page = db.get(OCRPage, page_id)
    if not page:
        raise HTTPException(404, '页面不存在')
    batch_guard(db, user, page.batch_id)
    if not page.preview_key:
        raise HTTPException(409, '页面预览尚未就绪')
    return FileResponse(media.private_path(page.preview_key), media_type='image/jpeg', headers={'Cache-Control': 'no-store'})


@router.get('/pages/{page_id}/evidence')
def evidence(page_id: PositiveID, db: DB, user: BankUser, offset: Offset = 0, limit: Limit = 20):
    page = db.get(OCRPage, page_id)
    if not page:
        raise HTTPException(404, '页面不存在')
    batch_guard(db, user, page.batch_id)
    rows = db.scalars(select(OCREvidence).where(OCREvidence.page_id == page_id).order_by(OCREvidence.evidence_id.desc()).offset(offset).limit(limit))
    return {'items': [{'evidence_id': r.evidence_id, 'provider': r.provider, 'result': r.result, 'created_at': r.created_at} for r in rows]}


@router.patch('/pages/{page_id}')
def edit_page(page_id: PositiveID, data: PageEdit, db: DB, user: BankUser):
    batch_id = pipeline.edit_page(db, user, page_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.get('/pages/{page_id}/content-rebuild')
def rebuild_content(page_id: PositiveID, db: DB, user: BankUser):
    from .services.ocr_documents import rebuild
    return rebuild(db, user, page_id)


@router.get('/pages/{page_id}/document')
def page_document(page_id: PositiveID, db: DB, user: BankUser):
    from .services.ocr_documents import page_guard
    page = page_guard(db, user, page_id)
    return {'revision': page.revision, 'text': page.text, 'content_document': page.content_document,
            'geometry': page.geometry}


@router.put('/pages/{page_id}/regions')
def regions(page_id: PositiveID, data: RegionEdit, db: DB, user: BankUser):
    from .services.ocr_regions import save_regions
    batch_id = save_regions(db, user, page_id, data.revision, data.regions)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.get('/pages/{page_id}/regions/{region_id}/preview')
def region_preview(page_id: PositiveID, region_id: str, db: DB, user: BankUser):
    from .services.ocr_regions import crop
    return Response(crop(db, user, page_id, region_id), media_type='image/png',
                    headers={'Cache-Control': 'no-store'})


@router.post('/pages/{page_id}/regions/{region_id}/asset')
def region_asset(page_id: PositiveID, region_id: str, data: Version, db: DB, user: BankUser):
    from .services.question_visuals import create
    return {'asset_id': create(db, user, page_id, region_id, data.revision)}


@router.post('/pages/{page_id}/content-adopt')
def adopt_content(page_id: PositiveID, data: Version, db: DB, user: BankUser):
    from .services.ocr_documents import adopt
    batch_id = adopt(db, user, page_id, data.revision)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.post('/pages/{page_id}/extract')
def extract_page(page_id: PositiveID, data: Version, db: DB, user: BankUser):
    batch_id = pipeline.reextract_page(db, user, page_id, data.revision)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.post('/pages/{page_id}/refresh-draft-content')
def refresh_draft_content(page_id: PositiveID, data: Version, db: DB, user: BankUser):
    from .services.ocr_documents import refresh_draft_content as refresh
    batch_id = refresh(db, user, page_id, data.revision)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.post('/batches/{batch_id}/recognize')
def recognize(batch_id: PositiveID, data: Command, db: DB, user: BankUser):
    pipeline.recognize(db, user, batch_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.post('/batches/{batch_id}/convert-to-question-paper')
def convert_to_question_paper(batch_id: PositiveID, data: Command, db: DB, user: BankUser):
    pipeline.convert_to_question_paper(db, user, batch_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.post('/batches/{batch_id}/retry')
def retry(batch_id: PositiveID, data: Command, db: DB, user: BankUser):
    pipeline.retry(db, user, batch_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.post('/batches/{batch_id}/cancel')
def cancel(batch_id: PositiveID, data: Command, db: DB, user: BankUser):
    pipeline.cancel(db, user, batch_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.get('/papers/{paper_id}')
def paper(paper_id: PositiveID, db: DB, user: BankUser):
    row = db.scalar(managed_exams(user).where(ExamPaper.paper_id == paper_id))
    if not row:
        raise HTTPException(404, '考试不存在')
    pipeline.check_class(db, user, row.class_id)
    config = db.get(OCRPaperConfiguration, paper_id)
    return {'paper_id': row.paper_id, 'name': row.name, 'class_id': row.class_id, 'type': row.type,
            'configured': bool(config), 'frozen': bool(config and config.frozen_hash),
            'items': [{'item_id': i.item_id, 'question_id': i.question_id, 'max_score': str(i.max_score),
                       'label': next((m['label'] for m in config.items if m['item_id'] == i.item_id), str(n + 1)) if config else str(n + 1),
                       'snapshot': i.snapshot} for n, i in enumerate(row.items)]}


@router.post('/papers')
def create_paper(data: PaperBody, db: DB, user: BankUser):
    identity = grading.configure_paper(db, user, data)
    return paper(identity, db, user)


@router.put('/papers/{paper_id}/configuration')
def configure_paper(paper_id: PositiveID, data: PaperBody, db: DB, user: BankUser):
    grading.configure_paper(db, user, data, paper_id)
    return paper(paper_id, db, user)


@router.post('/batches/{batch_id}/grouping')
def grouping(batch_id: PositiveID, data: GroupBody, db: DB, user: BankUser):
    grading.group_sheet(db, user, batch_id, data)
    return batch_info(db, batch_guard(db, user, batch_id))


@router.patch('/sheets/{sheet_id}/answers/{draft_id}')
def edit_answer(sheet_id: PositiveID, draft_id: PositiveID, data: AnswerEdit, db: DB, user: BankUser):
    from .ocr_models import OCRAnswerDraft
    draft = db.get(OCRAnswerDraft, draft_id)
    sheet_guard(db, user, sheet_id, True)
    if not draft or draft.sheet_id != sheet_id:
        raise HTTPException(404, '答案不存在')
    grading.edit_answer(db, user, draft_id, data)
    return sheet_info(db, db.get(OCRSheet, sheet_id))


@router.patch('/sheets/{sheet_id}')
def edit_sheet(sheet_id: PositiveID, data: SheetEdit, db: DB, user: BankUser):
    with transaction(db):
        sheet, batch = sheet_guard(db, user, sheet_id, True)
        version(sheet, data.revision)
        if data.issues_resolved:
            audit(db, user, batch.batch_id, 'issues_resolved', sheet_id, {'issues': sheet.issues})
            sheet.issues = []
        sheet.revision += 1
        batch.revision += 1
    return sheet_info(db, sheet)


@router.post('/batches/{batch_id}/grade')
def grade(batch_id: PositiveID, data: GradeBody, db: DB, user: BankUser):
    return {'job_ids': pipeline.start_grading(db, user, batch_id, data)}


@router.post('/batches/{batch_id}/publish')
def publish(batch_id: PositiveID, data: PublishBody, db: DB, user: BankUser):
    return grading.publish_batch(db, user, batch_id, data)


@router.post('/batches/{batch_id}/drafts')
def create_draft(batch_id: PositiveID, data: DraftEdit, db: DB, user: BankUser):
    identity = importing.edit(db, user, batch_id, data)
    return draft_info(db, db.get(OCRQuestionDraft, identity))


@router.patch('/drafts/{draft_id}')
def edit_draft(draft_id: PositiveID, data: DraftEdit, db: DB, user: BankUser):
    draft, own = importing.guard(db, user, draft_id)
    importing.edit(db, user, own.batch_id, data, draft_id)
    return draft_info(db, db.get(OCRQuestionDraft, draft_id))


@router.post('/drafts/{draft_id}/audit')
def audit_draft(draft_id: PositiveID, data: Version, db: DB, user: BankUser):
    try:
        return importing.audit_draft(db, user, draft_id, data)
    except ValueError:
        raise HTTPException(422, '请补全题干、答案、题型、选项及知识点') from None


@router.post('/batches/{batch_id}/import')
def import_drafts(batch_id: PositiveID, data: ImportBody, db: DB, user: BankUser):
    return importing.import_batch(db, user, batch_id, data)


@router.post('/batches/{batch_id}/agent/conversations')
def create_conversation(batch_id: PositiveID, db: DB, user: BankUser):
    from .services import ocr_agent
    identity = ocr_agent.create_conversation(db, user, batch_id)
    return ocr_agent.conversation_info(db, user, identity)


@router.get('/batches/{batch_id}/agent/conversations')
def conversations(batch_id: PositiveID, db: DB, user: BankUser):
    from .ocr_models import OCRConversation
    batch_guard(db, user, batch_id)
    return {'items': [{'conversation_id': c.conversation_id} for c in db.scalars(select(OCRConversation).where(
        OCRConversation.batch_id == batch_id, OCRConversation.account_id == user.account_id).order_by(OCRConversation.conversation_id.desc()).limit(20))]}


@router.get('/agent/conversations/{conversation_id}')
def conversation(conversation_id: PositiveID, db: DB, user: BankUser):
    from .services import ocr_agent
    return ocr_agent.conversation_info(db, user, conversation_id)


@router.post('/agent/conversations/{conversation_id}/messages')
def message(conversation_id: PositiveID, data: ChatBody, db: DB, user: BankUser):
    from .services import ocr_agent
    return ocr_agent.message(db, user, conversation_id, data)


@router.post('/agent/actions/{action_id}/confirm')
def confirm_action(action_id: str, db: DB, user: BankUser):
    from .services import ocr_agent
    return ocr_agent.confirm(db, user, action_id)


@router.post('/agent/actions/{action_id}/cancel')
def cancel_action(action_id: str, db: DB, user: BankUser):
    from .services import ocr_agent
    return ocr_agent.confirm(db, user, action_id, cancel=True)
