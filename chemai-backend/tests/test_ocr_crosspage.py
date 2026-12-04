"""Cross-page papers keep a single numbered owner and all actual source revisions."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import make_session_factory
from app.models import Question
from app.ocr_models import OCRBatch, OCRFile, OCRPage, OCRJob, OCRQuestionDraft, OCRImportReceipt, OCRAudit
from app.services import ocr_pipeline as pipeline, ocr_providers as providers
from app.services.ocr_paper_context import question_context, continuation_contexts, extraction_input, table_option_references
from app.services.ocr_metadata import source_sections
from test_auth import seeded, settings, login
from test_ocr import client, upload, drain, get_batch

CAPTURE = json.loads((Path(__file__).parent / 'fixtures/ocr_fidelity/crosspage_questions.json').read_text(encoding='utf-8'))


def complete_output():
    """Explicit test oracle using the stored continuation's four real options."""
    output = deepcopy(CAPTURE['rejected_owner'])
    output['questions'][-1]['data']['options'] = deepcopy(CAPTURE['rejected_continuation']['questions'][0]['data']['options'])
    return output


def two_pages(client, engine, seeded, *, ready=True):
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    with Session(engine) as db:
        first = db.scalar(select(OCRPage).where(OCRPage.batch_id == identity))
        second = OCRPage(batch_id=identity, file_id=first.file_id, number=1, preview_key=first.preview_key,
                         geometry=first.geometry)
        db.add(second); db.flush()
        db.get(OCRFile, first.file_id).page_count = 2
        if ready:
            first.text, second.text = CAPTURE['texts']
            first.provider = second.provider = 'test'
        ids = first.page_id, second.page_id
        db.commit()
    return headers, identity, ids


def extract_batch(client, headers, identity, key):
    batch = get_batch(client, headers, identity)
    response = client.post(f'/api/ocr/batches/{identity}/extract', headers=headers,
                           json={'revision': batch['revision'], 'request_key': key})
    assert response.status_code == 200, response.text


def model_capture(monkeypatch, labels=('11', '12', '13')):
    calls = []
    def model(prompt, payload):
        calls.append(deepcopy(payload))
        assert payload['owned_labels'] == list(labels)
        assert '由结构不能推测出对应性质的是' in payload['text']
        assert '$SO_{3}$具有氧化性' in payload['text']
        assert len(payload['source_pages']) == 2
        output = complete_output()
        output['questions'] = [item for item in output['questions'] if item['label'] in labels]
        return output
    monkeypatch.setattr(providers, 'model_json', model)
    return calls


@pytest.mark.parametrize('order', [(0, 1), (1, 0)])
def test_real_split_question_waits_for_both_ocr_pages_and_has_one_owner(client, engine, seeded, monkeypatch, order):
    headers, identity, ids = two_pages(client, engine, seeded, ready=False)
    calls = model_capture(monkeypatch)
    for position in order:
        with Session(engine) as db:
            pipeline.accept_ocr(db, db.get(OCRBatch, identity), db.get(OCRPage, ids[position]),
                {'text': CAPTURE['texts'][position], 'provider': 'test', 'needs_review': True})
            assert db.query(OCRJob).filter_by(kind='extract').count() == 0
            db.commit()
    drain(engine)
    assert calls == [] and get_batch(client, headers, identity)['drafts'] == []
    extract_batch(client, headers, identity, 'extract-crosspage')
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert len(calls) == 1 and len(batch['drafts']) == 3 and not batch['active']
    assert [d['label'] for d in batch['drafts']] == ['11', '12', '13']
    last = batch['drafts'][-1]
    assert last['data']['answer'] == 'A' and 'VSEPR' in last['data']['analysis']
    assert last['data']['content'] == CAPTURE['rejected_owner']['questions'][-1]['data']['content']
    assert [(s['page_id'], s['origin']) for s in last['sources']] == [(ids[0], 'extracted'), (ids[1], 'extracted_continuation')]
    assert {s['revision'] for s in last['sources']} == {1}
    assert [d['data']['answer'] for d in batch['drafts']] == ['D', 'A', 'A']


