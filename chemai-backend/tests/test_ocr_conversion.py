"""Explicit paper conversion preserves evidence and cannot reinterpret student work."""
from copy import deepcopy

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TeacherClassSubject
from app.ocr_models import OCRAudit, OCRBatch, OCREvidence, OCRFile, OCRJob, OCRPage
from app.services import ocr_pipeline as pipeline, ocr_providers as providers
from test_auth import seeded, settings, login
from test_ocr import client, upload, drain, get_batch, ready_sheet, publish_body


def prepared_material(client, headers, engine, seeded, **kwargs):
    response = upload(client, headers, seeded, **kwargs)
    assert response.status_code == 201, response.text
    identity = response.json()['batch_id']
    drain(engine)
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == identity))
        page.text = '1. 水的化学式是什么？\nA.H2\nB.H2O\nC.O2\nD.CO2'
        page.extracted = {'student_name': '', 'student_number': '', 'multiple_students': False,
                          'answers': [], 'questions': [{'label': '1', 'data': {'content': '原始题干'}}]}
        db.add(OCREvidence(page_id=page.page_id, provider='test', result={'text': page.text}))
        old = pipeline.enqueue(db, batch, 'extract', f'page:{page.page_id}',
                               {'revision': page.revision}, page_id=page.page_id)
        old.state, old.result = 'succeeded', {'output': deepcopy(page.extracted)}
        db.commit()
    return get_batch(client, headers, identity)


def convert(client, headers, batch, **overrides):
    return client.post(f"/api/ocr/batches/{batch['batch_id']}/convert-to-question-paper", headers=headers,
                       json={'revision': batch['revision'], 'request_key': 'paper-conversion', **overrides})


def test_conversion_preserves_sources_reextracts_and_retries_idempotently(client, engine, seeded, monkeypatch):
    headers = login(client)
    original = prepared_material(client, headers, engine, seeded)
    with Session(engine) as db:
        file = db.scalar(select(OCRFile).where(OCRFile.batch_id == original['batch_id']))
        file_identity = (file.file_id, file.storage_key, file.sha256)
    response = convert(client, headers, original)
    assert response.status_code == 200, response.text
    batch = response.json()
    assert batch['purpose'] == 'question_paper' and batch['active']
    assert batch['batch_id'] == original['batch_id'] and batch['pages'] == original['pages']
    assert len(batch['jobs']) == len(original['jobs']) + 1
    assert not batch['drafts'] and not batch['sheets']
    assert convert(client, headers, original).json() == batch
    assert convert(client, headers, batch).status_code == 409  # key reused with different input
    assert convert(client, headers, batch, request_key='second-conversion').status_code == 409
    assert client.get('/api/ocr/batches?purpose=answer_sheet', headers=headers).json()['total'] == 0
    assert client.get('/api/ocr/batches?purpose=question_paper', headers=headers).json()['total'] == 1

    calls = []
    def extract(_prompt, payload):
        calls.append(payload)
        return {'answers': [], 'questions': [{'label': '1', 'data': {
            'content': '水的化学式是什么？', 'options': ['H2', 'H2O', 'O2', 'CO2'],
            'answer': 'B'}}]}
    monkeypatch.setattr(providers, 'model_json', extract)
    drain(engine)
    finished = get_batch(client, headers, batch['batch_id'])
    assert len(calls) == 1 and calls[0]['purpose'] == 'question_paper'
    assert calls[0]['text'] == original['pages'][0]['text']
    assert len(finished['drafts']) == 1
    # The existing extraction policy must still reject a model-inferred answer.
    assert finished['drafts'][0]['data']['answer'] == ''
    assert convert(client, headers, original).status_code == 200
    with Session(engine) as db:
        row = db.get(OCRBatch, batch['batch_id'])
        assert row.generation == 1
        file = db.get(OCRFile, file_identity[0])
        assert (file.file_id, file.storage_key, file.sha256) == file_identity
        audit = db.scalar(select(OCRAudit).where(OCRAudit.kind == 'purpose_convert'))
        assert audit.detail['pages'][0]['extracted'] == original['pages'][0]['extracted']
        assert db.query(OCREvidence).count() == 1
        jobs = db.scalars(select(OCRJob).where(OCRJob.kind == 'extract').order_by(OCRJob.job_id)).all()
        assert len(jobs) == 2 and jobs[0].result['output'] == original['pages'][0]['extracted']


@pytest.mark.parametrize('state', ['pending', 'running'])
def test_conversion_rejects_active_jobs_without_changing_material(client, engine, seeded, state):
    headers = login(client)
    batch = prepared_material(client, headers, engine, seeded)
    with Session(engine) as db:
        job = db.scalar(select(OCRJob).where(OCRJob.batch_id == batch['batch_id'], OCRJob.kind == 'extract'))
        job.state = state
        db.commit()
    before = get_batch(client, headers, batch['batch_id'])
    assert convert(client, headers, before).status_code == 409
    assert get_batch(client, headers, batch['batch_id']) == before


