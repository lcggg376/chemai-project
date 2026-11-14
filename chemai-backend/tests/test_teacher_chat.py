"""Actual API and isolated durable lifecycle tests for teacher-only pure chat."""
import json
from datetime import timedelta
from sqlalchemy import select,func,text
from sqlalchemy.orm import Session
from alembic import command
from app.database import make_session_factory,utcnow
from app.teacher_chat_models import Conversation,Run,Message,Event
from app.models import Account,Question,StudentAnswer,Diagnosis
from app.student_models import StudentPlan
from app.practice_models import PracticeAssignment
from app.parent_models import NotificationEvent
from app.services import teacher_chat as chat
from app.agent.provider import Model
from test_auth import seeded,settings,login
from test_student import client
from conftest import migration_config
import pytest

ROOT='/api/teacher/chat'
def new(client,h,key='conv'):
    r=client.post(ROOT+'/conversations',headers=h,json={'request_key':key});assert r.status_code==201,r.text
    return r.json()['conversation_id']
def send(client,h,cid,key='question',value='氧化还原怎么讲？'):
    return client.post(f'{ROOT}/conversations/{cid}/messages',headers=h,json={'request_key':key,'text':value})

class Fake:
    captured=[]
    value='锌从0变为+2。$\\ce{Zn + 2HCl -> ZnCl2 + H2}$\n\n|元素|变化|\n|---|---|\n|Zn|0→+2|'
    def __init__(self,*a):pass
    def complete(self,messages,tools=None):
        assert not tools
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):return {'content':'{"verdict":"allow","reason":"safe"}'}
        self.captured.append(messages)
        return {'content':self.value}

def test_owner_roles_and_idempotent_creation(client):
    assert client.get('/teacher/chat').status_code==200
    h=login(client);cid=new(client,h);assert new(client,h)==cid
    assert client.get(ROOT+'/conversations',headers=h).json()['total']==1
    for name in ['student','parent','other']:
        other=login(client,name)
        assert client.get(ROOT+'/conversations',headers=other).status_code==403
    colleague=login(client,'colleague')
    assert client.get(f'{ROOT}/conversations/{cid}',headers=colleague).status_code==404
    assert client.get(ROOT+'/conversations').status_code==401

def test_send_dedupe_retry_cancel_and_stream(client,engine,monkeypatch):
    monkeypatch.setattr(chat,'Model',Fake);h=login(client);cid=new(client,h)
    run=send(client,h,cid).json();rid=run['run_id']
    assert send(client,h,cid).json()['run_id']==rid
    assert send(client,h,cid,value='另一问题').status_code==409
    assert send(client,h,cid,key='other').status_code==409
    assert chat.process(make_session_factory(engine))
    data=client.get(f'{ROOT}/conversations/{cid}',headers=h).json()
    assert data['latest']['state']=='succeeded' and len(data['messages'])==2
    events=client.get(f'{ROOT}/runs/{rid}/events',headers=h).text
    assert 'text_delta' in events and 'succeeded' in events
    assert 'text_delta' not in client.get(f'{ROOT}/runs/{rid}/events?after={data["latest"]["cursor"]}',headers=h).text
    assert client.get(f'{ROOT}/runs/{rid}/events',headers={**h,'Last-Event-ID':'bad'}).status_code==422
    assert client.post(f'{ROOT}/runs/{rid}/retry',headers=h,json={'request_key':'r'}).status_code==409
    second=send(client,h,cid,key='second').json()['run_id']
    assert client.post(f'{ROOT}/runs/{second}/cancel',headers=h).json()['state']=='cancelled'
    assert client.post(f'{ROOT}/runs/{second}/cancel',headers=h).json()['state']=='cancelled'
    assert not chat.process(make_session_factory(engine))

def test_failure_retry_keeps_one_question_and_context(client,engine,monkeypatch):
    h=login(client);cid=new(client,h)
    class Failed(Fake):
        def complete(self,*a):raise ValueError('secret-error')
    monkeypatch.setattr(chat,'Model',Failed)
    first=send(client,h,cid).json()['run_id'];chat.process(make_session_factory(engine))
    response=client.post(f'{ROOT}/runs/{first}/retry',headers=h,json={'request_key':'retry'})
    assert response.status_code==202
    assert client.post(f'{ROOT}/runs/{first}/retry',headers=h,json={'request_key':'retry'}).json()==response.json()
    monkeypatch.setattr(chat,'Model',Fake);Fake.captured=[]
    chat.process(make_session_factory(engine))
    send(client,h,cid,key='followup',value='为什么？');chat.process(make_session_factory(engine))
    assert len(Fake.captured[-1])==4
    assert Fake.captured[-1][-1]['content']=='为什么？'
    data=client.get(f'{ROOT}/conversations/{cid}',headers=h).json()
    assert len([m for m in data['messages'] if m['role']=='user'])==2
    assert 'secret-error' not in json.dumps(data)
    other=new(client,h,'other-conv');send(client,h,other,key='other-question',value='备课时间怎么安排？');chat.process(make_session_factory(engine))
    assert len(Fake.captured[-1])==2

@pytest.mark.parametrize('value',['',' '*4,'a'*4001])
def test_invalid_inputs_do_not_create_runs(client,engine,value):
    h=login(client);cid=new(client,h)
    assert send(client,h,cid,value=value).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Run))==0