def test_retrying_both_legacy_failures_upgrades_to_one_context_job(client, engine, seeded, monkeypatch):
    headers, identity, ids = two_pages(client, engine, seeded)
    calls = model_capture(monkeypatch)
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        for page_id, rejected in zip(reversed(ids), [CAPTURE['rejected_continuation'], CAPTURE['rejected_owner']]):
            page = db.get(OCRPage, page_id)
            job = pipeline.enqueue(db, batch, 'extract', f'page:{page_id}', {'revision': page.revision}, page_id=page_id)
            job.state, job.result = 'failed', {'completed': False, 'output': rejected}
        db.commit()
    batch = get_batch(client, headers, identity)
    assert client.post(f'/api/ocr/batches/{identity}/retry', headers=headers,
                       json={'revision': batch['revision'], 'request_key': 'retry-crosspage'}).status_code == 200
    drain(engine)
    assert calls == [] and get_batch(client, headers, identity)['drafts'] == []
    extract_batch(client, headers, identity, 'extract-after-legacy-retry')
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert len(calls) == 1 and len(batch['drafts']) == 3 and not batch['active']
    with Session(engine) as db:
        jobs = db.scalars(select(OCRJob).where(OCRJob.kind == 'extract').order_by(OCRJob.job_id)).all()
        assert [j.state for j in jobs] == ['failed', 'failed', 'succeeded']
        assert [j.result['completed'] for j in jobs[:2]] == [False, False]


def test_legacy_waiting_extract_does_not_starve_remaining_ocr(client, engine, seeded):
    _, identity, ids = two_pages(client, engine, seeded, ready=False)
    with Session(engine) as db:
        first = db.get(OCRPage, ids[0]); first.text = CAPTURE['texts'][0]; first.provider = 'test'
        batch = db.get(OCRBatch, identity)
        legacy = pipeline.enqueue(db, batch, 'extract', f'page:{ids[0]}', {'revision': first.revision}, page_id=ids[0])
        ocr = pipeline.enqueue(db, batch, 'ocr', f'page:{ids[1]}', {'revision': 0}, page_id=ids[1])
        expected_id = ocr.job_id; db.commit()
    claimed = pipeline.claim(make_session_factory(engine))
    assert claimed[0] == expected_id


@pytest.mark.parametrize('failure', ['missing_question', 'missing_options'])
def test_split_question_cannot_be_silently_dropped_or_marked_complete(client, engine, seeded, monkeypatch, failure):
    headers, identity, ids = two_pages(client, engine, seeded)
    output = deepcopy(CAPTURE['rejected_owner'])
    if failure == 'missing_question':
        output['questions'].pop()
    monkeypatch.setattr(providers, 'model_json', lambda *_: output)
    extract_batch(client, headers, identity, 'extract-incomplete')
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert [draft['label'] for draft in batch['drafts']] == ['11', '12']
    assert batch['status'] != 'complete'
    reason = 'incomplete_extracted_questions' if failure == 'missing_question' else 'invalid_extracted_options'
    assert {'label': '13', 'page_id': ids[0], 'reason': reason} in batch['progress']['pending_questions']


@pytest.mark.parametrize('change', ['modify', 'expand', 'shrink'])
def test_context_revision_and_membership_changes_fence_old_output_and_schedule_owner(client, engine, seeded, monkeypatch, change):
    headers, identity, ids = two_pages(client, engine, seeded)
    monkeypatch.setattr(providers, 'capabilities', lambda: {'llm': {'configured': True}})
    with Session(engine) as db:
        if change == 'expand':
            db.get(OCRPage, ids[1]).text = '14.另一题\nA.一\nB.二\nC.三\nD.四'
        jobs = pipeline.enqueue_paper_extractions(db, db.get(OCRBatch, identity), db.get(OCRPage, ids[0]).file_id)
        old_id = next(j.job_id for j in jobs if j.page_id == ids[0]); db.commit()
    page = get_batch(client, headers, identity)['pages'][1]
    new_text = '14.新的题号边界\nA.一\nB.二\nC.三\nD.四' if change == 'shrink' else CAPTURE['texts'][1] + '\n补充原文'
    response = client.patch(f'/api/ocr/pages/{ids[1]}', headers=headers,
        json={'revision': page['revision'], 'text': new_text})
    assert response.status_code == 200, response.text
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        assert not pipeline.current(db, db.get(OCRJob, old_id), batch)
        assert db.query(OCRJob).filter_by(kind='extract', page_id=ids[0]).count() == 1
    extract_batch(client, headers, identity, f'extract-boundary-{change}')
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        jobs = db.scalars(select(OCRJob).where(OCRJob.kind == 'extract', OCRJob.page_id == ids[0]).order_by(OCRJob.job_id)).all()
        assert len(jobs) == 2 and pipeline.current(db, jobs[-1], batch)
        if change == 'shrink':
            assert str(ids[1]) not in jobs[-1].payload['source_revisions']
        else:
            assert jobs[-1].payload['source_revisions'][str(ids[1])] == page['revision'] + 1


