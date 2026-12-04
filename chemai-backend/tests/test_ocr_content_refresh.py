"""Explicit historical repair uses saved evidence and preserves reviewed work."""
from copy import deepcopy
import io

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import load_principal
from app.models import Question
from app.ocr_document import PROCESSOR_VERSION
from app.ocr_models import (OCRPage, OCRBatch, OCRQuestionDraft, OCREvidence,
                            OCRJob, OCRImportReceipt, OCRAudit)
from app.services import ocr_documents as documents, ocr_providers as providers
from app.services.ocr_common import transaction
from test_auth import seeded, settings, login
from test_ocr import client, drain, get_batch
from test_ocr_auto_visuals import flow_page


def historic(client, engine, seeded, monkeypatch, purpose='question_paper'):
    def forbidden(*args, **kwargs):
        raise AssertionError('Historical repair must not call a provider')
    monkeypatch.setattr(providers.httpx, 'post', forbidden)
    monkeypatch.setattr(providers, 'model_json', forbidden)
    image, document = flow_page()
    output = io.BytesIO(); image.save(output, 'PNG')
    headers = login(client)
    response = client.post('/api/ocr/batches', headers=headers,
        data={'class_id': seeded['class'], 'purpose': purpose, 'request_key': 'historic'},
        files=[('files', ('flow.png', output.getvalue(), 'image/png'))])
    assert response.status_code == 201
    identity = response.json()['batch_id']; drain(engine)
    page_id = get_batch(client, headers, identity)['pages'][0]['page_id']
    raw = {'results': [], 'words_result': [{'words': b['source'], 'location': b['location'], 'type': 'print'}
                           for b in document['blocks']]}
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        normalized = providers.BaiduOCR.normalize(raw, image.size)
        document = normalized['content_document']
        document['blocks'][1]['text'] = '单质$X_{2}$ )氧化物1 氧化物2 酸(或碱)盐'
        page.content_document = document
        page.text = '\n'.join(b['text'] for b in document['blocks'])
        db.add(OCREvidence(page_id=page_id, provider='baidu:doc_analysis',
                          result={'raw': raw, 'size': list(image.size)}))
        data = {'content': '能满足转化关系的是\n'+document['blocks'][1]['text'],
                'options': ['one', 'two', 'three', 'four'], 'answer': 'B',
                'analysis': '已有解析', 'knowledge_points': ['已有知识点']}
        draft = OCRQuestionDraft(batch_id=identity, label='7', data=data,
            sources=[{'page_id': page_id, 'revision': page.revision, 'snippet': page.text}],
            field_origins={'answer': 'teacher', 'knowledge_points': 'teacher'},
            audit={'passed': True}, audit_hash='before')
        db.add(draft); db.commit()
        draft_id = draft.draft_id
    return headers, identity, page_id, draft_id


def test_repair_original_pixels_without_provider_or_teacher_field_loss(client, engine, seeded, monkeypatch):
    headers, identity, page_id, draft_id = historic(client, engine, seeded, monkeypatch)
    before = get_batch(client, headers, identity)
    original = client.get(f'/api/ocr/pages/{page_id}/preview', headers=headers).content
    url = f'/api/ocr/pages/{page_id}/refresh-draft-content'
    revision = before['pages'][0]['revision']
    result = client.post(url, headers=headers, json={'revision': revision})
    assert result.status_code == 200, result.text
    batch = result.json(); draft = batch['drafts'][0]
    assert draft['draft_id'] == draft_id and draft['data']['content'] == '能满足转化关系的是'
    assert draft['data']['options'] == before['drafts'][0]['data']['options']
    assert draft['data']['answer'] == 'B' and draft['data']['knowledge_points'] == ['已有知识点']
    assert draft['data']['analysis'] == '已有解析'
    assert draft['audit'] is None and draft['revision'] == before['drafts'][0]['revision']+1
    visual, = draft['data']['visual_content']['blocks']
    assert client.get('/api/question-assets/'+visual['asset_id'], headers=headers).status_code == 200
    assert client.get(f'/api/ocr/pages/{page_id}/preview', headers=headers).content == original
    assert client.post(url, headers=headers, json={'revision': revision}).status_code == 409
    again = client.post(url, headers=headers, json={'revision': batch['pages'][0]['revision']})
    assert again.status_code == 200
    assert again.json()['drafts'][0]['data'] == draft['data']
    with Session(engine) as db:
        assert len(list(db.scalars(select(OCREvidence).where(OCREvidence.page_id == page_id)))) == 1
        audit = db.scalar(select(OCRAudit).where(OCRAudit.kind == 'content_refresh').order_by(OCRAudit.audit_id))
        assert audit.detail['before_document']['blocks'][1]['text'].startswith('单质$X_{2}$')


