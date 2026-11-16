"""Reversible history removal fences late work and preserves published data."""
from types import SimpleNamespace
from sqlalchemy.orm import Session
from app.database import make_session_factory
from app.models import ExamRecord, Question
from app.ocr_models import OCRBatch, OCRJob
from app.services import ocr_pipeline as pipeline
from test_ocr import client, upload, drain, get_batch, ready_sheet, publish_body
from test_auth import seeded, settings, login


def remove(client, headers, identity, revision):
    return client.request('DELETE', f'/api/ocr/batches/{identity}',headers=headers,json={'revision':revision})


def test_delete_restore_access_and_reupload(client,engine,seeded):
    h=login(client);identity=upload(client,h,seeded).json()['batch_id'];drain(engine)
    b=get_batch(client,h,identity);page=b['pages'][0]['page_id']
    for role,status in [('student',403),('teacher2',404)]:
        assert remove(client,login(client,role),identity,b['revision']).status_code==status
    assert remove(client,h,identity,b['revision']-1).status_code==409
    deleted=remove(client,h,identity,b['revision']);assert deleted.status_code==200
    assert client.get(f'/api/ocr/batches/{identity}',headers=h).status_code==404
    assert client.get(f'/api/ocr/pages/{page}/preview',headers=h).status_code==404
    assert client.get('/api/ocr/batches',headers=h).json()['total']==0
    assert upload(client,h,seeded).status_code==201
    restored=client.post(f'/api/ocr/batches/{identity}/restore',headers=h,json={'revision':deleted.json()['revision']})
    assert restored.status_code==200 and not restored.json()['cancelled']
    assert client.get(f'/api/ocr/pages/{page}/preview',headers=h).status_code==200


def test_deletion_fences_running_prepare_result(client,engine,seeded,monkeypatch):
    h=login(client);identity=upload(client,h,seeded).json()['batch_id']
    original=pipeline.execute
    def execute(db,job,allowed):
        result=original(db,job,allowed=allowed)
        current=get_batch(client,h,identity)
        assert remove(client,h,identity,current['revision']).status_code==200
        return result
    monkeypatch.setattr(pipeline,'execute',execute)
    assert pipeline.process_job(make_session_factory(engine))
    with Session(engine) as db:
        batch=db.get(OCRBatch,identity)
        assert batch.session_state=='DELETED'
        assert db.query(OCRJob).filter_by(batch_id=identity,state='succeeded').count()==0
    assert client.get('/api/ocr/batches',headers=h).json()['total']==0


def test_deleting_published_batch_preserves_exam_and_questions(client,engine,seeded):
    h=login(client);b=ready_sheet(client,h,engine,seeded)
    result=client.post(f"/api/ocr/batches/{b['batch_id']}/publish",headers=h,json=publish_body(b))
    assert result.status_code==200
    b=get_batch(client,h,b['batch_id'])
    record=b['sheets'][0]['record_id']
    with Session(engine) as db: question_count=db.query(Question).count()
    removed=remove(client,h,b['batch_id'],b['revision']);assert removed.status_code==200
    assert remove(client,h,b['batch_id'],b['revision']).json()==removed.json()
    with Session(engine) as db:
        assert db.get(ExamRecord,record) is not None
        assert db.query(Question).count()==question_count