def test_reextracting_continuation_preserves_teacher_and_imported_drafts(client, engine, seeded, monkeypatch):
    headers, identity, ids = two_pages(client, engine, seeded)
    initial_calls = model_capture(monkeypatch)
    extract_batch(client, headers, identity, 'extract-before-review')
    drain(engine)
    assert len(initial_calls) == 1
    with Session(engine) as db:
        drafts = list(db.scalars(select(OCRQuestionDraft).order_by(OCRQuestionDraft.label)))
        drafts[0].data = {**drafts[0].data, 'content': '教师修订题干'}
        drafts[0].field_origins = {**drafts[0].field_origins, 'content': 'teacher'}
        qid = db.scalar(select(Question.question_id).where(Question.bank_id == seeded['bank']))
        db.add(OCRImportReceipt(draft_id=drafts[2].draft_id, revision=drafts[2].revision,
                               bank_id=seeded['bank'], question_id=qid))
        frozen = deepcopy((drafts[2].data, drafts[2].sources, drafts[2].revision))
        db.commit()

    calls = model_capture(monkeypatch, ('13',))
    page = get_batch(client, headers, identity)['pages'][1]
    response = client.patch(f'/api/ocr/pages/{ids[1]}', headers=headers,
                            json={'revision': page['revision'], 'text': CAPTURE['texts'][1] + '\n补充原文'})
    assert response.status_code == 200, response.text
    page = get_batch(client, headers, identity)['pages'][1]
    response = client.post(f'/api/ocr/pages/{ids[1]}/extract', headers=headers, json={'revision': page['revision']})
    assert response.status_code == 200, response.text
    drain(engine)
    assert len(calls) == 1
    with Session(engine) as db:
        drafts = list(db.scalars(select(OCRQuestionDraft).order_by(OCRQuestionDraft.label)))
        assert drafts[0].data['content'] == '教师修订题干'
        assert (drafts[2].data, drafts[2].sources, drafts[2].revision) == frozen


@pytest.mark.parametrize('file_id,number', [(2, 0), (1, 2)])
def test_unproven_cross_file_or_missing_page_never_supplies_continuation(file_id, number):
    pages = [SimpleNamespace(page_id=1, file_id=1, number=0, revision=1, text='13.起始题', content_document=None),
             SimpleNamespace(page_id=2, file_id=file_id, number=number, revision=1, text='续页选项\n【答案】A', content_document=None)]
    assert [p.page_id for p in question_context(pages[0], pages)['sources']] == [1]


def test_repeated_short_table_labels_do_not_pull_next_question_blocks_into_prefix():
    lines = ['A', '前题表格', '【答案】A', '14.新题', 'A', '后题表格']
    document = {'size': [200, 300], 'blocks': [{'id': str(i), 'kind': 'text', 'text': text, 'source': text}
                                             for i, text in enumerate(lines)]}
    pages = [SimpleNamespace(page_id=1, file_id=1, number=0, revision=1, text='13.起始题', content_document=None),
             SimpleNamespace(page_id=2, file_id=1, number=1, revision=1, text='\n'.join(lines), content_document=document)]
    context = continuation_contexts(pages[1], source_sections(pages))
    assert context == [{'question_label': '13', 'block_ids': ['0', '1']}]
    payload = extraction_input(pages[0], pages)
    assert '后题表格' not in payload['text']
    assert [b['id'] for b in payload['source_pages'][1]['content_document']['blocks']] == ['0', '1', '2']