def test_unreviewed_output_cannot_publish_and_cancel_during_generation(client,engine,monkeypatch):
    h=login(client);cid=new(client,h)
    class Dangerous(Fake):value='尝尝未知化学品。'
    monkeypatch.setattr(chat,'Model',Dangerous)
    send(client,h,cid);chat.process(make_session_factory(engine))
    assert client.get(f'{ROOT}/conversations/{cid}',headers=h).json()['messages'][-1]['text']==''
    class Cancels(Fake):
        def complete(self,messages,tools=None):
            client.post(f'{ROOT}/runs/{rid}/cancel',headers=h)
            return {'content':'迟到内容不能显示'}
    rid=send(client,h,cid,key='next').json()['run_id'];monkeypatch.setattr(chat,'Model',Cancels)
    chat.process(make_session_factory(engine))
    data=client.get(f'{ROOT}/conversations/{cid}',headers=h).json()
    assert data['latest']['state']=='cancelled' and data['messages'][-1]['text']==''

def test_recovery_and_identity_change_and_no_business_writes(client,engine,seeded,monkeypatch):
    h=login(client);cid=new(client,h);rid=send(client,h,cid).json()['run_id']
    with Session(engine) as db:
        baseline=[db.scalar(select(func.count()).select_from(m)) for m in (Question,StudentAnswer,Diagnosis,StudentPlan,PracticeAssignment,NotificationEvent)]
        row=db.get(Run,rid);row.state='running';row.token='expired';row.lease_until=utcnow()-timedelta(seconds=1);db.commit()
    assert not chat.process(make_session_factory(engine))
    with Session(engine) as db:assert db.get(Run,rid).state=='interrupted'
    rid=client.post(f'{ROOT}/runs/{rid}/retry',headers=h,json={'request_key':'again'}).json()['run_id']
    class ChangesIdentity(Fake):
        def complete(self,*a):
            with Session(engine) as db:
                row=db.get(Account,seeded['accounts']['teacher']);row.token_version+=1;db.commit()
            return {'content':'不可交付'}
    monkeypatch.setattr(chat,'Model',ChangesIdentity);chat.process(make_session_factory(engine))
    with Session(engine) as db:
        assert db.get(Message,db.get(Run,rid).answer_id).text==''
        assert db.get(Run,rid).state=='interrupted'
        assert baseline==[db.scalar(select(func.count()).select_from(m)) for m in (Question,StudentAnswer,Diagnosis,StudentPlan,PracticeAssignment,NotificationEvent)]

def test_migration_preserves_data_and_refuses_loss(engine,seeded):
    cfg=migration_config(str(engine.url))
    with Session(engine) as db:
        before=db.scalar(select(func.count()).select_from(Account))
        db.add(Conversation(account_id=seeded['accounts']['teacher'],request_key='migration'));db.commit()
    with pytest.raises(RuntimeError,match='有损'):command.downgrade(cfg,'0014')
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Account))==before
        assert db.execute(text('PRAGMA foreign_key_check')).all()==[]

def test_cancel_after_first_persisted_chunk_keeps_partial(client,engine,monkeypatch):
    h=login(client);cid=new(client,h);rid=send(client,h,cid).json()['run_id']
    monkeypatch.setattr(chat,'Model',Fake);original=chat.event
    def cancelling(db,row,kind,data):
        original(db,row,kind,data)
        if kind=='text_delta':
            row.state='cancelled';original(db,row,'done',{'state':'cancelled'})
    monkeypatch.setattr(chat,'event',cancelling);chat.process(make_session_factory(engine))
    with Session(engine) as db:
        row=db.get(Run,rid)
        assert row.state=='cancelled'
        assert db.get(Message,row.answer_id).text==Fake.value[:24]

def test_pagination_and_old_retry_cannot_change_history(client,engine,monkeypatch):
    h=login(client)
    for i in range(3):new(client,h,'conv-'+str(i))
    one=client.get(ROOT+'/conversations?limit=2',headers=h).json()
    two=client.get(ROOT+'/conversations?cursor='+one['next_cursor'],headers=h).json()
    assert len(one['items'])==2 and len(two['items'])==1
    assert not set(x['conversation_id'] for x in one['items'])&set(x['conversation_id'] for x in two['items'])
    monkeypatch.setattr(chat,'Model',Fake);cid=one['items'][0]['conversation_id']
    send(client,h,cid);chat.process(make_session_factory(engine));send(client,h,cid,key='next');chat.process(make_session_factory(engine))
    page=client.get(f'{ROOT}/conversations/{cid}?limit=2',headers=h).json()
    older=client.get(f'{ROOT}/conversations/{cid}?before={page["before"]}&limit=2',headers=h).json()
    assert len(page['messages'])==len(older['messages'])==2

def test_concurrent_send_and_rate_limits(client,engine):
    from concurrent.futures import ThreadPoolExecutor
    h=login(client);cid=new(client,h)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:send(client,h,cid),range(2)))
    assert all(r.status_code==202 for r in responses)
    assert responses[0].json()['run_id']==responses[1].json()['run_id']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Run))==1
    cid2=new(client,h,'two');send(client,h,cid2,key='two')
    cid3=new(client,h,'three');assert send(client,h,cid3,key='three').status_code==429

def test_empty_migration_round_trip(engine):
    cfg=migration_config(str(engine.url))
    command.downgrade(cfg,'0014');command.upgrade(cfg,'head')
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Conversation))==0
