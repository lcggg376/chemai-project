"""Revision-bound question import using the existing chemistry audit and ownership."""
import json
from fastapi import HTTPException
from sqlalchemy import select
from ..auth import owned_banks
from ..models import ExamBank
from ..ocr_models import OCRAudit, OCRQuestionDraft, OCRImportReceipt, OCRPage
from ..question_contracts import QuestionData, rebase_visual_positions
from .question_authoring import run_audit
from .ocr_common import transaction, digest, batch_guard, version, audit
from .ocr_grading import checked_question
from .ocr_metadata import logical_papers
from .ocr_paper_context import draft_section, paper_source, scoped_regions, section_fingerprint, stem_visual_positions


def guard(db, user, draft_id):
    draft = db.get(OCRQuestionDraft, draft_id)
    if not draft:
        raise HTTPException(404, '题目草稿不存在')
    return draft, batch_guard(db, user, draft.batch_id, True)


def fingerprint(db, draft):
    sources = []
    for source in draft.sources:
        page = db.get(OCRPage, source['page_id'])
        if not page or page.batch_id != draft.batch_id:
            raise HTTPException(404, '来源页面不存在')
        sources.append([page.page_id, page.revision])
    inputs = [draft.data, draft.sources, sources]
    if draft.source_fingerprint:
        inputs.append(draft.source_fingerprint)
    return digest(inputs)


def check_draft_sources(draft, sections):
    section = draft_section(draft, sections)
    if draft.source_fingerprint and (section is None or section['ambiguous'] or section['end'] is None
            or section_fingerprint(section) != draft.source_fingerprint):
        raise HTTPException(409, '题目来源或边界已变，请重新提取并核对')
    return section


def draft_scope(draft, sections, page_scopes):
    section = draft_section(draft, sections)
    if section:
        return section['scope']
    if draft.paper_scope:
        return draft.paper_scope
    scopes = {page_scopes.get(source['page_id']) for source in draft.sources}
    return next(iter(scopes)) if len(scopes) == 1 else None


def adopted_region_fingerprint(db, draft, section):
    """Advance a derivation only across recorded region edits on its sources."""
    if section is None or section['ambiguous'] or section['end'] is None:
        return None
    recorded = {source['page_id']: source['revision'] for source in draft.sources}
    current = {page.page_id: page.revision for _, page in section['lines']}
    previous = {page_id: recorded.get(page_id, revision) for page_id, revision in current.items()}
    if section_fingerprint(section, revisions=previous) != draft.source_fingerprint:
        return None
    changed = {page_id for page_id, revision in current.items() if revision != previous[page_id]}
    if changed:
        region_revisions = {page_id: set() for page_id in changed}
        revision_field = OCRAudit.detail['region_revision'].as_integer()
        for page_id, revision in db.execute(select(OCRAudit.target_id, revision_field).where(
                OCRAudit.batch_id == draft.batch_id, OCRAudit.kind == 'page_edit',
                OCRAudit.target_id.in_(changed), revision_field.is_not(None))):
            if previous[page_id] < revision <= current[page_id]:
                region_revisions[page_id].add(revision)
        if any(len(revisions) != current[page_id] - previous[page_id]
               for page_id, revisions in region_revisions.items()):
            return None
    return section_fingerprint(section)