@pytest.mark.parametrize('tail', ['', '\n2.另一道完整题\nA.一\nB.二\nC.三\nD.四'])
def test_ambiguous_source_numbering_is_a_visible_failure_without_paid_extraction(client, engine, seeded, monkeypatch, tail):
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']; drain(engine)
    calls = []

    def only_unambiguous_question(_, payload):
        calls.append(payload['owned_labels'])
        return {'questions': [{'label': '2', 'data': {'content': '另一道完整题', 'options': ['一', '二', '三', '四']}}]}

    monkeypatch.setattr(providers, 'model_json', only_unambiguous_question)
    with Session(engine) as db:
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == identity))
        pipeline.accept_ocr(db, db.get(OCRBatch, identity), page,
            {'text': '1.第一题\nA.一\nB.二\nC.三\nD.四\n1.同号另一题' + tail, 'provider': 'test', 'needs_review': True})
        db.commit()
    extract_batch(client, headers, identity, 'extract-ambiguous')
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert calls == ([['2']] if tail else [])
    assert [draft['label'] for draft in batch['drafts']] == (['2'] if tail else [])
    assert not batch['active'] and batch['status'] != 'complete'
    assert any(question['label'] == '1' and question['reason'] == 'ambiguous_extracted_question_labels'
               and question['conflict_pages'] for question in batch['progress']['pending_questions'])


def test_multiline_provider_block_keeps_text_without_cross_question_leakage():
    from app.ocr_document import ContentDocument, TextBlock
    text = '1.起始题\nA.甲\nB.乙\nC.丙\nD.丁'
    document = ContentDocument(size=(200, 300), blocks=[TextBlock(id='whole', source=text, text=text)]).model_dump(mode='json')
    page = SimpleNamespace(page_id=1, file_id=1, number=0, revision=1, text=text, content_document=document)
    payload = extraction_input(page, [page])
    assert payload['text'] == text and len(payload['content_document']['blocks']) == 1
    first = SimpleNamespace(page_id=2, file_id=2, number=0, revision=1, text='13.上一页起始题', content_document=None)
    continued = 'A.续文甲\nB.续文乙\n14.下一题不应带入\nA.其他选项'
    document = ContentDocument(size=(200, 300), blocks=[TextBlock(id='whole', source=continued, text=continued)]).model_dump(mode='json')
    second = SimpleNamespace(page_id=3, file_id=2, number=1, revision=1, text=continued, content_document=document)
    payload = extraction_input(first, [first, second])
    assert '续文甲' in payload['text'] and '下一题' not in payload['text']
    assert payload['source_pages'][1]['content_document']['blocks'] == []


@pytest.mark.parametrize('original_state', ['succeeded', 'cancelled'])
def test_context_round_trip_does_not_reuse_obsolete_prior_job(client, engine, seeded, original_state):
    _, identity, ids = two_pages(client, engine, seeded)
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        second = db.get(OCRPage, ids[1])
        second.text = '14.另一题'
        first_jobs = pipeline.enqueue_paper_extractions(db, batch, second.file_id)
        original = next(j for j in first_jobs if j.page_id == ids[0]); original.state = original_state
        second.text = CAPTURE['texts'][1]; second.revision += 1
        middle = pipeline.enqueue_paper_extractions(db, batch, second.file_id)
        middle_owner = next(j for j in middle if j.page_id == ids[0]); middle_owner.state = 'succeeded'
        second.text = '14.另一题'; second.revision += 1
        final = pipeline.enqueue_paper_extractions(db, batch, second.file_id)
        final_owner = next(j for j in final if j.page_id == ids[0])
        assert final_owner.job_id not in (original.job_id, middle_owner.job_id)
        assert final_owner.state == 'pending' and pipeline.current(db, final_owner, batch)
        assert str(ids[1]) not in final_owner.payload['source_revisions']
        assert final_owner.payload['boundary_revisions'][str(ids[1])] == second.revision
        assert final_owner.payload['question_versions']['13'] == original.payload['question_versions']['13']
        assert final_owner.payload['question_versions']['13'] != middle_owner.payload['question_versions']['13']