def test_conversion_requires_current_revision_and_authorized_current_teacher(client, engine, seeded):
    headers = login(client)
    batch = prepared_material(client, headers, engine, seeded)
    assert convert(client, headers, batch, revision=batch['revision'] + 1).status_code == 409
    for role, status in [('student', 403), ('teacher2', 404), ('colleague', 404)]:
        assert convert(client, login(client, role), batch).status_code == status
    with Session(engine) as db:
        link = db.scalar(select(TeacherClassSubject).where(TeacherClassSubject.teacher_id == seeded['teacher_id']))
        db.delete(link)
        db.commit()
    assert convert(client, headers, batch).status_code == 404
    with Session(engine) as db:
        assert db.get(OCRBatch, batch['batch_id']).purpose == 'answer_sheet'
        assert db.query(OCRAudit).filter_by(kind='purpose_convert').count() == 0


def test_conversion_keeps_failed_history_without_retrying_or_misreporting_old_generation(client, engine, seeded, monkeypatch):
    headers = login(client)
    batch = prepared_material(client, headers, engine, seeded)
    with Session(engine) as db:
        job = db.scalar(select(OCRJob).where(OCRJob.batch_id == batch['batch_id'], OCRJob.kind == 'extract'))
        job.state, job.error_code = 'failed', 'old_extraction_failure'
        old_job_id = job.job_id
        db.commit()
    assert convert(client, headers, batch).status_code == 200
    monkeypatch.setattr(providers, 'model_json', lambda *_: {'answers': [], 'questions': [
        {'label': '1', 'data': {'content': '水的化学式是什么？', 'options': ['H2', 'H2O', 'O2', 'CO2']}}]})
    drain(engine)
    current = get_batch(client, headers, batch['batch_id'])
    assert current['status'] == 'needs_review' and not current['active']
    retried = client.post(f"/api/ocr/batches/{batch['batch_id']}/retry", headers=headers,
                         json={'revision': current['revision'], 'request_key': 'retry-converted'})
    assert retried.status_code == 200 and not retried.json()['active']
    with Session(engine) as db:
        old = db.get(OCRJob, old_job_id)
        assert old.state == 'failed' and old.error_code == 'old_extraction_failure'
        assert db.query(OCRJob).filter_by(kind='extract').count() == 2


@pytest.mark.parametrize('published', [False, True])
def test_conversion_rejects_grouped_or_published_student_work(client, engine, seeded, published):
    headers = login(client)
    batch = ready_sheet(client, headers, engine, seeded)
    if published:
        response = client.post(f"/api/ocr/batches/{batch['batch_id']}/publish", headers=headers, json=publish_body(batch))
        assert response.status_code == 200
        batch = get_batch(client, headers, batch['batch_id'])
    assert convert(client, headers, batch).status_code == 409
    assert get_batch(client, headers, batch['batch_id']) == batch


@pytest.mark.parametrize('answer_page', [0, 1], ids=['same_page', 'another_page'])
def test_conversion_rejects_ungrouped_student_answers_on_any_page(client, engine, seeded, answer_page):
    headers = login(client)
    batch = prepared_material(client, headers, engine, seeded)
    with Session(engine) as db:
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == batch['batch_id']))
        if answer_page:
            # Keep the first page as questions with no answers. The second page
            # has recognised student work that has not yet been grouped.
            db.get(OCRFile, page.file_id).page_count = 2
            page = OCRPage(batch_id=page.batch_id, file_id=page.file_id, number=1,
                           preview_key=page.preview_key, text='2. 学生作答：H2O')
            db.add(page)
        page.extracted = {**(page.extracted or {}), 'answers': [{'label': '2', 'answer': ' H2O '}]}
        db.commit()
    before = get_batch(client, headers, batch['batch_id'])
    assert not before['sheets']
    if answer_page:
        assert before['pages'][0]['extracted']['questions'] and not before['pages'][0]['extracted']['answers']
    response = convert(client, headers, before)
    assert response.status_code == 409
    assert '已识别到学生作答' in response.json()['detail']
    assert get_batch(client, headers, batch['batch_id']) == before
    with Session(engine) as db:
        assert db.query(OCRAudit).filter_by(kind='purpose_convert').count() == 0


@pytest.mark.parametrize('answers', [[], [{'label': '1', 'answer': ' \n '}]], ids=['no_answers', 'whitespace_only'])
def test_conversion_does_not_treat_identity_metadata_as_student_answers(client, engine, seeded, answers):
    headers = login(client)
    batch = prepared_material(client, headers, engine, seeded)
    with Session(engine) as db:
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == batch['batch_id']))
        page.extracted = {**page.extracted, 'student_name': '试卷作者', 'student_number': '试卷编号', 'answers': answers}
        db.commit()
    assert convert(client, headers, batch).status_code == 200


@pytest.mark.parametrize('unavailable', ['no_text', 'no_preview', 'cancelled', 'deleted', 'question_paper'])
def test_conversion_rejects_unavailable_or_non_answer_sheet_batches(client, engine, seeded, unavailable):
    headers = login(client)
    batch = prepared_material(client, headers, engine, seeded)
    with Session(engine) as db:
        row = db.get(OCRBatch, batch['batch_id'])
        page = db.scalar(select(OCRPage).where(OCRPage.batch_id == row.batch_id))
        if unavailable == 'no_text':
            page.text = ''
        elif unavailable == 'no_preview':
            page.preview_key = None
        elif unavailable == 'cancelled':
            row.cancelled = True
        elif unavailable == 'deleted':
            row.session_state = 'DELETED'
        else:
            row.purpose = 'question_paper'
        db.commit()
    assert convert(client, headers, batch).status_code == (404 if unavailable == 'deleted' else 409)
    with Session(engine) as db:
        assert db.query(OCRAudit).filter_by(kind='purpose_convert').count() == 0
