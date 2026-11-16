"""Teacher-controlled exam configuration, review and atomic publication."""
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, func, delete

from ..auth import managed_exams, owned_banks
from ..models import (Question, ExamBank, ExamPaper, ExamPaperQuestion, Student, ExamRecord,
                      StudentAnswer, DiagnosisJob)
from ..ocr_models import (OCRBatch, OCRPage, OCRSheet, OCRSheetPage, OCRAnswerDraft, OCRPaperConfiguration,
                          OCRPublication, OCRJob)
from ..question_contracts import QuestionData
from .question_authoring import run_audit
from ..banks import add_members, owned_questions
from ..database import utcnow
from . import diagnosis
from .ocr_common import (digest, transaction, check_class, batch_guard, sheet_guard, version,
                         audit, answers, invalidate, sheet_fingerprint)


def question_values(data):
    values = data.model_dump(mode='json')
    if values.get('options'):
        values['options'] = [{'label': label, 'text': text} for label, text in zip('ABCD', values['options'])]
    return values


def checked_question(db, user, data, confirmed=False, bank_id=None, source='manual'):
    from .question_visuals import validate_assets
    validate_assets(db, user.profile_id, data.visual_content.model_dump(mode='json'))
    report = run_audit(data.content, data.analysis)
    if report['overall'] == 'blocked' or report['overall'] == 'warning' and not confirmed:
        raise HTTPException(409, {'message': '题目需修正或人工确认', 'audit_report': report})
    question = Question(**question_values(data), teacher_id=user.profile_id, school_id=user.school_id,
                        source=source, bank_id=bank_id, audit_status=report['overall'], audit_report=report)
    db.add(question)
    db.flush()
    if bank_id:
        add_members(db, db.get(ExamBank, bank_id), [question.question_id])
    return question


def data_from_snapshot(snapshot):
    values = {k: snapshot.get(k) for k in QuestionData.model_fields if k in snapshot}
    if values.get('options'):
        values['options'] = [option['text'] for option in values['options']]
    values['analysis'] = values.get('analysis') or ''
    return QuestionData.model_validate(values)


def paper_hash(paper, configuration):
    return digest([paper.class_id, str(paper.type), configuration.items,
        [[item.item_id, item.question_id, str(item.max_score), item.snapshot] for item in paper.items]])


def configuration(db, user, paper_id):
    paper = db.scalar(managed_exams(user).where(ExamPaper.paper_id == paper_id))
    if not paper:
        raise HTTPException(404, '考试不存在')
    check_class(db, user, paper.class_id)
    config = db.get(OCRPaperConfiguration, paper_id)
    if not config or not paper.items:
        raise HTTPException(409, '请先完成该考试的最小试卷配置')
    if config.frozen_hash and config.frozen_hash != paper_hash(paper, config):
        raise HTTPException(409, '试卷依据已变化，需建立新试卷版本')
    return paper, config