def test_failed_new_ocr_cannot_reuse_previous_run_cached_text(client, engine, seeded):
    _, identity, ids = two_pages(client, engine, seeded)
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        first, second = (db.get(OCRPage, page_id) for page_id in ids)
        document = pipeline.enqueue(db, batch, 'document', f'file:{first.file_id}',
            {'revisions': {str(p.page_id): p.revision for p in (first, second)}, 'request_key': 'new-ocr'}, file_id=first.file_id)
        document.state = 'succeeded'
        first.revision += 1
        failed = pipeline.enqueue(db, batch, 'ocr', f'page:{second.page_id}', {'revision': second.revision}, page_id=second.page_id)
        failed.state = 'failed'
        db.flush()
        jobs = pipeline.enqueue_paper_extractions(db, batch, first.file_id)
        assert len(jobs) == 1 and jobs[0].payload['owned_labels'] == ['11', '12']
        assert str(second.page_id) not in jobs[0].payload['source_revisions']


def reference_table_document():
    from app.ocr_document import ContentDocument
    blocks = [{'id': 'stem', 'source': '13.由表中结构选择对应性质', 'text': '13.由表中结构选择对应性质',
               'kind': 'text', 'location': {'left': 5, 'top': 3, 'width': 150, 'height': 10}}]
    rows = [['选项', '结构']] + [[letter, value] for letter, value in zip('ABCD', ['$SO_{3}$', '乙', '丙', '丁'])]
    for index, (letter, value) in enumerate(rows[1:]):
        for suffix, text in [('label', letter), ('value', value)]:
            blocks.append({'id': f'{letter}_{suffix}', 'source': text, 'text': text, 'kind': 'text',
                           'location': {'left': 5 if suffix == 'label' else 30, 'top': 30 + index*20, 'width': 20, 'height': 10}})
    for index, letter in enumerate('ABCD'):
        blocks.append({'id': f'control_{letter}', 'source': letter + '.' + letter, 'text': letter + '.' + letter,
                       'kind': 'answer_control', 'location': {'left': 5 + index*30, 'top': 155, 'width': 20, 'height': 10}})
    blocks.append({'id': 'answer', 'source': '【答案】A', 'text': '【答案】A', 'kind': 'text'})
    return ContentDocument.model_validate({'size': [200, 300], 'blocks': blocks,
        'formulas': [{'id': 'formula', 'source': 'SO', 'latex': 'SO_{3}', 'line_id': 'A_value', 'status': 'recovered'}],
        'regions': [{'id': 'auto_table_reference', 'question_label': '13', 'slot': 'content', 'kind': 'table',
                     'confirmed': False, 'rect': {'left': 3, 'top': 20, 'width': 170, 'height': 115}, 'table': {'rows': rows}}]}).model_dump(mode='json')


@pytest.mark.parametrize('problem', [None, 'no_table', 'unconfirmed_manual', 'two_tables', 'row_missing', 'answer_first', 'controls_above', 'circle'])
def test_only_explicit_original_table_row_references_are_exposed(problem):
    document = reference_table_document()
    if problem == 'no_table':
        document['regions'] = []
    elif problem == 'unconfirmed_manual':
        document['regions'][0]['id'] = 'manual_pending'
    elif problem == 'two_tables':
        document['regions'].append({**document['regions'][0], 'id': 'auto_table_second'})
    elif problem == 'row_missing':
        document['regions'][0]['table']['rows'][-1][0] = '未标注'
    elif problem == 'answer_first':
        document['blocks'].insert(9, document['blocks'].pop())
    elif problem == 'controls_above':
        document['blocks'][9]['location']['top'] = 1
    elif problem == 'circle':
        document['blocks'][9]['text'] = document['blocks'][9]['source'] = 'A.○'
    page = SimpleNamespace(page_id=1, file_id=1, number=0, revision=1,
        text='\n'.join(b['text'] for b in document['blocks']), content_document=document)
    refs = table_option_references(page, document, source_sections([page]))
    assert bool(refs) == (problem is None)
    if problem is None:
        payload = extraction_input(page, [page])
        assert payload['table_option_references'][0]['options'] == list('ABCD')
        assert '\nA.A\n' not in payload['text']


