"""Teacher-facing OCR import regression paths using isolated evidence."""
import secrets
from types import SimpleNamespace
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.ocr_models import OCRBatch, OCRPage
from app.services import ocr_pipeline as pipeline, ocr_providers as providers
from app.services.ocr_metadata import source_sections
from test_auth import login, seeded, settings
from test_ocr import client, drain, get_batch, image_bytes, upload


def test_numbered_front_matter_and_source_save_do_not_start_extraction(client, engine, seeded, monkeypatch):
    headers = login(client)
    batch_id = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    calls = []

    def extract(_prompt, payload):
        calls.append(payload)
        return {'questions': [{'label': '1', 'data': {
            'content': '水的化学式是什么？', 'question_type': 'choice',
            'options': ['H2', 'H2O', 'O2', 'CO2'], 'knowledge_points': ['化学式']}}]}

    monkeypatch.setattr(providers, 'model_json', extract)
    text = '注意事项\n1. 答题前请填写姓名\n2. 作答请使用答题卡\n一、选择题\n1. 水的化学式是什么？\nA. H2\nB. H2O\nC. O2\nD. CO2\n【答案】B'
    with Session(engine) as db:
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == batch_id))
        pipeline.accept_ocr(db, db.get(OCRBatch, batch_id), page,
                            {'text': text, 'provider': 'test', 'needs_review': True})
        db.commit()
    drain(engine)
    before = get_batch(client, headers, batch_id)
    assert not calls and not before['drafts']
    page = before['pages'][0]
    saved = client.patch(f"/api/ocr/pages/{page['page_id']}", headers=headers,
                         json={'revision': page['revision'], 'text': text.replace('请填写姓名', '请填写考号')})
    assert saved.status_code == 200, saved.text
    drain(engine)
    assert not calls
    current = get_batch(client, headers, batch_id)
    response = client.post(f'/api/ocr/batches/{batch_id}/extract', headers=headers,
                           json={'revision': current['revision'], 'request_key': 'explicit-extraction'})
    assert response.status_code == 200, response.text
    drain(engine)
    result = get_batch(client, headers, batch_id)
    assert [draft['label'] for draft in result['drafts']] == ['1']
    assert result['drafts'][0]['data']['answer'] == 'B'
    assert len(calls) == 1 and '答题前' not in calls[0]['text']


def upload_parts(client, headers, seeded, engine, texts):
    response = client.post('/api/ocr/batches', headers=headers,
        data={'class_id': seeded['class'], 'purpose': 'question_paper', 'request_key': 'parts'},
        files=[('files', (f'paper-{index}.png', image_bytes(color), 'image/png'))
               for index, color in enumerate(('red', 'green', 'blue')[:len(texts)])])
    assert response.status_code == 201, response.text
    batch_id = response.json()['batch_id']
    drain(engine)
    with Session(engine) as db:
        db_pages = list(db.scalars(select(OCRPage).where(OCRPage.batch_id == batch_id).order_by(OCRPage.file_id)))
        for page, text in zip(db_pages, texts):
            if text:
                record_ocr(db, batch_id, page, text)
        db.commit()
    return get_batch(client, headers, batch_id)


def record_ocr(db, batch_id, page, text):
    pipeline.accept_ocr(db, db.get(OCRBatch, batch_id), page, {'text': text, 'provider': 'test', 'needs_review': True})


def extract_fixture(_prompt, payload):
    return {'questions': [{'label': label, 'data': {
        'content': f'来源中的题目 {label}', 'question_type': 'choice',
        'options': ['H2', 'H2O', 'O2', 'CO2'], 'knowledge_points': ['化学式']}}
        for label in payload['owned_labels']]}


def request_extraction(client, headers, engine, batch):
    batch_id = batch['batch_id']
    response = client.post(f'/api/ocr/batches/{batch_id}/extract', headers=headers,
        json={'revision': batch['revision'], 'request_key': secrets.token_hex(8)})
    assert response.status_code == 200, response.text
    drain(engine)
    return get_batch(client, headers, batch_id)


