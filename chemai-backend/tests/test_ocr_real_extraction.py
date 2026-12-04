"""Minimal regressions derived from actual DeepSeek extraction responses."""
from types import SimpleNamespace
import pytest
from sqlalchemy.orm import Session
from app.database import make_session_factory
from app.ocr_models import OCRBatch, OCRPage, OCRJob, OCRQuestionDraft
from app.services import ocr_pipeline as pipeline, ocr_providers as providers
from test_ocr import client, upload, drain, get_batch
from test_auth import seeded, settings, login


def test_nullable_metadata_and_bracketed_reference_answers_form_reviewable_drafts(client, engine, seeded):
    headers=login(client)
    identity=upload(client,headers,seeded,purpose='question_paper').json()['batch_id'];drain(engine)
    page_id=get_batch(client,headers,identity)['pages'][0]['page_id']
    questions=[{'label':'7','data':{'content':'7.下列说法正确的是','question_type':'choice',
        'options':['A.甲','B.乙','C.丙','D.丁'],'answer':'B','analysis':None,
        'difficulty':'','knowledge_points':None}},
        {'label':'8','data':{'content':'8.下列陈述正确的是','question_type':'choice',
        'options':['甲','乙','丙','丁'],'answer':None,'analysis':None,
        'difficulty':None,'knowledge_points':[]}}]
    with Session(engine) as db:
        page=db.get(OCRPage,page_id);page.text='7.下列说法正确的是\n【答案】 B\n8.下列陈述正确的是'
        pipeline.save_result(db,SimpleNamespace(kind='extract',page_id=page_id),db.get(OCRBatch,identity),{'questions':questions})
        db.commit()
        drafts=db.query(OCRQuestionDraft).filter_by(batch_id=identity).order_by(OCRQuestionDraft.label).all()
        assert len(drafts)==2
        assert drafts[0].data['difficulty']=='medium'
        assert drafts[0].data['options']==['甲','乙','丙','丁']
        assert drafts[0].data['answer']=='B'
        assert drafts[1].data['answer']=='' and drafts[1].data['analysis']==''
        assert all(d.data['knowledge_points']==[] and d.audit is None for d in drafts)


def test_continuation_formula_is_not_required_in_a_different_question():
    document={'blocks':[{'id':'continuation','text':'【详解】与$SO_{2}$反应无因果关系'},
        {'id':'q9','text':'9.元素第一电离能与原子序数的关系'}],
        'formulas':[{'id':'f','line_id':'continuation','status':'recovered','latex':'SO_{2}'}]}
    notes=pipeline.validate_extracted_formulas([{'label':'9','data':{'content':'元素第一电离能与原子序数的关系'}}],document)
    assert notes and '续文' in notes[0]


def test_real_loss_inside_its_numbered_question_is_still_rejected():
    document={'blocks':[{'id':'q7','text':'7.反应说明'}, {'id':'formula','text':'生成$O_{2}$'}],
        'formulas':[{'id':'f','line_id':'formula','status':'recovered','latex':'O_{2}'}]}
    with pytest.raises(providers.ProviderError,match='extracted_formula_missing'):
        pipeline.validate_extracted_formulas([{'label':'7','data':{'content':'生成氧气'}}],document)


def test_rejected_fields_keep_private_diagnostics_and_roll_back_all_drafts(client, engine, seeded, monkeypatch):
    assert_rejected_fields_are_private(client, engine, seeded, monkeypatch, legacy_job=False)


def test_legacy_extraction_replacement_keeps_private_diagnostics_and_atomic_rollback(client, engine, seeded, monkeypatch):
    assert_rejected_fields_are_private(client, engine, seeded, monkeypatch, legacy_job=True)


def assert_rejected_fields_are_private(client, engine, seeded, monkeypatch, *, legacy_job):
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    page_id = get_batch(client, headers, identity)['pages'][0]['page_id']
    result = {'questions': [
        {'label': '1', 'data': {'content': '有效题干', 'question_type': 'choice',
            'options': ['甲', '乙', '丙', '丁'], 'difficulty': 'medium'}},
        {'label': '2', 'data': {'content': '另一题干', 'question_type': 'choice',
            'options': ['甲', '乙', '丙', '丁'], 'difficulty': '未知'}}]}
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.text = '1.有效题干\n2.另一题干'
        batch = db.get(OCRBatch, identity)
        if legacy_job:
            job = pipeline.enqueue(db, batch, 'extract', f'page:{page_id}',
                {'revision': page.revision}, page_id=page_id)
        else:
            job, = pipeline.enqueue_page_extraction(db, batch, page)
        job_id = job.job_id
        db.commit()
    calls = []

    def execute(*args, **kwargs):
        calls.append(True)
        return result

    monkeypatch.setattr(pipeline, 'execute', execute)
    factory = make_session_factory(engine)
    if legacy_job:
        assert not pipeline.process_job(factory, job_id)
        assert calls == []
        with Session(engine) as db:
            old = db.get(OCRJob, job_id)
            assert old.state == 'cancelled' and old.result is None
            assert db.query(OCRJob).filter_by(batch_id=identity, kind='extract').count() == 1
            new_job, = pipeline.enqueue_page_extraction(db, db.get(OCRBatch, identity), db.get(OCRPage, page_id))
            job_id = new_job.job_id
            db.commit()
    assert pipeline.process_job(factory, job_id)
    assert calls == [True]
    with Session(engine) as db:
        job = db.get(OCRJob, job_id)
        assert job.state == 'succeeded' and job.error_code is None
        assert job.result['output']['question_errors'] == {'2': 'invalid_extracted_question_fields'}
        assert job.result['output']['question_validation'] == {'2': [{'field': 'difficulty', 'type': 'literal_error'}]}
        draft, = db.query(OCRQuestionDraft).filter_by(batch_id=identity).all()
        assert draft.label == '1'
        assert [q['label'] for q in db.get(OCRPage, page_id).extracted['questions']] == ['1']
        executed_job_id = job.job_id
    # The API exposes a useful error code, never the private diagnostic payload.
    public = get_batch(client, headers, identity)
    public_job = next(j for j in public['jobs'] if j['job_id'] == executed_job_id)
    assert 'result' not in public_job and 'validation' not in public_job
    assert 'question_validation' not in public['pages'][0]['extracted']
    assert public['progress']['pending_questions'][0]['reason'] == 'invalid_extracted_question_fields'