def test_source_table_references_win_over_model_expansion_and_keep_teacher_options(client, engine, seeded, monkeypatch):
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']; drain(engine)
    document = reference_table_document()
    calls = []
    def model(prompt, payload):
        calls.append(payload)
        assert 'content只写题干及必要引用' in prompt
        assert payload['table_option_references'][0]['options'] == list('ABCD')
        return {'questions': [{'label': '13', 'data': {'content': '由表中结构选择对应性质', 'options': ['扩写甲', '扩写乙', '扩写丙', '扩写丁']}}]}
    monkeypatch.setattr(providers, 'model_json', model)
    with Session(engine) as db:
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == identity))
        page.content_document, page.text = document, '\n'.join(b['text'] for b in document['blocks'])
        page.provider = 'test'; page_id = page.page_id
        pipeline.enqueue_page_extraction(db, db.get(OCRBatch, identity), page); db.commit()
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert len(batch['drafts']) == 1 and len(calls) == 1
    assert batch['drafts'][0]['data']['options'] == list('ABCD')
    assert batch['drafts'][0]['data']['visual_content']['blocks'][0]['table']['rows'][1][1] == '$SO_{3}$'
    with Session(engine) as db:
        draft = db.get(OCRQuestionDraft, batch['drafts'][0]['draft_id'])
        draft.data = {**draft.data, 'options': ['教师甲', '教师乙', '教师丙', '教师丁']}
        draft.field_origins = {**draft.field_origins, 'options': 'teacher'}; db.commit()
    assert client.post(f'/api/ocr/pages/{page_id}/extract', headers=headers,
        json={'revision': batch['pages'][0]['revision']}).status_code == 200
    drain(engine)
    assert get_batch(client, headers, identity)['drafts'][0]['data']['options'] == ['教师甲', '教师乙', '教师丙', '教师丁']


def test_table_formula_must_really_remain_in_the_bound_table():
    document = reference_table_document()
    questions = [{'label': '13', 'data': {'content': '题干', 'options': list('ABCD')}}]
    assert pipeline.validate_extracted_formulas(questions, document) == []
    document['regions'][0]['table']['rows'][1][1] = '丢失公式'
    with pytest.raises(providers.ProviderError, match='extracted_formula_missing'):
        pipeline.validate_extracted_formulas(questions, document)


def moved_question(client, engine, seeded, *, conflict=None, legacy_source=False):
    headers, identity, ids = two_pages(client, engine, seeded)
    output = {'questions': [{'label': '13', 'data': {'content': '原识别题干', 'options': ['甲', '乙', '丙', '丁']}}]}
    with Session(engine) as db:
        first, second = (db.get(OCRPage, page_id) for page_id in ids)
        first.text, second.text = '试卷首页', '13.原识别题干\nA.甲\nB.乙\nC.丙\nD.丁\n【答案】B'
        pipeline.save_result(db, SimpleNamespace(kind='extract', page_id=second.page_id, payload={'owned_labels': ['13']}),
                             db.get(OCRBatch, identity), output)
        draft = db.scalar(select(OCRQuestionDraft).where(OCRQuestionDraft.batch_id == identity))
        draft.data = {**draft.data, 'content': '教师已修正的题干', 'analysis': '教师解析', 'options': ['教师甲', '教师乙', '教师丙', '教师丁']}
        draft.field_origins = {**draft.field_origins, 'content': 'teacher', 'analysis': 'teacher', 'options': 'teacher'}
        draft.audit, draft.audit_hash = {'passed': True}, 'old-audit'
        if legacy_source:
            draft.sources = [{key: value for key, value in source.items() if key != 'origin'} for source in draft.sources]
        before = {'id': draft.draft_id, 'data': deepcopy(draft.data), 'sources': deepcopy(draft.sources), 'revision': draft.revision}
        if conflict == 'published':
            qid = db.scalar(select(Question.question_id).where(Question.bank_id == seeded['bank']))
            db.add(OCRImportReceipt(draft_id=draft.draft_id, revision=draft.revision, bank_id=seeded['bank'], question_id=qid))
        elif conflict == 'multiple':
            db.add(OCRQuestionDraft(batch_id=identity, label='13', data=deepcopy(draft.data),
                sources=deepcopy(draft.sources), field_origins=deepcopy(draft.field_origins)))
        first.text = '13.修正后的起始题干'
        second.text = 'A.甲\nB.乙\nC.丙\nD.丁\n【答案】B'
        first.revision += 1; second.revision += 1
        first.extracted = second.extracted = None
        db.commit()
    return headers, identity, ids, output, before


