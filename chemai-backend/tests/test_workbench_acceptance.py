import json
import time
from datetime import datetime, timezone
import httpx
import pytest
from jose import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Account, Question
from test_auth import client, seeded, settings, login
from test_workbench import draft, save_data

@pytest.fixture
def ai(monkeypatch):
    for k,v in [('LLM_API_KEY','test-only'),('LLM_BASE_URL','https://test.invalid/v1'),('LLM_MODEL','test-model')]:
        monkeypatch.setenv(k,v)
    def install(value=None, error=None):
        def post(*args,**kwargs):
            if error: raise error
            return httpx.Response(200,request=httpx.Request('POST','https://test.invalid/v1/chat/completions'),json={'choices':[{'message':{'content':value if value is not None else json.dumps(draft())}}]})
        monkeypatch.setattr('app.workbench.httpx.post',post)
    install()
    return install

@pytest.mark.parametrize('change',[
    {'question_type':'fill_blank','options':None,'answer':'电子转移','analysis':''},
    {'question_type':'calculation','options':None,'answer':'2 mol','difficulty':'hard'},
    {'question_type':'experiment','options':None,'answer':'观察气泡','difficulty':'competition'},
])
def test_nonchoice_contract(client,change):
    h=login(client);data=save_data(client,h,**change)
    r=client.post('/api/workbench/questions',headers=h,json=data)
    assert r.status_code==201,r.text
    q=r.json()
    for key,value in change.items(): assert q[key]==value
    assert q['options'] is None

@pytest.mark.parametrize('who,status',[('student',403),('parent',403)])
def test_all_routes_role(client,who,status):
    h=login(client,who)
    for method,path,body in [('GET','/questions',None),('POST','/audit',draft()),('POST','/generate',{'knowledge_points':['化学']}),('POST','/questions',{**draft(),'bank_id':1}),('PUT','/questions/1',{**draft(),'bank_id':1}),('DELETE','/questions/1',None)]:
        assert client.request(method,'/api/workbench'+path,headers=h,json=body).status_code==status

def test_revoked_login_workbench(client,engine,seeded):
    h=login(client)
    with Session(engine) as s:
        s.get(Account,seeded['accounts']['teacher']).status='disabled';s.commit()
    assert client.get('/api/workbench/questions',headers=h).status_code==401
    assert client.post('/api/workbench/audit',headers=h,json=draft()).status_code==401

def test_search_pagination_history(client,engine,ai):
    h=login(client);data=save_data(client,h)
    generated=client.post('/api/workbench/generate',headers=h,json={'knowledge_points':['氧化还原反应']}).json()
    ids=[]
    for i in range(23):
        d={**data,'content':f'分页题 {i} literal_%','knowledge_points':['仅标签中的中文'],'draft_token':generated['draft_token'] if i%2 else None}
        q=client.post('/api/workbench/questions',headers=h,json=d).json();ids.append(q['question_id'])
    with Session(engine) as s:
        for q in s.scalars(select(Question).where(Question.question_id.in_(ids))):q.created_at=datetime(2026,1,1,tzinfo=timezone.utc)
        s.commit()
    first=client.get('/api/workbench/questions?q=仅标签中的中文&limit=20',headers=h).json()
    last=client.get('/api/workbench/questions?q=仅标签中的中文&limit=20&offset=20',headers=h).json()
    assert first['total']==23 and len(first['items'])==20 and len(last['items'])==3
    assert [q['question_id'] for q in first['items']+last['items']]==list(reversed(ids))
    assert client.get('/api/workbench/questions?q=%25',headers=h).json()['total']==23
    assert client.get('/api/workbench/questions?q=_',headers=h).json()['total']==23
    assert client.get('/api/workbench/questions?q=仅标签中的中文&source=ai&difficulty=medium',headers=h).json()['total']==11
    assert client.get('/api/workbench/questions',headers=login(client,'colleague')).json()['total']==0
    old=first['items'][0]
    changed={**data,'content':'更新后','draft_token':None}
    updated=client.put('/api/workbench/questions/'+str(old['question_id']),headers=h,json=changed).json()
    assert updated['created_at']==old['created_at'] and updated['source']==old['source']
    assert updated['updated_at']!=old['updated_at']
    assert client.delete('/api/workbench/questions/'+str(old['question_id']),headers=h).status_code==204
    assert client.get('/api/workbench/questions?q=仅标签中的中文',headers=h).json()['total']==22

