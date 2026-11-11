"""Agent facades exercise the real OCR pipeline, approval and publication services."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.auth import load_principal
from app.database import utcnow, make_session_factory
from app.models import ExamRecord, StudentAnswer, DiagnosisJob
from app.ocr_models import OCRAction, OCRPublication, OCRPage, OCREvidence, OCRJob
from app.services import ocr_agent, ocr_grading as grading, ocr_pipeline
from test_auth import seeded, settings, login
from test_ocr import client, ready_sheet as configured_batch, get_batch, upload, drain, image_bytes, paper_body
from test_question_bank_tools import run, call


def prepare_save(client, h, batch):
    result=call(client,run(client,h),'save_grading_results',{'batch_id':batch['batch_id'],'expected_revision':batch['revision'],
        'sheets':[{'sheet_id':s['sheet_id'],'revision':s['revision']} for s in batch['sheets']]},h)
    assert result['status']=='pending_approval',result
    assert result['guard']['code']=='requires_approval_blocked'
    assert result['guard']['action_id']==result['data']['action']['action_id']
    return result['data']['action']['action_id']


def test_ocr_read_scan_formula_scope_and_no_fake_success(client,engine,seeded):
    h=login(client);rid=run(client,h)
    bid=upload(client,h,seeded).json()['batch_id'];drain(engine)
    current=get_batch(client,h,bid)
    page=current['pages'][0]
    args={'page_id':page['page_id'],'expected_revision':page['revision']}
    result=call(client,rid,'extract_formula',args,h)
    assert result['data']['code']=='ocr_not_ready'
    with Session(engine) as db:
        p=db.get(OCRPage,page['page_id']);p.text='H2O 与 SO4^2-，原图符号需核对';p.provider='fixture:ocr';p.needs_review=True;p.revision+=1
        db.add(OCREvidence(page_id=p.page_id,provider='fixture:ocr',result={'text':p.text,'lines':[{'text':p.text,'confidence':0.8,'location':{'left':1}}]}));db.commit();args['expected_revision']=p.revision
        before=db.scalar(select(func.count()).select_from(OCRJob))
    result=call(client,rid,'extract_formula',args,h)
    assert result['status']=='ok',result
    assert result['data']['formulas'][0]['original']=='H2O'
    assert result['data']['formulas'][0]['needs_review']
    assert any(f['original']=='SO4^2-' and f['needs_review'] for f in result['data']['formulas'])
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OCRJob))==before
    call(client,run(client,login(client,'teacher2')),'extract_formula',args,login(client,'teacher2'),expected=404)
    status=call(client,rid,'scan_answer_sheet',{'batch_id':bid},h)
    assert status['data']['batch_id']==bid and 'counts' in status['data']
    start=call(client,rid,'scan_answer_sheet',{'batch_id':bid,'operation':'start','expected_revision':current['revision']},h,key='start')
    assert start['status']=='in_progress',start
    repeated = call(client,rid,'scan_answer_sheet',{'batch_id':bid,'operation':'start','expected_revision':current['revision']},h,key='start')
    assert repeated['data'] == start['data'] and repeated['status'] == start['status']
    assert repeated['guard']['code'] == 'dedup_skipped' and not repeated['guard']['executed']
    drain(engine)
    fresh=call(client,run(client,h),'scan_answer_sheet',{'batch_id':bid},h)
    assert fresh['data']['counts'].get('failed') and fresh['data']['counts']['saved']==0


def test_agent_save_is_explicit_and_concurrent_idempotent(client,engine,seeded):
    h=login(client);batch=configured_batch(client,h,engine,seeded)
    with Session(engine) as db:before=db.scalar(select(func.count()).select_from(ExamRecord))
    aid=prepare_save(client,h,batch)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ExamRecord))==before
        assert db.scalar(select(func.count()).select_from(OCRPublication))==0
    endpoint='/api/ocr/agent/actions/'+aid+'/confirm'
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:client.post(endpoint,headers=h),range(2)))
    assert all(r.status_code==200 for r in results),[r.text for r in results]
    done=client.post(endpoint,headers=h).json()
    assert done['state']=='done' and done['result']['saved']==1,done
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ExamRecord))==before+1
        assert db.scalar(select(func.count()).select_from(OCRPublication))==1
        assert db.scalar(select(func.count()).select_from(DiagnosisJob))==1


def test_cancel_expire_and_material_version_fence(client,engine,seeded):
    h=login(client);batch=configured_batch(client,h,engine,seeded)
    aid=prepare_save(client,h,batch)
    assert client.post('/api/ocr/agent/actions/'+aid+'/cancel',headers=h).json()['state']=='cancelled'
    assert client.post('/api/ocr/agent/actions/'+aid+'/confirm',headers=h).status_code==409
    aid=prepare_save(client,h,batch)
    with Session(engine) as db:db.get(OCRAction,aid).expires_at=utcnow()-timedelta(seconds=1);db.commit()
    assert client.post('/api/ocr/agent/actions/'+aid+'/confirm',headers=h).status_code==409
    aid=prepare_save(client,h,batch)
    answer=batch['sheets'][0]['answers'][0]
    result=client.patch(f'/api/ocr/sheets/{batch["sheets"][0]["sheet_id"]}/answers/{answer["draft_id"]}',headers=h,
        json={'revision':answer['revision'],'answer':'A','final_score':'0','reason':'重新核对','confirmed':True})
    assert result.status_code==200,result.text
    assert client.post('/api/ocr/agent/actions/'+aid+'/confirm',headers=h).status_code==409
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OCRPublication))==0


def test_grade_requires_click_and_stays_suggestion(client,engine,seeded):
    h=login(client);batch=configured_batch(client,h,engine,seeded)
    with Session(engine) as db:before=db.scalar(select(func.count()).select_from(StudentAnswer))
    result=call(client,run(client,h),'grade_handwriting',{'batch_id':batch['batch_id'],'operation':'prepare','expected_revision':batch['revision'],
        'sheets':[{'sheet_id':s['sheet_id'],'revision':s['revision']} for s in batch['sheets']]},h)
    assert result['status']=='pending_approval',result
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OCRJob).where(OCRJob.kind=='grade'))==0
    aid=result['data']['action']['action_id']
    approved=client.post('/api/ocr/agent/actions/'+aid+'/confirm',headers=h)
    assert approved.status_code==200,approved.text
    assert approved.json()['result']['job_ids']
    drain(engine)
    data=call(client,run(client,h),'grade_handwriting',{'batch_id':batch['batch_id']},h)['data']
    assert data['review_required'] and data['suggestion_summary']['confirmed']==0
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(StudentAnswer))==before


def two_sheets(client,h,engine,seeded):
    response=client.post('/api/ocr/batches',headers=h,data={'class_id':seeded['class'],'purpose':'answer_sheet','request_key':uuid4().hex},
        files=[('files',('a.png',image_bytes(),'image/png')),('files',('b.png',image_bytes('gray'),'image/png'))])
    assert response.status_code==201,response.text
    bid=response.json()['batch_id'];drain(engine)
    paper=client.post('/api/ocr/papers',headers=h,json=paper_body(seeded)).json()['paper_id']
    pages=get_batch(client,h,bid)['pages']
    for sid,page in zip((seeded['student'],seeded['other']),pages):
        current=get_batch(client,h,bid)
        res=client.post(f'/api/ocr/batches/{bid}/grouping',headers=h,json={'revision':current['revision'],'student_id':sid,'paper_id':paper,
            'page_ids':[page['page_id']],'taken_at':(utcnow()-timedelta(days=2)).isoformat(),'grouping_confirmed':True})
        assert res.status_code==200,res.text
        sheet=next(s for s in res.json()['sheets'] if s['student_id']==sid);a=sheet['answers'][0]
        assert client.patch(f'/api/ocr/sheets/{sheet["sheet_id"]}/answers/{a["draft_id"]}',headers=h,json={'revision':a['revision'],'answer':'B','final_score':'6','reason':'实际核对','confirmed':True}).status_code==200
    return get_batch(client,h,bid)


def test_partial_publish_crash_recovers_same_records(client,engine,seeded,monkeypatch):
    h=login(client);batch=two_sheets(client,h,engine,seeded);aid=prepare_save(client,h,batch)
    original=grading.publish_one;count=0
    def crash(*args,**kwargs):
        nonlocal count
        count+=1
        if count==2:raise SystemExit('simulated crash after first atomic student commit')
        return original(*args,**kwargs)
    monkeypatch.setattr(grading,'publish_one',crash)
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['teacher'])
        with pytest.raises(SystemExit):ocr_agent.confirm(db,user,aid)
    with Session(engine) as db:
        publications=list(db.scalars(select(OCRPublication)))
        assert len(publications)==1;record_id=publications[0].record_id
        action=db.get(OCRAction,aid);action.lease_until=utcnow()-timedelta(seconds=1);db.commit()
    monkeypatch.setattr(grading,'publish_one',original)
    response=client.post('/api/ocr/agent/actions/'+aid+'/confirm',headers=h)
    assert response.status_code==200,response.text
    assert response.json()['result']['saved']==2,response.text
    with Session(engine) as db:
        publications=list(db.scalars(select(OCRPublication)))
        assert len(publications)==2 and record_id in [p.record_id for p in publications]


def test_old_pending_card_requires_new_scope_confirmation(client,engine,seeded):
    h=login(client);batch=configured_batch(client,h,engine,seeded);aid=prepare_save(client,h,batch)
    with Session(engine) as db:
        row=db.get(OCRAction,aid)
        row.scope={k:v for k,v in row.scope.items() if k not in ('schema_version','auth_version','snapshots')}
        db.commit()
    response=client.post('/api/ocr/agent/actions/'+aid+'/confirm',headers=h)
    assert response.status_code==409 and '重新核对' in response.text
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(OCRPublication))==0