@pytest.mark.parametrize('condition', ['teacher_fields', 'teacher_visual_only', 'imported'])
def test_repair_preserves_teacher_content_and_imported_draft(client, engine, seeded, monkeypatch, condition):
    headers, identity, page_id, draft_id = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        draft = db.get(OCRQuestionDraft, draft_id)
        if condition == 'teacher_fields':
            draft.data = {**draft.data, 'content': '教师写的题干', 'visual_content': {'blocks': []}}
            draft.field_origins = {**draft.field_origins, 'content': 'teacher', 'visual_content': 'teacher'}
        elif condition == 'teacher_visual_only':
            draft.data = {**draft.data, 'visual_content': {'blocks': []}}
            draft.field_origins = {**draft.field_origins, 'visual_content': 'teacher'}
        else:
            qid = db.scalar(select(Question.question_id).limit(1))
            db.add(OCRImportReceipt(draft_id=draft_id, revision=draft.revision,
                                   bank_id=seeded['bank'], question_id=qid))
        db.commit()
        data, revision, sources = deepcopy(draft.data), draft.revision, deepcopy(draft.sources)
    current = get_batch(client, headers, identity)
    result = client.post(f'/api/ocr/pages/{page_id}/refresh-draft-content', headers=headers,
                         json={'revision': current['pages'][0]['revision']})
    assert result.status_code == 200, result.text
    after = result.json()['drafts'][0]
    assert after['data'] == data
    if condition == 'imported':
        assert after['revision'] == revision and after['sources'] == sources


@pytest.mark.parametrize('condition,expected', [('other_teacher', 404), ('student', 403),
    ('active', 409), ('text_override', 409), ('answer_sheet', 409), ('cancelled', 409)])
def test_repair_guards_leave_page_and_draft_unchanged(client, engine, seeded, monkeypatch, condition, expected):
    headers, identity, page_id, draft_id = historic(client, engine, seeded, monkeypatch,
        purpose='answer_sheet' if condition == 'answer_sheet' else 'question_paper')
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        if condition == 'active':
            db.add(OCRJob(batch_id=identity, kind='extract', target_key='page:'+str(page_id),
                          input_key='test', generation=0, state='pending', page_id=page_id))
        elif condition == 'text_override':
            page.content_document = {**page.content_document, 'text_override': '老师修正原文'}
        elif condition == 'cancelled':
            db.get(OCRBatch, identity).cancelled = True
        db.commit()
        before_page, before_draft = deepcopy(page.content_document), deepcopy(db.get(OCRQuestionDraft, draft_id).data)
        revision = page.revision
    if condition in ('other_teacher', 'student'):
        headers = login(client, 'teacher2' if condition == 'other_teacher' else 'student')
    result = client.post(f'/api/ocr/pages/{page_id}/refresh-draft-content', headers=headers,
                         json={'revision': revision})
    assert result.status_code == expected, result.text
    with Session(engine) as db:
        assert db.get(OCRPage, page_id).content_document == before_page
        assert db.get(OCRQuestionDraft, draft_id).data == before_draft


def test_legacy_page_manual_text_is_not_overwritten(client, engine, seeded, monkeypatch):
    headers, identity, page_id, _ = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.content_document = None
        revision = page.revision
        db.commit()
    edited = client.patch(f'/api/ocr/pages/{page_id}', headers=headers,
                          json={'revision': revision, 'text': '教师修正过的历史原文'})
    assert edited.status_code == 200, edited.text
    with Session(engine) as db:
        for job in db.scalars(select(OCRJob).where(OCRJob.batch_id == identity, OCRJob.state == 'pending')):
            job.state = 'failed'
        db.commit()
        revision = db.get(OCRPage, page_id).revision
    result = client.post(f'/api/ocr/pages/{page_id}/refresh-draft-content', headers=headers,
                         json={'revision': revision})
    assert result.status_code == 409 and '人工文字修正' in result.json()['detail']
    with Session(engine) as db:
        assert db.get(OCRPage, page_id).text == '教师修正过的历史原文'