def configure_paper(db, user, data, paper_id=None):
    with transaction(db):
        check_class(db, user, data.class_id)
        labels = [item.label for item in data.items]
        if len(set(labels)) != len(labels):
            raise HTTPException(422, '试卷题号不能重复')
        paper = db.scalar(managed_exams(user).where(ExamPaper.paper_id == paper_id)) if paper_id else None
        if paper_id and not paper:
            raise HTTPException(404, '考试不存在')
        config = db.get(OCRPaperConfiguration, paper_id) if paper_id else None
        if config and config.frozen_hash:
            raise HTTPException(409, '已被批次引用的试卷依据已冻结，请复制为新试卷')
        if not paper:
            paper = ExamPaper(school_id=user.school_id, teacher_id=user.profile_id, class_id=data.class_id,
                              name=data.name, type=data.type)
            db.add(paper)
            db.flush()
        if paper.class_id != data.class_id:
            raise HTTPException(409, '不能更改考试班级')
        existing = list(paper.items)
        if existing:
            if len(existing) != len(data.items) or any(item.question_id != body.question_id or item.max_score != body.max_score
                                                     for item, body in zip(existing, data.items)):
                raise HTTPException(409, '已有考试题目不能替换，请创建新试卷')
        else:
            for position, body in enumerate(data.items):
                if body.question_id:
                    question = db.scalar(owned_questions(user).where(Question.question_id == body.question_id))
                    if not question:
                        raise HTTPException(404, '题目不存在')
                    normalized = data_from_snapshot({k: getattr(question, k) for k in QuestionData.model_fields})
                    report = run_audit(normalized.content, normalized.analysis)
                    if question.audit_status == 'blocked' or report['overall'] == 'blocked' or report['overall'] == 'warning' and not body.confirm_review:
                        raise HTTPException(409, '引用题目未通过审核或尚未人工确认')
                elif body.question:
                    question = checked_question(db, user, body.question, body.confirm_review)
                else:
                    raise HTTPException(422, '请选择已有题目或填写完整题目')
                snapshot = {k: getattr(question, k) for k in ('visual_content', 'content', 'question_type', 'options', 'answer', 'analysis', 'knowledge_points')}
                db.add(ExamPaperQuestion(school_id=user.school_id, paper_id=paper.paper_id,
                    question_id=question.question_id, sort_order=position + 1, max_score=body.max_score, snapshot=snapshot))
            db.flush()
            db.expire(paper, ['items'])
        for item, body in zip(paper.items, data.items):
            normalized = data_from_snapshot(item.snapshot)
            report = run_audit(normalized.content, normalized.analysis)
            if report['overall'] == 'blocked' or report['overall'] == 'warning' and not body.confirm_review:
                raise HTTPException(409, '考试快照需审核或人工确认')
        if not config:
            config = OCRPaperConfiguration(paper_id=paper.paper_id, items=[])
            db.add(config)
        config.items = [{'label': body.label, 'item_id': item.item_id, 'rubric': body.rubric}
                        for body, item in zip(data.items, paper.items)]
        config.revision = (config.revision or 0) + 1
        paper.name, paper.type = data.name, data.type
    return paper.paper_id


def group_sheet(db, user, batch_id, data):
    with transaction(db):
        batch = batch_guard(db, user, batch_id, True)
        version(batch, data.revision)
        if batch.purpose != 'answer_sheet':
            raise HTTPException(409, '试卷导入批次不创建学生作答')
        student = db.get(Student, data.student_id)
        paper, config = configuration(db, user, data.paper_id)
        if not student or student.class_id != batch.class_id or student.school_id != batch.school_id or paper.class_id != batch.class_id:
            raise HTTPException(404, '学生或考试不属于当前班级')
        if data.taken_at > utcnow():
            raise HTTPException(422, '考试时间不能晚于现在')
        page_ids = list(dict.fromkeys(data.page_ids))
        pages = list(db.scalars(select(OCRPage).where(OCRPage.batch_id == batch_id, OCRPage.page_id.in_(page_ids))))
        if len(pages) != len(page_ids) or any(not p.preview_key for p in pages):
            raise HTTPException(409, '页面不存在或预览尚未就绪')
        if any(page.geometry.get('multiple_students') for page in pages):
            raise HTTPException(409, '同页包含多名学生，请先拆分成每页一名学生后重新上传')
        file_ids = {p.file_id for p in pages}
        if db.scalar(select(OCRJob.job_id).where(OCRJob.batch_id == batch_id, OCRJob.state.in_(['pending', 'running']),
                (OCRJob.file_id.in_(file_ids)) | (OCRJob.page_id.in_(page_ids))).limit(1)):
            raise HTTPException(409, '这些页面仍在识别或提取中，请等待后再确认分组')
        sheet = db.get(OCRSheet, data.sheet_id) if data.sheet_id else None
        if data.sheet_id and (not sheet or sheet.batch_id != batch_id):
            raise HTTPException(404, '学生作答不存在')
        if sheet:
            version(sheet, data.sheet_revision)
            if sheet.record_id:
                raise HTTPException(409, '已发布作答不能更换学生、页组或考试，请使用成绩修订')
        occupied = list(db.scalars(select(OCRSheetPage).where(OCRSheetPage.page_id.in_(page_ids))))
        if any(link.sheet_id != (sheet.sheet_id if sheet else None) for link in occupied):
            raise HTTPException(409, '这些页面已属于另一份学生作答，请先调整原页组')
        if not sheet:
            sheet = OCRSheet(batch_id=batch_id, student_id=student.student_id, paper_id=paper.paper_id, taken_at=data.taken_at)
            db.add(sheet)
            db.flush()
        else:
            db.execute(delete(OCRSheetPage).where(OCRSheetPage.sheet_id == sheet.sheet_id))
            db.execute(delete(OCRAnswerDraft).where(OCRAnswerDraft.sheet_id == sheet.sheet_id))
            sheet.student_id, sheet.paper_id, sheet.taken_at = student.student_id, paper.paper_id, data.taken_at
            sheet.revision += 1
        for page in pages:
            db.add(OCRSheetPage(batch_id=batch_id, sheet_id=sheet.sheet_id, page_id=page.page_id))
        by_label, issues = {}, []
        for page in sorted(pages, key=lambda p: (p.file_id, p.number)):
            for extracted in (page.extracted or {}).get('answers', []):
                label = extracted['label']
                if label in by_label:
                    issues.append(f'重复题号：{label}，需合并或核对')
                else:
                    by_label[label] = (extracted['answer'], page.page_id)
        known = {i['label'] for i in config.items}
        issues.extend(f'未知题号：{label}' for label in by_label if label not in known)
        for item, meta in zip(paper.items, config.items):
            text, source_page = by_label.get(meta['label'], ('', None))
            db.add(OCRAnswerDraft(sheet_id=sheet.sheet_id, item_id=item.item_id, label=meta['label'], max_score=item.max_score,
                answer=text, observed=bool(text.strip()), source=[{'page_id': source_page, 'origin': 'extracted'}] if source_page else []))
        sheet.grouping_confirmed, sheet.issues = True, issues
        config.frozen_hash = paper_hash(paper, config)
        batch.revision += 1
        audit(db, user, batch_id, 'grouping', sheet.sheet_id, {'pages': page_ids, 'student_id': student.student_id})
    return sheet.sheet_id