@pytest.mark.parametrize('legacy_source', [False, True])
def test_moving_question_start_reuses_unpublished_draft_and_preserves_teacher_work(client, engine, seeded, monkeypatch, legacy_source):
    headers, identity, ids, output, before = moved_question(client, engine, seeded, legacy_source=legacy_source)
    monkeypatch.setattr(providers, 'model_json', lambda *_: deepcopy(output))
    page = get_batch(client, headers, identity)['pages'][0]
    assert client.post(f'/api/ocr/pages/{ids[0]}/extract', headers=headers, json={'revision': page['revision']}).status_code == 200
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert len(batch['drafts']) == 1 and not batch['active']
    draft = batch['drafts'][0]
    assert draft['draft_id'] == before['id'] and draft['revision'] > before['revision']
    assert draft['data']['content'] == '教师已修正的题干' and draft['data']['analysis'] == '教师解析'
    assert draft['data']['options'] == before['data']['options'] and draft['data']['answer'] == 'B'
    assert draft['field_origins']['content'] == draft['field_origins']['options'] == 'teacher'
    assert draft['audit'] is None
    assert [(source['page_id'], source['origin']) for source in draft['sources']] == [
        (ids[0], 'extracted'), (ids[1], 'extracted_continuation')]
    assert {source['page_id']: source['revision'] for source in draft['sources']} == {
        source['page_id']: source['revision'] for source in batch['pages']}
    with Session(engine) as db:
        recorded = db.scalar(select(OCRAudit).where(OCRAudit.kind == 'draft_source_migrate'))
        assert recorded.detail['before_sources'] == before['sources']
        assert recorded.detail['after_sources'] == draft['sources']


@pytest.mark.parametrize('conflict,error', [('published', 'published_question_draft_source_conflict'),
                                         ('multiple', 'ambiguous_question_draft_sources')])
def test_moving_published_or_ambiguous_draft_fails_without_creating_or_changing_any_draft(client, engine, seeded, monkeypatch, conflict, error):
    headers, identity, ids, output, before = moved_question(client, engine, seeded, conflict=conflict)
    monkeypatch.setattr(providers, 'model_json', lambda *_: deepcopy(output))
    original = get_batch(client, headers, identity)
    assert client.post(f'/api/ocr/pages/{ids[0]}/extract', headers=headers,
        json={'revision': original['pages'][0]['revision']}).status_code == 200
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert batch['drafts'] == original['drafts']
    assert any(job['state'] == 'failed' and job['error'] == error for job in batch['jobs'])


def test_same_number_in_another_file_is_not_migrated_or_treated_as_duplicate(client, engine, seeded, monkeypatch):
    headers, identity, ids, output, before = moved_question(client, engine, seeded)
    with Session(engine) as db:
        second = db.get(OCRPage, ids[1]); original_file = db.get(OCRFile, second.file_id)
        another = OCRFile(batch_id=identity, position=1, name='separate.png', media_type=original_file.media_type,
            storage_key='other-file-'+original_file.storage_key, sha256=original_file.sha256, size=original_file.size, page_count=1)
        db.add(another); db.flush()
        second.file_id, second.number, second.text = another.file_id, 0, '13.另一文件题目\n【答案】D'
        db.get(OCRQuestionDraft, before['id']).paper_scope = f'{another.file_id}:0'
        original_file.page_count = 1
        first = db.get(OCRPage, ids[0]); first.text += '\nA.甲\nB.乙\nC.丙\nD.丁\n【答案】B'
        db.commit()
    monkeypatch.setattr(providers, 'model_json', lambda *_: deepcopy(output))
    original = get_batch(client, headers, identity)
    assert client.post(f'/api/ocr/pages/{ids[0]}/extract', headers=headers,
        json={'revision': original['pages'][0]['revision']}).status_code == 200
    drain(engine)
    drafts = get_batch(client, headers, identity)['drafts']
    assert len(drafts) == 2
    old = next(draft for draft in drafts if draft['draft_id'] == before['id'])
    new = next(draft for draft in drafts if draft['draft_id'] != before['id'])
    assert old['data']['content'] == before['data']['content']
    assert old['sources'][0]['page_id'] == ids[1] and new['sources'][0]['page_id'] == ids[0]
    assert new['data']['answer'] == 'B'