@pytest.mark.parametrize('kind',['access','expired','wrong-purpose'])
def test_draft_credential_rejection(client,settings,seeded,kind):
    h=login(client); data=save_data(client,h)
    if kind=='access': token=h['Authorization'].split()[1]
    else:
        token=jwt.encode({'sub':str(seeded['accounts']['teacher']),'aud':'question-draft' if kind=='expired' else 'other','exp':int(time.time())+(-60 if kind=='expired' else 600)},settings.secret_key,algorithm='HS256')
    data['draft_token']=token
    assert client.post('/api/workbench/questions',headers=h,json=data).status_code==422

@pytest.mark.parametrize('value',[None,42,'not JSON','[]',json.dumps(draft(difficulty='hard')),json.dumps(draft(question_type='fill_blank',options=None,answer='水'))])
def test_bad_ai_response(client,ai,value):
    ai(value=value if value is not None else {'invalid':'object'})
    h=login(client);before=client.get('/api/workbench/questions',headers=h).json()['total']
    r=client.post('/api/workbench/generate',headers=h,json={'knowledge_points':['化学']})
    assert r.status_code==502
    assert client.get('/api/workbench/questions',headers=h).json()['total']==before

@pytest.mark.parametrize('error',[httpx.ReadTimeout('test'),httpx.HTTPStatusError('test',request=httpx.Request('POST','https://test.invalid'),response=httpx.Response(429))])
def test_ai_transport_failure(client,ai,error):
    ai(error=error)
    assert client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['化学']}).status_code==502

def test_mixed_error_all_paths(client,ai):
    h=login(client);data=save_data(client,h)
    saved=client.post('/api/workbench/questions',headers=h,json=data).json()
    bad=draft(content='H2 + O2 -> H2O；另有 $Fe^{3+}$')
    assert client.post('/api/workbench/audit',headers=h,json=bad).json()['overall']=='blocked'
    assert client.post('/api/workbench/questions',headers=h,json={**data,**bad}).status_code==409
    assert client.put('/api/workbench/questions/'+str(saved['question_id']),headers=h,json={**data,**bad}).status_code==409
    ai(value=json.dumps(bad))
    assert client.post('/api/workbench/generate',headers=h,json={'knowledge_points':['化学']}).status_code==422
    assert client.get('/api/workbench/questions',headers=h).json()['total']==2 # existing seeded + our original


def test_audit_exception_fails_closed(client,monkeypatch,ai):
    h=login(client);data=save_data(client,h)
    saved=client.post('/api/workbench/questions',headers=h,json=data).json()
    def fail(*args): raise RuntimeError('internal test error')
    monkeypatch.setattr('app.services.question_authoring.audit_question',fail)
    assert client.post('/api/workbench/audit',headers=h,json=draft()).status_code==503
    assert client.post('/api/workbench/questions',headers=h,json=data).status_code==503
    assert client.put('/api/workbench/questions/'+str(saved['question_id']),headers=h,json={**data,'content':'should rollback'}).status_code==503
    assert client.post('/api/workbench/generate',headers=h,json={'knowledge_points':['化学']}).status_code==503
    assert any(q['content']==data['content'] for q in client.get('/api/workbench/questions',headers=h).json()['items'])

def test_distractor_does_not_block(client):
    h=login(client);data=save_data(client,h,options=['H2 + O2 -> H2O','水','氧','氢'])
    r=client.post('/api/workbench/questions',headers=h,json=data)
    assert r.status_code==201 and r.json()['audit_status']=='warning'

def test_anonymous_and_expired_all_routes(client,settings,seeded):
    expired=jwt.encode({'sub':str(seeded['accounts']['teacher']),'iat':int(time.time())-120,'exp':int(time.time())-60},settings.secret_key,algorithm='HS256')
    for h in ({},{'Authorization':'Bearer '+expired}):
        for method,path,body in [('GET','/questions',None),('POST','/audit',draft()),('POST','/generate',{'knowledge_points':['化学']}),('POST','/questions',{**draft(),'bank_id':1}),('PUT','/questions/1',{**draft(),'bank_id':1}),('DELETE','/questions/1',None)]:
            assert client.request(method,'/api/workbench'+path,headers=h,json=body).status_code==401


def test_ai_modified_content_keeps_origin(client,ai):
    h=login(client)
    generated=client.post('/api/workbench/generate',headers=h,json={'knowledge_points':['氧化还原反应']}).json()
    data=save_data(client,h,content='教师改写后的题干',answer='B',draft_token=generated['draft_token'])
    saved=client.post('/api/workbench/questions',headers=h,json=data).json()
    assert saved['source']=='ai' and saved['answer']=='B' and saved['content']==data['content']
    data.update(content='第二次修改',answer='C')
    updated=client.put('/api/workbench/questions/'+str(saved['question_id']),headers=h,json=data).json()
    assert updated['source']=='ai' and updated['created_at']==saved['created_at'] and updated['answer']=='C'