def test_multi_page_visual_refresh_records_each_adopted_source_version(client, engine, seeded, monkeypatch):
    from app.services.ocr_layout import suggest
    from app.services.ocr_media import private_path
    headers, identity, page_id, draft_id = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        other = OCRPage(batch_id=identity, file_id=page.file_id, number=page.number+1,
            preview_key=page.preview_key, geometry=page.geometry, text='另一页最新原文', revision=4,
            content_document=suggest(private_path(page.preview_key), page.content_document))
        db.add(other); db.flush()
        other_id = other.page_id
        draft = db.get(OCRQuestionDraft, draft_id)
        draft.sources = draft.sources+[{'page_id': other_id, 'revision': 1, 'snippet': '旧原文'}]
        db.commit()
        revision = page.revision
    result = client.post(f'/api/ocr/pages/{page_id}/refresh-draft-content', headers=headers,
                         json={'revision': revision})
    assert result.status_code == 200, result.text
    draft = result.json()['drafts'][0]
    assert len(draft['data']['visual_content']['blocks']) == 2
    source = next(s for s in draft['sources'] if s['page_id'] == other_id)
    assert source['revision'] == 4 and source['snippet'] == '另一页最新原文'


def historical_projection(db, page_id):
    page = db.get(OCRPage, page_id)
    page.content_document = {**page.content_document, 'processor_version': '1'}
    db.commit()
    return page


def test_stale_projection_rebuilds_saved_evidence_without_rewriting_drafts(client, engine, seeded, monkeypatch):
    _, identity, page_id, draft_id = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        page = historical_projection(db, page_id)
        batch = db.get(OCRBatch, identity)
        draft = db.get(OCRQuestionDraft, draft_id)
        revision = page.revision
        original_draft = deepcopy(draft.data), deepcopy(draft.sources), draft.revision
        original_evidence = db.scalar(select(OCREvidence).where(OCREvidence.page_id == page_id))
        assert documents.stale_paper_evidence_ids(db, batch) == (page_id,)
        updates = documents.build_paper_evidence_updates(db, load_principal(db, batch.account_id), batch)
        assert page.revision == revision and page.content_document['processor_version'] == '1'
        assert updates[page_id]['document']['processor_version'] == PROCESSOR_VERSION
        assert updates[page_id]['document']['evidence_id'] == original_evidence.evidence_id
        assert updates[page_id]['document']['regions'][0]['kind'] == 'image'
        db.rollback()
        with transaction(db):
            assert documents.apply_paper_evidence_updates(db, batch, updates) == (page_id,)
        assert page.revision == revision + 1 and page.content_document['processor_version'] == PROCESSOR_VERSION
        assert (draft.data, draft.sources, draft.revision) == original_draft
        assert documents.stale_paper_evidence_ids(db, batch) == ()
        assert len(list(db.scalars(select(OCREvidence).where(OCREvidence.page_id == page_id)))) == 1


@pytest.mark.parametrize('change', ['revision', 'pending', 'failed', 'text_override', 'legacy_text'])
def test_stale_projection_does_not_override_current_page_or_legacy_edit(client, engine, seeded, monkeypatch, change):
    headers, identity, page_id, _ = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        page = historical_projection(db, page_id)
        batch = db.get(OCRBatch, identity)
        updates = documents.build_paper_evidence_updates(db, load_principal(db, batch.account_id), batch)
        revision = page.revision
        if change == 'legacy_text':
            page.content_document = None
        elif change == 'revision':
            page.revision += 1
        elif change == 'text_override':
            page.content_document = {**page.content_document, 'text_override': '原文校对'}
        else:
            db.add(OCRJob(batch_id=identity, kind='ocr', target_key=f'page:{page_id}', input_key='new-recognition',
                          generation=batch.generation, state=change, page_id=page_id, payload={'revision': revision}))
        db.commit()
    if change == 'legacy_text':
        edited = client.patch(f'/api/ocr/pages/{page_id}', headers=headers, json={'revision': revision, 'text': '原文校对'})
        assert edited.status_code == 200, edited.text
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        batch = db.get(OCRBatch, identity)
        original = deepcopy(page.content_document), page.text, page.revision
        if change in ('text_override', 'legacy_text'):
            assert documents.stale_paper_evidence_ids(db, batch) == ()
        with transaction(db):
            assert documents.apply_paper_evidence_updates(db, batch, updates) == ()
        assert (page.content_document, page.text, page.revision) == original


def test_stale_projection_skips_malformed_provider_blocks(client, engine, seeded, monkeypatch):
    _, identity, page_id, _ = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        page = historical_projection(db, page_id)
        original = deepcopy(page.content_document), page.revision
        db.add(OCREvidence(page_id=page_id, provider='baidu:doc_analysis',
                           result={'raw': {'results': [None]}, 'size': page.geometry['size']}))
        db.commit()
        batch = db.get(OCRBatch, identity)
        assert documents.build_paper_evidence_updates(db, load_principal(db, batch.account_id), batch) == {}
        assert (page.content_document, page.revision) == original