def edit_answer(db, user, draft_id, data):
    with transaction(db):
        draft = db.get(OCRAnswerDraft, draft_id)
        if not draft:
            raise HTTPException(404, '答案不存在')
        sheet, batch = sheet_guard(db, user, draft.sheet_id, True)
        version(draft, data.revision)
        if data.final_score is not None and data.final_score > draft.max_score:
            raise HTTPException(422, '得分不能超过本题满分')
        if data.blank_confirmed and data.answer.strip():
            raise HTTPException(422, '有答案时不能确认空白')
        changed = draft.answer != data.answer or draft.blank_confirmed != data.blank_confirmed
        if data.confirmed and (data.final_score is None or not data.answer.strip() and not data.blank_confirmed):
            raise HTTPException(409, '请先核对答案/真空白并判分')
        if data.blank_confirmed and data.final_score not in (None, Decimal(0)):
            raise HTTPException(422, '确认空白只能记0分')
        before = {'answer': draft.answer, 'score': str(draft.final_score), 'confirmed': draft.confirmed}
        draft.answer, draft.blank_confirmed, draft.observed = data.answer, data.blank_confirmed, bool(data.answer.strip()) or data.blank_confirmed
        draft.final_score, draft.reason, draft.confirmed = data.final_score, data.reason, data.confirmed
        if changed:
            draft.suggestion = None
        draft.revision += 1
        sheet.revision += 1
        sheet.state = 'review'
        batch.revision += 1
        audit(db, user, batch.batch_id, 'answer_edit', draft_id, {'before': before,
            'after': {'answer': data.answer, 'score': str(data.final_score), 'confirmed': data.confirmed}, 'reason': data.reason})
    return sheet.sheet_id


def publishable(db, user, sheet):
    batch = batch_guard(db, user, sheet.batch_id, True)
    paper, config = configuration(db, user, sheet.paper_id)
    student = db.get(Student, sheet.student_id)
    drafts = answers(db, sheet)
    if not student or student.class_id != batch.class_id or paper.class_id != batch.class_id:
        raise HTTPException(409, '学生或试卷班级已变化')
    if not sheet.grouping_confirmed or sheet.issues or {d.item_id for d in drafts} != {i.item_id for i in paper.items}:
        raise HTTPException(409, '请完成页面分组、题号核对及缺题处理')
    if any(not d.confirmed or not d.observed or d.final_score is None for d in drafts):
        raise HTTPException(409, '该份尚有题目未正式复核确认')
    return paper, drafts