def planned_picture_regions(pages, label, section, sections):
    planned = []
    for page in pages:
        document = page.content_document or {}
        confirmed = [region for region in document.get('regions', [])
                     if region['confirmed'] and region['question_label'] == label]
        if not confirmed:
            continue
        occurrences = {key: {index for _, source, index in candidate['entries']
                             if source.page_id == page.page_id}
                       for key, candidate in sections.items() if candidate['label'] == label}
        occurrences = {key: indices for key, indices in occurrences.items() if indices}
        target = (section['scope'], label) if section else None
        if len(occurrences) > 1:
            known_ids = {region['id'] for region in scoped_regions(page, document, {label}, sections)}
            if target not in occurrences or any(region['id'] not in known_ids for region in confirmed):
                raise HTTPException(409, '同页有相同题号的不同题目，请核对图片区域与题目的位置')
            selected_ids = {region['id'] for region in scoped_regions(
                page, document, {label}, sections, occurrences[target])}
            confirmed = [region for region in confirmed if region['id'] in selected_ids]
        elif occurrences and target and target not in occurrences:
            continue
        planned.extend((page, region) for region in confirmed)
    return planned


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
        same_source = draft.label == data.label and set(previous_sources) == set(source_ids)
        keep_derived_sources = same_source and bool(draft.source_fingerprint)
        retain_visuals = ('visual_content' not in data.data and draft.data.get('visual_content')
                          and not data.replace_visuals_from_sources)
        if retain_visuals:
            data.data = {**data.data, 'visual_content': draft.data['visual_content']}
        if data.replace_visuals_from_sources:
            from .question_visuals import create as create_asset
            _, sections, _ = paper_source(db, batch, text_only=True)
            section = draft_section(draft, sections) if same_source else None
            planned = planned_picture_regions(pages, data.label, section, sections)
            if len(planned) > 20:
                raise HTTPException(422, '每题最多关联20个图片或表格区域')
            positions = {}
            if section and not section['ambiguous'] and data.data.get('question_type', 'choice') != 'choice':
                documents = {page.page_id: page.content_document or {} for page in pages}
                positions = stem_visual_positions(section, documents, data.data.get('content'))
            visuals = []
            for page, region in planned:
                ident = create_asset(db, user, page.page_id, region['id'], page.revision, atomic=False)
                block = {'asset_id': ident, 'slot': region['slot'], 'kind': region['kind'], 'table': region.get('table')}
                page_positions = positions.get(page.page_id, {})
                if region['id'] in page_positions:
                    block['after_line'] = page_positions[region['id']]
                visuals.append(block)
            data.data = {**data.data, 'visual_content': {'blocks': visuals}}
            if keep_derived_sources and (signature := adopted_region_fingerprint(db, draft, section)):
                draft.source_fingerprint = signature
                keep_derived_sources = False
        if 'visual_content' in data.data:
            from .question_visuals import validate_assets
            try:
                validate_assets(db, user.profile_id, data.data['visual_content'])
            except ValueError:
                raise HTTPException(422, '试题图文引用不合法') from None
        if len(json.dumps(data.data, ensure_ascii=False)) > 80000:
            raise HTTPException(422, '图文题目内容超限，请缩减表格文字或分题保存')
        origins = dict(draft.field_origins)
        for name, value in data.data.items():
            if name not in draft.data or value != draft.data[name]:
                origins[name] = 'teacher'
        if retain_visuals:
            data.data['visual_content'] = rebase_visual_positions(
                data.data['visual_content'], draft.data.get('content'), data.data.get('content'))
        draft.field_origins = {name: origins.get(name, 'teacher') for name in data.data}
        if not same_source:
            draft.source_fingerprint, draft.paper_scope = None, None
        draft.data, draft.label = data.data, data.label
        if not keep_derived_sources:
            draft.sources = [{**(previous_sources.get(page.page_id) or {'page_id': page.page_id, 'origin': 'teacher'}),
                              'revision': page.revision, 'snippet': page.text[:2000]} for page in pages]
        draft.audit, draft.audit_hash = None, None
        draft.revision += 1
        batch.revision += 1
        audit(db, user, batch_id, 'question_edit', draft.draft_id, {'revision': draft.revision, 'sources': source_ids})
    return draft.draft_id


def audit_draft(db, user, draft_id, data):
    with transaction(db):
        draft, batch = guard(db, user, draft_id)
        version(draft, data.revision)
        if draft.source_fingerprint:
            check_draft_sources(draft, paper_source(db, batch, text_only=True)[1])
        normalized = QuestionData.model_validate(draft.data)
        report = run_audit(normalized.content, normalized.analysis)
        draft.audit, draft.audit_hash = report, fingerprint(db, draft)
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
        pages, sections, _ = paper_source(db, batch, text_only=True)
        section = check_draft_sources(draft, sections)
        page_scopes = {page.page_id: f'{paper[0].file_id}:0'
                       for paper in logical_papers(pages, batch.paper_groups) for page in paper}
        scope = draft_scope(draft, sections, page_scopes)
        other_drafts = list(db.scalars(select(OCRQuestionDraft).where(
            OCRQuestionDraft.batch_id == batch_id, OCRQuestionDraft.label == draft.label,
            OCRQuestionDraft.draft_id != draft.draft_id)))
        if (not draft.label.strip() or section and section['ambiguous'] or any(
                scope is None or draft_scope(other, sections, page_scopes) in (None, scope)
                for other in other_drafts)):
            raise HTTPException(409, '请先明确题号，重复片段须合并或改为不同题号')
        if db.scalar(owned_banks(user).where(ExamBank.bank_id == selected.bank_id)) is None:
            raise HTTPException(404, '本人可写题库不存在')
        earlier = db.scalar(select(OCRImportReceipt).where(OCRImportReceipt.draft_id == draft.draft_id))
        if earlier and not selected.new_version:
            raise HTTPException(409, '该草稿已有正式题目，请明确确认创建新题版本')
        normalized = QuestionData.model_validate(draft.data)
        if draft.audit_hash != fingerprint(db, draft) or not draft.audit:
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