def import_draft(client, headers, batch, draft, bank_id):
    result = client.post(f"/api/ocr/drafts/{draft['draft_id']}/audit", headers=headers,
                         json={'revision': draft['revision']})
    assert result.status_code == 200, result.text
    response = client.post(f"/api/ocr/batches/{batch['batch_id']}/import", headers=headers,
        json={'revision': batch['revision'], 'request_key': secrets.token_hex(8), 'drafts': [{
            'draft_id': draft['draft_id'], 'revision': draft['revision'], 'bank_id': bank_id,
            'confirm_review': True}]})
    assert response.status_code == 200, response.text
    return response.json()


CHOICES = '\nA. H2\nB. H2O\nC. O2\nD. CO2\n【答案】B'


def test_partial_import_then_continuation_uses_actual_page_and_retains_receipt(client, engine, seeded, monkeypatch):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    batch = upload_parts(client, headers, seeded, engine, ['1. 第一道完整题' + CHOICES + '\n2. 跨页题', None])
    batch_id = batch['batch_id']
    file_ids = [file['file_id'] for file in batch['files']]
    grouped = client.post(f'/api/ocr/batches/{batch_id}/paper-groups', headers=headers,
                          json={'revision': batch['revision'], 'groups': [file_ids]})
    assert grouped.status_code == 200, grouped.text
    batch = request_extraction(client, headers, engine, grouped.json())
    assert [draft['label'] for draft in batch['drafts']] == ['1']
    assert batch['progress']['pending_questions'][0]['label'] == '2'
    compact = client.get(f'/api/ocr/batches/{batch_id}?view=progress', headers=headers).json()
    assert {'jobs', 'pages', 'drafts'}.isdisjoint(compact)
    assert 'text' not in compact['progress']['pages'][0]
    draft = batch['drafts'][0]
    saved = import_draft(client, headers, batch, draft, seeded['bank'])
    assert saved['saved'] == 1, saved
    first_page, second_page = [page['page_id'] for page in batch['pages']]
    with Session(engine) as db:
        record_ocr(db, batch_id, db.get(OCRPage, second_page), CHOICES.strip())
        db.commit()
    current = request_extraction(client, headers, engine, get_batch(client, headers, batch_id))
    assert [d['label'] for d in current['drafts']] == ['1', '2']
    assert current['drafts'][0]['draft_id'] == draft['draft_id']
    assert current['drafts'][0]['imports'][0]['question_id'] == saved['items'][0]['question_id']
    assert [source['page_id'] for source in current['drafts'][1]['sources']] == [first_page, second_page]


def test_independent_papers_can_both_import_question_one(client, engine, seeded, monkeypatch):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    batch = upload_parts(client, headers, seeded, engine, ['1. 第一份题' + CHOICES, '1. 第二份题' + CHOICES])
    batch = request_extraction(client, headers, engine, batch)
    assert [draft['label'] for draft in batch['drafts']] == ['1', '1']
    for draft in batch['drafts']:
        current = get_batch(client, headers, batch['batch_id'])
        saved = import_draft(client, headers, current, draft, seeded['bank'])
        assert saved['saved'] == 1, saved


def test_unheaded_exam_exits_numbered_instructions_on_question_evidence():
    text = '注意事项：请认真阅读\n1.答题前请填写姓名\n2.请在答题卡作答\n1.水的化学式是什么' + CHOICES
    page = SimpleNamespace(page_id=1, file_id=1, number=0, revision=0, text=text)
    section, = source_sections([page]).values()
    assert section['label'] == '1' and section['start'] == 3
    assert not section['ambiguous'] and section['end'] is not None


def test_unnumbered_image_progress_reports_extraction_failure_and_allows_retry(client, engine, seeded, monkeypatch):
    headers = login(client)
    batch = upload_parts(client, headers, seeded, engine, ['水的化学式是什么？' + CHOICES])
    assert batch['progress']['can_extract']
    monkeypatch.setattr(providers, 'model_json', lambda *_: {'questions': []})
    batch = request_extraction(client, headers, engine, batch)
    progress = batch['progress']
    assert progress['can_extract'] and progress['question_counts']['failed'] == 1
    assert progress['pending_questions'] == [{'label': '', 'page_id': batch['pages'][0]['page_id'],
                                               'reason': 'incomplete_extracted_questions'}]