def publish_one(db, user, batch_id, selection, request_key):
    with transaction(db):
        sheet, batch = sheet_guard(db, user, selection.sheet_id, True)
        if batch.batch_id != batch_id:
            raise HTTPException(404, '作答不属于所选批次')
        previous = db.scalar(select(OCRPublication).where(OCRPublication.sheet_id == sheet.sheet_id,
                                                          OCRPublication.request_key == request_key))
        if previous:
            if previous.revision != selection.revision:
                raise HTTPException(409, '同一请求标识不能用于不同修订')
            return {'sheet_id': sheet.sheet_id, 'record_id': previous.record_id, 'status': 'saved'}
        version(sheet, selection.revision)
        paper, drafts = publishable(db, user, sheet)
        fingerprint = sheet_fingerprint(db, sheet)
        existing = list(db.scalars(select(ExamRecord).where(ExamRecord.paper_id == paper.paper_id,
            ExamRecord.student_id == sheet.student_id).order_by(ExamRecord.attempt_number)))
        if existing and not selection.mode:
            raise HTTPException(409, '已有考试尝试，请明确选择修订或新增')
        record = None
        if selection.mode == 'revise':
            record = next((r for r in existing if r.record_id == selection.record_id), None)
            if not record or not selection.reason.strip() or diagnosis.record_fingerprint(record) != selection.record_fingerprint:
                raise HTTPException(409, '修订目标/原因/版本不匹配，请重新核对')
            if record.taken_at != sheet.taken_at:
                raise HTTPException(409, '修订必须保持原考试时间，请核对实际考试时间')
        elif sheet.record_id:
            raise HTTPException(409, '已发布作答请显式修订原尝试，不重复新增')
        if not record:
            record = ExamRecord(student_id=sheet.student_id, paper_id=paper.paper_id, class_id=batch.class_id,
                                attempt_number=max((r.attempt_number for r in existing), default=0) + 1, taken_at=sheet.taken_at)
            db.add(record)
            db.flush()
        old = {answer.item_id: answer for answer in record.answers}
        changes = []
        for draft in drafts:
            answer = old.get(draft.item_id)
            before = {'answer': answer.student_answer, 'score': str(answer.score)} if answer else None
            if not answer:
                answer = StudentAnswer(record=record, item_id=draft.item_id, paper_id=paper.paper_id,
                                       student_answer=draft.answer, score=draft.final_score, is_correct=draft.final_score == draft.max_score)
                db.add(answer)
            else:
                answer.student_answer, answer.score = draft.answer, draft.final_score
                answer.is_correct = draft.final_score == draft.max_score
            changes.append({'item_id': draft.item_id, 'before': before,
                            'after': {'answer': draft.answer, 'score': str(draft.final_score)}})
        db.flush()
        db.expire(record, ['answers'])
        publication = OCRPublication(sheet_id=sheet.sheet_id, record_id=record.record_id, revision=sheet.revision,
            request_key=request_key, fingerprint=fingerprint)
        db.add(publication)
        db.flush()  # OCR source identity must exist before sync_exam reads evidence time.
        job = diagnosis.enqueue(db, record)
        from types import SimpleNamespace
        from .adaptive_practice import refresh_mastery
        refresh_mastery(db, SimpleNamespace(student_id=sheet.student_id, teacher_id=paper.teacher_id))
        sheet.record_id, sheet.state = record.record_id, 'published'
        batch.revision += 1
        audit(db, user, batch_id, 'publication', record.record_id, {'changes': changes, 'reason': selection.reason,
                                                                 'publication_id': publication.publication_id})
        result = {'sheet_id': sheet.sheet_id, 'record_id': record.record_id, 'status': 'saved', 'diagnosis_job_id': job.job_id}
    return result


def publish_batch(db, user, batch_id, data):
    batch_guard(db, user, batch_id, True)
    results = []
    for selection in data.sheets:
        try:
            results.append(publish_one(db, user, batch_id, selection, data.request_key))
        except HTTPException as error:
            results.append({'sheet_id': selection.sheet_id, 'status': 'failed', 'code': error.status_code, 'error': error.detail})
    return {'items': results, 'saved': sum(r['status'] == 'saved' for r in results)}
