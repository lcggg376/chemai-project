"""Deterministic queue and Baidu transport regressions using a temporary database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import threading
from types import SimpleNamespace

import httpx
import pytest
from alembic import command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import make_engine, make_session_factory
from app.models import Question
from app.ocr_models import OCRBatch, OCRImportReceipt, OCRJob, OCRPage, OCRQuestionDraft
from app.services import ocr_pipeline as pipeline, ocr_providers as providers, student_tasks
from conftest import migration_config
from test_auth import login, seeded, settings
from test_ocr import client, drain, get_batch, image_bytes, upload


class Clock:
    origin = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __init__(self):
        self.elapsed = 0

    def advance(self, seconds):
        self.elapsed += seconds
        with providers._BAIDU_GATE.changed:
            providers._BAIDU_GATE.changed.notify_all()

    def utcnow(self):
        return self.origin + timedelta(seconds=self.elapsed)


@pytest.fixture
def clock(monkeypatch, client, tmp_path):
    clock = Clock()
    monkeypatch.setattr(providers, '_BAIDU_GATE', providers._BaiduRequestGate())
    monkeypatch.setattr(providers, 'time', SimpleNamespace(
        monotonic=lambda: clock.elapsed, time=lambda: clock.utcnow().timestamp()))
    monkeypatch.setattr(pipeline, 'utcnow', clock.utcnow)
    monkeypatch.setenv('BAIDU_OCR_API_KEY', 'fixture-key')
    monkeypatch.setenv('BAIDU_OCR_SECRET_KEY', 'fixture-secret')
    monkeypatch.setenv('BAIDU_OCR_REQUESTS_PER_SECOND', '2')
    monkeypatch.setenv('BAIDU_OCR_MAX_IN_FLIGHT', '1')
    monkeypatch.setenv('STUDENT_STORAGE_DIR', str(tmp_path / 'student-private'))
    return clock


def start(client, headers, identity, *, key='start'):
    batch = get_batch(client, headers, identity)
    response = client.post(f'/api/ocr/batches/{identity}/recognize', headers=headers,
        json={'revision': batch['revision'], 'request_key': key})
    assert response.status_code == 200, response.text


def queue_page(client, headers, engine, seeded, purpose):
    created = upload(client, headers, seeded, purpose=purpose)
    assert created.status_code < 300, created.text
    identity = created.json()['batch_id']
    factory = make_session_factory(engine)
    with factory() as db:
        prepare = db.scalar(select(OCRJob).where(OCRJob.batch_id == identity, OCRJob.kind == 'prepare'))
        prepare_id = prepare.job_id
    assert pipeline.process_job(factory, prepare_id)
    start(client, headers, identity)
    with factory() as db:
        document = db.scalar(select(OCRJob).where(OCRJob.batch_id == identity, OCRJob.kind == 'document'))
        document_id = document.job_id
    assert pipeline.process_job(factory, document_id)
    with factory() as db:
        job = db.scalar(select(OCRJob).where(OCRJob.batch_id == identity, OCRJob.kind == 'ocr'))
        return identity, job.job_id


def response(url, data, status=200, **headers):
    return httpx.Response(status, json=data, headers=headers, request=httpx.Request('POST', url))


@pytest.mark.parametrize('limit,seconds', [('http_seconds', 2), ('http_date', 3), ('baidu_json', 1)])
def test_rate_wait_persists_and_claim_does_not_take_writer_early(client, engine, seeded, clock,
                                                                  monkeypatch, limit, seconds):
    headers = login(client)
    identity, job_id = queue_page(client, headers, engine, seeded, 'question_paper')
    sent = []

    def post(url, **kwargs):
        if url.endswith('/token'):
            return response(url, {'access_token': 'fixture', 'expires_in': 3600})
        sent.append(clock.elapsed)
        if len(sent) > 1:
            return response(url, {'results': []})
        if limit == 'baidu_json':
            return response(url, {'error_code': 18})
        delay = str(seconds) if limit == 'http_seconds' else format_datetime(
            clock.utcnow() + timedelta(seconds=seconds), usegmt=True)
        return response(url, {}, 429, **{'Retry-After': delay})

    monkeypatch.setattr(providers.httpx, 'post', post)
    assert pipeline.process_job(make_session_factory(engine), job_id)
    with Session(engine) as db:
        job = db.get(OCRJob, job_id)
        assert job.state == 'pending' and job.error_code == 'baidu_rate_limited'
        assert (job.attempts, job.rate_retries, job.retry_at) == (
            1, 1, clock.utcnow() + timedelta(seconds=seconds))
        batch = db.get(OCRBatch, identity)
        assert list(pipeline.current_recognition_jobs(db, batch).values()) == [job]

    # Reopening the database with a fresh provider gate simulates a restart.
    restarted = make_engine(engine.url)
    monkeypatch.setattr(providers, '_BAIDU_GATE', providers._BaiduRequestGate())
    try:
        factory = make_session_factory(restarted)
        clock.advance(seconds - .1)
        with monkeypatch.context() as patch:
            def unexpected_writer(*_):
                pytest.fail('a delayed job must not acquire a write transaction')

            patch.setattr(pipeline, 'transaction', unexpected_writer)
            assert pipeline.claim(factory, job_id) is None
        clock.advance(.1)
        assert pipeline.process_job(factory, job_id)
        with factory() as db:
            job = db.get(OCRJob, job_id)
            assert (job.attempts, job.state, job.retry_at) == (2, 'succeeded', None)
        assert sent == [0, seconds]
    finally:
        restarted.dispose()


def test_rate_retries_are_bounded_until_teacher_retries(client, engine, seeded, clock, monkeypatch):
    headers = login(client)
    identity, job_id = queue_page(client, headers, engine, seeded, 'question_paper')
    sent = []

    def post(url, **kwargs):
        if url.endswith('/token'):
            return response(url, {'access_token': 'fixture', 'expires_in': 3600})
        sent.append(clock.elapsed)
        return response(url, {'error_code': 18}) if len(sent) <= 4 else response(url, {'results': []})

    monkeypatch.setattr(providers.httpx, 'post', post)
    factory = make_session_factory(engine)
    for delay in (1, 2, 4):
        assert pipeline.process_job(factory, job_id)
        clock.advance(delay)
    assert pipeline.process_job(factory, job_id)
    clock.advance(1)
    assert not pipeline.process_job(factory, job_id)
    assert sent == [0, 1, 3, 7]
    batch = get_batch(client, headers, identity)
    retried = client.post(f'/api/ocr/batches/{identity}/retry', headers=headers,
        json={'revision': batch['revision'], 'request_key': 'manual-after-backoff'})
    assert retried.status_code == 200, retried.text
    assert pipeline.process_job(factory, job_id)
    with factory() as db:
        job = db.get(OCRJob, job_id)
        assert (job.state, job.attempts, job.rate_retries) == ('succeeded', 5, 0)


def test_one_start_continues_after_import_and_only_current_failure_is_retried(
        client, engine, seeded, monkeypatch):
    headers = login(client)
    created = client.post('/api/ocr/batches', headers=headers,
        data={'class_id': seeded['class'], 'purpose': 'question_paper', 'request_key': 'many-paper-pages'},
        files=[('files', (f'{i}.png', image_bytes(), 'image/png')) for i in range(8)])
    assert created.status_code < 300, created.text
    identity = created.json()['batch_id']
    drain(engine)
    with Session(engine) as db:
        batch = db.get(OCRBatch, identity)
        pages = list(db.scalars(select(OCRPage).where(OCRPage.batch_id == identity).order_by(OCRPage.page_id)))
        existing, failing, *waiting = pages
        existing.provider, existing.text, existing.revision = 'fixture', '1. 已识别', 1
        for page in (existing, failing):
            job = pipeline.enqueue(db, batch, 'ocr', f'page:{page.page_id}', {'revision': 0}, page_id=page.page_id)
            job.state, job.error_code = 'failed', 'baidu_rate_limited'
        draft = OCRQuestionDraft(batch_id=identity, label='1', sources=[{'page_id': existing.page_id}])
        db.add(draft)
        db.flush()
        question_id = db.scalar(select(Question.question_id).where(Question.bank_id == seeded['bank']))
        db.add(OCRImportReceipt(draft_id=draft.draft_id, revision=0, bank_id=seeded['bank'],
                                question_id=question_id))
        batch.paper_groups = [[waiting[-1].file_id, waiting[0].file_id]]
        failing_id, waiting_ids = failing.page_id, [page.page_id for page in waiting]
        preview = {page.page_id: page.preview_key for page in pages}
        db.commit()

    calls = []

    def recognize(path):
        calls.append(path.name)
        return {'text': '', 'provider': 'fixture', 'needs_review': True}

    monkeypatch.setattr(providers.BAIDU, 'recognize', recognize)
    start(client, headers, identity)
    start(client, headers, identity)
    drain(engine)
    ordered = [waiting_ids[-1], *waiting_ids[:-1]]
    assert calls == [preview[page_id] for page_id in ordered]
    batch = get_batch(client, headers, identity)
    command = {'revision': batch['revision'], 'request_key': 'retry-paper'}
    assert client.post(f'/api/ocr/batches/{identity}/retry', headers=headers, json=command).status_code == 200
    assert client.post(f'/api/ocr/batches/{identity}/retry', headers=headers, json=command).status_code == 200
    drain(engine)
    assert calls == [preview[page_id] for page_id in [*ordered, failing_id]]
    with Session(engine) as db:
        assert db.scalar(select(OCRImportReceipt).join(OCRQuestionDraft)
            .where(OCRQuestionDraft.batch_id == identity)).question_id == question_id
        assert not pipeline.current_recognition_jobs(db, db.get(OCRBatch, identity))


def test_teacher_and_student_share_one_baidu_send_budget(client, engine, seeded, clock, monkeypatch):
    headers = login(client)
    _, paper_job = queue_page(client, headers, engine, seeded, 'question_paper')
    _, sheet_job = queue_page(client, headers, engine, seeded, 'answer_sheet')
    student = login(client, 'student')
    uploaded = client.post('/api/student/attachments', headers=student,
        files={'file': ('question.png', image_bytes('blue'), 'image/png')})
    assert uploaded.status_code == 202, uploaded.text
    attachment = uploaded.json()['attachment_id']
    student_token = threading.Event()
    paper_sent = threading.Event()
    paper_response = threading.Event()
    sent = []

    def post(url, **kwargs):
        if url.endswith('/token'):
            if threading.current_thread().name.startswith('student-provider'):
                student_token.set()
            return response(url, {'access_token': 'fixture', 'expires_in': 3600})
        sent.append(clock.elapsed)
        if len(sent) == 1:
            paper_sent.set()
            assert paper_response.wait(timeout=4)
        return response(url, {'results': [{'words': {'word': 'H2O'}}]})

    monkeypatch.setattr(providers.httpx, 'post', post)
    factory = make_session_factory(engine)
    with (
        ThreadPoolExecutor(max_workers=1, thread_name_prefix='teacher-provider') as teacher_pool,
        ThreadPoolExecutor(max_workers=1, thread_name_prefix='student-provider') as student_pool,
    ):
        paper = teacher_pool.submit(pipeline.process_job, factory, paper_job)
        try:
            assert paper_sent.wait(timeout=3)
            clock.advance(.5)
            assert providers.baidu_request_delay() > 0
            subject = student_pool.submit(student_tasks.process_one, factory)
            assert student_token.wait(timeout=3)
            assert sent == [0]
        finally:
            paper_response.set()
        assert paper.result(timeout=3)
        assert subject.result(timeout=3)
    clock.advance(.5)
    assert pipeline.process_job(factory, sheet_job)
    assert sent == [0, .5, 1]
    assert client.get(f'/api/student/attachments/{attachment}', headers=student).json()['state'] == 'review'
    with Session(engine) as db:
        assert db.get(OCRJob, sheet_job).state == 'succeeded'


def test_migration_retires_old_pending_paper_extraction_only(client, engine, seeded):
    headers = login(client)
    paper = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    sheet = upload(client, headers, seeded, purpose='answer_sheet').json()['batch_id']
    states = {}
    with Session(engine) as db:
        for batch_id, kind, state in ((paper, 'extract', 'pending'), (paper, 'extract', 'running'),
                                      (paper, 'extract', 'failed'), (paper, 'ocr', 'pending'),
                                      (sheet, 'extract', 'pending')):
            batch = db.get(OCRBatch, batch_id)
            page = db.scalar(select(OCRPage).where(OCRPage.batch_id == batch_id))
            job = pipeline.enqueue(db, batch, kind, f'legacy:{kind}:{state}',
                {'revision': page.revision}, page_id=page.page_id)
            job.state = state
            job.result = {'original': 'preserve'}
            job.token = 'old-lease' if state == 'running' else None
            states[job.job_id] = 'cancelled' if batch_id == paper and kind == 'extract' and state != 'failed' else state
        draft = OCRQuestionDraft(batch_id=paper, label='1', data={'content': '保留旧题'})
        db.add(draft)
        db.flush()
        draft_id = draft.draft_id
        db.commit()
    config = migration_config(str(engine.url))
    engine.dispose()
    command.downgrade(config, '0017')
    command.upgrade(config, '0018')
    with Session(engine) as db:
        for job_id, state in states.items():
            job = db.get(OCRJob, job_id)
            assert job.state == state and job.result == {'original': 'preserve'}
            if state == 'cancelled':
                assert job.token is None and job.error_code == 'paper_extract_requires_request'
        assert db.get(OCRQuestionDraft, draft_id).data == {'content': '保留旧题'}


def test_slow_page_does_not_hold_up_refilling_free_slots(monkeypatch):
    entered = threading.Event()
    filled = threading.Event()
    release = threading.Event()
    lock = threading.Lock()
    calls = []

    def run(_):
        with lock:
            calls.append(None)
            sequence = len(calls)
        if sequence == 1:
            entered.set()
            return release.wait(timeout=5)
        if sequence == pipeline.OCR_WORKERS + 1:
            filled.set()
        return sequence <= pipeline.OCR_WORKERS

    monkeypatch.setattr(pipeline, 'process_job', run)
    worker = pipeline.OCRWorker(None)
    worker.start()
    try:
        assert entered.wait(timeout=2)
        assert filled.wait(timeout=2)
        assert not release.is_set()
    finally:
        release.set()
        worker.stop()