def test_reordering_parts_invalidates_only_draft_that_uses_changed_boundary(client, engine, seeded, monkeypatch):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    batch = upload_parts(client, headers, seeded, engine,
                         ['1. 第一卷跨页题' + CHOICES, '解析：同卷续文', '1. 另一份独立试卷题' + CHOICES])
    batch_id = batch['batch_id']
    first, continuation, _ = [file['file_id'] for file in batch['files']]
    path = f'/api/ocr/batches/{batch_id}/paper-groups'
    response = client.post(path, headers=headers, json={'revision': batch['revision'], 'groups': [[first, continuation]]})
    assert response.status_code == 200, response.text
    batch = request_extraction(client, headers, engine, response.json())
    changed, retained = batch['drafts']
    for draft in (changed, retained):
        result = client.post(f"/api/ocr/drafts/{draft['draft_id']}/audit", headers=headers,
                             json={'revision': draft['revision']})
        assert result.status_code == 200, result.text
    reordered = client.post(path, headers=headers, json={'revision': batch['revision'], 'groups': [[continuation, first]]})
    assert reordered.status_code == 200, reordered.text
    current = reordered.json()
    assert [(p['page_id'], p['revision']) for p in current['pages']] == [(p['page_id'], p['revision']) for p in batch['pages']]
    updated = {draft['draft_id']: draft for draft in current['drafts']}
    assert updated[changed['draft_id']]['revision'] > changed['revision']
    assert updated[retained['draft_id']]['revision'] == retained['revision']
    pre_review = client.post(f"/api/ocr/drafts/{changed['draft_id']}/audit", headers=headers,
        json={'revision': updated[changed['draft_id']]['revision']})
    assert pre_review.status_code == 409 and '边界' in pre_review.json()['detail']
    response = client.post(f'/api/ocr/batches/{batch_id}/import', headers=headers,
        json={'revision': current['revision'], 'request_key': 'reorder-partial', 'drafts': [
            {'draft_id': draft['draft_id'], 'revision': draft['revision'], 'bank_id': seeded['bank'], 'confirm_review': True}
            for draft in (changed, retained)]})
    assert response.status_code == 200 and response.json()['saved'] == 1, response.text
    assert [item['status'] for item in response.json()['items']] == ['failed', 'saved']


def test_section_heading_stays_bound_to_edited_draft_after_front_matter_insert(client, engine, seeded, monkeypatch):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    text = '一、选择题\n1. 题目' + CHOICES
    batch = upload_parts(client, headers, seeded, engine, [text])
    batch = request_extraction(client, headers, engine, batch)
    draft, = batch['drafts']
    page, = batch['pages']
    edited = client.patch(f"/api/ocr/drafts/{draft['draft_id']}", headers=headers, json={
        'revision': draft['revision'], 'label': draft['label'], 'source_page_ids': [page['page_id']],
        'data': {**draft['data'], 'analysis': '教师保留的解析'}})
    assert edited.status_code == 200, edited.text
    source = client.patch(f"/api/ocr/pages/{page['page_id']}", headers=headers,
                         json={'revision': page['revision'], 'text': '化学试卷\n' + text})
    assert source.status_code == 200, source.text
    batch = request_extraction(client, headers, engine, source.json())
    after, = batch['drafts']
    assert after['draft_id'] == draft['draft_id'] and after['data']['analysis'] == '教师保留的解析'


