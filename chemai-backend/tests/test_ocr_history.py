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


def test_history_purpose_filter_counts_and_paginates_after_authorization(client, seeded):
    headers = login(client)
    ids = {'answer_sheet': [], 'question_paper': []}
    for purpose in ('answer_sheet', 'question_paper', 'answer_sheet', 'question_paper', 'answer_sheet'):
        result = upload(client, headers, seeded, purpose=purpose, reprocess='true')
        assert result.status_code == 201, result.text
        ids[purpose].append(result.json()['batch_id'])
    # Another teacher's batch must not affect either the items or filtered count.
    other = upload(client, login(client, 'teacher2'), {'class': seeded['school2class']}, purpose='question_paper')
    assert other.status_code == 201
    assert client.get('/api/ocr/batches', headers=headers).json()['total'] == 5
    for purpose, expected in ids.items():
        response = client.get(f'/api/ocr/batches?purpose={purpose}&offset=1&limit=1', headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data['total'] == len(expected)
        assert [b['batch_id'] for b in data['items']] == list(reversed(expected))[1:2]
        assert all(b['purpose'] == purpose for b in data['items'])
        assert client.get(f'/api/ocr/batches?purpose={purpose}&offset=99', headers=headers).json() == {'items': [], 'total': len(expected)}
    assert client.get('/api/ocr/batches?purpose=invalid', headers=headers).status_code == 422
    assert client.get('/api/ocr/batches?purpose=question_paper', headers=login(client, 'student')).status_code == 403
    assert client.get('/api/ocr/batches?purpose=question_paper', headers=login(client, 'colleague')).json()['total'] == 0
    identity = ids['question_paper'][0]
    batch = get_batch(client, headers, identity)
    assert remove(client, headers, identity, batch['revision']).status_code == 200
    assert client.get('/api/ocr/batches?purpose=question_paper', headers=headers).json()['total'] == 1
    assert client.get('/api/ocr/batches?purpose=answer_sheet', headers=headers).json()['total'] == 3