def test_replacing_a_pending_cross_page_task_keeps_its_unaffected_question(client, engine, seeded, monkeypatch):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    batch = upload_parts(client, headers, seeded, engine,
                         ['1. 完整题' + CHOICES + '\n2. 跨页题', CHOICES.strip(), '3. 独立题' + CHOICES])
    batch_id = batch['batch_id']
    endpoint = f'/api/ocr/batches/{batch_id}'
    files = [file['file_id'] for file in batch['files']]
    grouped = client.post(endpoint + '/paper-groups', headers=headers,
                          json={'revision': batch['revision'], 'groups': [files]}).json()
    response = client.post(endpoint + '/extract', headers=headers,
                           json={'revision': grouped['revision'], 'request_key': 'before-edit'})
    assert response.status_code == 200, response.text
    first, continuation, _ = response.json()['pages']
    saved = client.patch(f"/api/ocr/pages/{continuation['page_id']}", headers=headers,
        json={'revision': continuation['revision'], 'text': CHOICES.strip().replace('CO2', 'N2')})
    assert saved.status_code == 200, saved.text
    assert saved.json()['progress']['question_counts']['ready'] == 2
    active = request_extraction(client, headers, engine, saved.json())
    assert [draft['label'] for draft in active['drafts']] == ['1', '2', '3']
    assert len([job for job in active['jobs'] if job['kind'] == 'extract'
                and job['page_id'] == first['page_id'] and job['state'] == 'succeeded']) == 1


def test_published_question_stays_out_of_queue_and_ready_count_after_page_edit(client, engine, seeded, monkeypatch):
    headers = login(client)
    calls = []

    def extract(prompt, payload):
        calls.append(payload['owned_labels'])
        return extract_fixture(prompt, payload)

    monkeypatch.setattr(providers, 'model_json', extract)
    text = '1. 第一道完整题' + CHOICES + '\n2. 第二道完整题' + CHOICES
    batch = request_extraction(client, headers, engine, upload_parts(client, headers, seeded, engine, [text]))
    first, _ = batch['drafts']
    receipt = import_draft(client, headers, batch, first, seeded['bank'])['items'][0]['question_id']
    batch = get_batch(client, headers, batch['batch_id'])
    page, = batch['pages']
    edited = client.patch(f"/api/ocr/pages/{page['page_id']}", headers=headers,
                         json={'revision': page['revision'], 'text': text.replace('第二道完整题', '第二道修正题')})
    assert edited.status_code == 200, edited.text
    batch = request_extraction(client, headers, engine, edited.json())
    assert calls == [['1', '2'], ['2']]
    frozen, second = batch['drafts']
    assert frozen['imports'][0]['question_id'] == receipt
    assert import_draft(client, headers, batch, second, seeded['bank'])['saved'] == 1
    complete = get_batch(client, headers, batch['batch_id'])
    assert complete['status'] == 'complete' and not complete['progress']['can_extract']


def test_recognized_unnumbered_paper_keeps_batch_open_after_other_paper_import(client, engine, seeded, monkeypatch):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    batch = upload_parts(client, headers, seeded, engine, ['1. 正式题' + CHOICES, None])
    batch = request_extraction(client, headers, engine, batch)
    draft, = batch['drafts']
    assert import_draft(client, headers, batch, draft, seeded['bank'])['saved'] == 1
    second_page = batch['pages'][1]['page_id']
    with Session(engine) as db:
        record_ocr(db, batch['batch_id'], db.get(OCRPage, second_page), '水的化学式是什么？' + CHOICES)
        db.commit()
    progress = client.get(f"/api/ocr/batches/{batch['batch_id']}?view=progress", headers=headers).json()
    assert progress['status'] == 'partial' and progress['progress']['can_extract']
    assert progress['progress']['question_counts']['ready'] == 1


def test_paper_job_version_check_uses_text_projection(client, engine, seeded):
    headers = login(client)
    batch = upload_parts(client, headers, seeded, engine, ['1. 正式题' + CHOICES, '2. 另一道题' + CHOICES])
    queries = []

    def record_queries(_conn, _cursor, statement, _params, _context, _many):
        queries.append(statement)

    event.listen(engine, 'before_cursor_execute', record_queries)
    try:
        with Session(engine) as db:
            current = db.get(OCRBatch, batch['batch_id'])
            job, _ = pipeline.enqueue_paper_extractions(db, current)
            assert pipeline.current(db, job, current)
    finally:
        event.remove(engine, 'before_cursor_execute', record_queries)
    page_reads = [sql for sql in queries if 'FROM ocr_pages' in sql]
    assert page_reads and all('content_document' not in sql and 'geometry' not in sql for sql in page_reads)
