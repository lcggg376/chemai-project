"""Agent acceptance: actual DB lifecycle, scripted decisions, real derived stores."""
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.auth import load_principal
from app.database import make_session_factory
from app.models import Account, StudentAnswer, WrongBook
from app.practice_models import PracticeSession, PracticeAnswer
from app.student_models import StudentRun, StudentToolInvocation, StudentMessage
from app.agent import provider, runtime, memory, tools, context
from app.agent.contracts import Query, Recommendation, DiagnosisQuery, AnswerCheck
from app.student_schemas import Send
from test_auth import seeded, settings, login
from test_student import client, drain


@pytest.fixture(autouse=True)
def isolated_agent(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_STORAGE_DIR', str(tmp_path/'agent'))
    monkeypatch.delenv('AGENT_PROVIDERS_JSON', raising=False)
    provider._health.clear()


def send(client, key='agent-test-001', **fields):
    h = login(client, 'student')
    cid = client.post('/api/student/conversations', headers=h, json={'title': '化学思路'}).json()['conversation_id']
    r = client.post(f'/api/student/conversations/{cid}/messages', headers=h,
                    json={'text': '看看薄弱点再推荐练习', 'request_key': key, **fields})
    assert r.status_code == 202, r.text
    return h, cid, r.json()['run_id']


def tool(name, args):
    return {'role': 'assistant', 'content': '', 'tool_calls': [
        {'id': 'upstream-id', 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}]}


def test_react_observation_drives_next_action_history_and_no_formal_writes(client, engine, monkeypatch):
    captured = []
    class Scripted:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            captured.append(messages.copy())
            observations = [m for m in messages if m['role'] == 'tool']
            if not observations: return tool('diagnose_weakness', {'range': '30d'})
            if len(observations) == 1:
                data = json.loads(observations[0]['content'])
                assert 'basis_hash' in data['result']
                return tool('recommend_practice', {'knowledge_point': '化学式'})
            return {'content': '', 'role': 'assistant'}
        def stream(self, messages):
            yield '先辨认'
            yield '已知条件。'
    monkeypatch.setattr(runtime, 'Model', Scripted)
    with Session(engine) as db:
        before = [db.scalar(select(func.count()).select_from(m)) for m in (StudentAnswer, PracticeAnswer, WrongBook, PracticeSession)]
    h, cid, rid = send(client)
    drain(engine)
    history = client.get(f'/api/student/conversations/{cid}', headers=h).json()
    assert history['runs'][0]['state'] == 'succeeded', history
    assert history['messages'][-1]['text'] == '先辨认已知条件。'
    assert [r['name'] for r in history['tool_invocations']] == ['diagnose_weakness', 'recommend_practice']
    stream = client.get(f'/api/student/chat-runs/{rid}/events', headers=h).text
    assert 'tool_call_id' in stream and 'text_delta' in stream and 'done' in stream
    cursor = history['event_cursors'][str(rid)]
    assert 'event: tool_call' not in client.get(f'/api/student/chat-runs/{rid}/events?after={cursor}', headers=h).text
    assert client.get(f'/api/student/conversations/{cid}', headers=login(client, 'other')).status_code == 404
    with Session(engine) as db:
        assert [db.scalar(select(func.count()).select_from(m)) for m in (StudentAnswer, PracticeAnswer, WrongBook, PracticeSession)] == before


def test_gateway_limit_idempotency_and_health_permissions(client):
    h = login(client, 'student')
    for n in range(12):
        cid = client.post('/api/student/conversations', headers=h, json={'title': '测试'}).json()['conversation_id']
        body = {'text': '什么是物质的量', 'request_key': f'gateway-{n:08d}'}
        endpoint = f'/api/student/conversations/{cid}/messages'
        result = client.post(endpoint, headers=h, json=body)
        assert result.status_code == 202
        assert client.post(endpoint, headers=h, json=body).json() == result.json()
        assert client.post(endpoint, headers=h, json={**body, 'text': '换题'}).status_code == 409
    cid = client.post('/api/student/conversations', headers=h, json={'title': '额外'}).json()['conversation_id']
    r = client.post(f'/api/student/conversations/{cid}/messages', headers=h, json={'text': '再问', 'request_key': 'gateway-overlimit'})
    assert r.status_code == 429 and int(r.headers['Retry-After']) > 0
    assert client.get('/api/agent/providers/health', headers=h).status_code == 403
    assert client.get('/api/agent/providers/health', headers=login(client)).status_code == 200


def test_context_visibility_dedup_and_revision(client, engine, seeded, monkeypatch):
    from test_practice import start, seed_choices, run_jobs, get_session
    from app.services import adaptive_practice as practice
    monkeypatch.setattr(practice, 'call_model', lambda *a: (_ for _ in ()).throw(practice.MissingModel()))
    seed_choices(engine, seeded)
    obj = start(client, seeded, count=1); run_jobs(engine); obj = get_session(client, obj)
    ref = {'mode': 'adaptive', 'session_id': obj['session_id'], 'item_id': obj['items'][0]['item_id'], 'expected_revision': obj['revision'], 'draft': 'n=m/M'}
    with Session(engine) as db:
        aid = db.scalar(select(Account.account_id).where(Account.username == 'student'))
        user = context.principal(db, aid)
        result = context.resolve(db, user, ref)
        assert not result['answer_open'] and 'answer' not in result['question'] and 'analysis' not in result['question']
        class VisibleOnly:
            def complete(self,messages):
                material=json.loads(messages[-1]['content'])['material']
                assert 'answer' not in material['question'] and 'analysis' not in material['question']
                return {'content':json.dumps({'feedback':'先看已知量','next_hint':'哪些量的单位需要统一？'})}
        feedback=tools.execute(db,user,'check_answer',AnswerCheck(context=ref,answer='n=m/M'),ref,VisibleOnly())
        assert feedback['result']['informal'] and 'score' not in feedback['result']
        for change in ({'session_id': 999999}, {'mode': 'review'}, {'expected_revision': 999}):
            with pytest.raises(Exception): context.resolve(db, user, {**ref, **change})
    h, cid, rid = send(client, learning_context=ref)
    endpoint = f'/api/student/conversations/{cid}/messages'
    assert client.post(endpoint, headers=h, json={'text': '看看薄弱点再推荐练习', 'request_key': 'agent-test-001', 'learning_context': ref}).json()['run_id'] == rid
    assert client.post(endpoint, headers=h, json={'text': '看看薄弱点再推荐练习', 'request_key': 'agent-test-001', 'learning_context': {**ref, 'draft': '新草稿'}}).status_code == 409


def test_strict_contract_and_registry():
    assert Send(text='问题', request_key='old-client-001').learning_context is None
    for name in ('lookup_question', 'chemistry_tutor', 'diagnose_weakness', 'recommend_practice', 'check_answer'):
        assert name in {r['function']['name'] for r in tools.schemas()}
    with pytest.raises(ValueError): tools.normalize('diagnose_weakness', {'student_id': 99})
    with pytest.raises(ValueError): tools.normalize('teacher_publish', {})
    with pytest.raises(ValueError): tools.normalize('lookup_question', {'limit': True})


def test_answer_check_is_typed_informal_and_does_not_see_hidden_context(client, engine):
    class Fake:
        def complete(self, messages):
            assert 'PRIVATE-ANSWER' not in str(messages)
            return {'content': json.dumps({'feedback': '公式方向正确', 'error_location': '单位', 'next_hint': '质量的单位是什么？'}, ensure_ascii=False)}
    with Session(engine) as db:
        aid = db.scalar(select(Account.account_id).where(Account.username == 'student'))
        user = context.principal(db, aid)
        result = tools.execute(db, user, 'check_answer', AnswerCheck(problem='已知质量与摩尔质量', answer='n=m/M'), None, Fake())
        assert result['result']['informal'] and result['result']['next_hint']


def test_memory_real_store_persistence_namespace_and_refresh(tmp_path):
    p = tmp_path/'memory.sqlite'
    a = {'basis_hash': 'a', 'sample_count': 3}
    assert asyncio.run(memory.exchange(p, ('school','1','student','1'), a)) == a
    assert asyncio.run(memory.exchange(p, ('school','1','student','2'), {'basis_hash': 'b'}))['basis_hash'] == 'b'
    assert asyncio.run(memory.exchange(p, ('school','1','student','1'), {'basis_hash': 'new'}))['basis_hash'] == 'new'


def mock_http(monkeypatch, handler):
    original = httpx.Client
    monkeypatch.setattr(provider.httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv('LLM_BASE_URL', 'https://primary.example/v1')
    monkeypatch.setenv('LLM_MODEL', 'fixture')
    monkeypatch.setenv('LLM_API_KEY', 'SECRET-KEY')
    monkeypatch.setenv('BACKUP_TEST_KEY', 'BACKUP-SECRET')
    monkeypatch.setenv('AGENT_PROVIDERS_JSON', json.dumps([{'name': 'backup', 'base_url': 'https://backup.example/v1', 'model': 'fixture', 'api_key_env': 'BACKUP_TEST_KEY'}]))


def test_provider_failover_and_no_splicing(monkeypatch):
    calls = []
    def handler(request):
        calls.append(request.url.host)
        if request.url.host == 'primary.example': return httpx.Response(503)
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': 'ok', 'reasoning_content': 'PRIVATE'}}]})
    mock_http(monkeypatch, handler)
    assert provider.Model().complete([])['content'] == 'ok'
    assert calls == ['primary.example', 'backup.example']
    assert 'SECRET' not in str(provider.health())
    calls.clear()
    def partial(request):
        calls.append(request.url.host)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"部分"}}]}\n\n')
    original = httpx.Client  # currently wrapped; use a concrete transport client factory from fixture closure
    monkeypatch.undo()
    mock_http(monkeypatch, partial)
    with pytest.raises(ValueError, match='中断'): list(provider.Model().stream([]))
    assert calls == ['primary.example']


def test_concepts_use_document_tutors_and_sources_use_search(monkeypatch):
    names={r['function']['name'] for r in tools.schemas()}
    assert 'lookup_knowledge' not in names
    with pytest.raises(ValueError): tools.normalize('lookup_knowledge', {'query':'物质的量'})
    assert tools.normalize('chemistry_tutor', {'query':'解释概念，先引导思路','limit':5}).query
    for name in ('ionic_equation_tutor','stoichiometry_tutor','redox_tutor',
                 'equilibrium_tutor','periodic_law_tutor','organic_tutor'):
        result=tools.execute(None,None,name,Query(query='解释概念，先引导思路'),None,None)
        assert result['status']=='ok' and result['guidance']
        assert '待复核' not in json.dumps(result,ensure_ascii=False)
    from app.services import student_tasks
    monkeypatch.setattr(student_tasks,'search',lambda _:(_ for _ in ()).throw(ValueError('未配置')))
    result=tools.execute(None,None,'web_search',Query(query='查询化学资料'),None,None)
    assert result['status']=='unavailable' and 'sources' not in result['result']


def test_audit_recursively_redacts_and_disk_failure(tmp_path):
    from app.agent.audit import Audit
    a = Audit(tmp_path/'audit.jsonl')
    a.emit(event='tool', nested={'api_key': 'SECRET', 'items': [{'answer': 'PRIVATE'}]}, duration_ms=12)
    a.queue.join()
    data = a.path.read_text(encoding='utf-8')
    assert 'SECRET' not in data and 'PRIVATE' not in data and 'duration_ms' in data
    b = Audit(tmp_path)  # opening a directory as a file fails
    b.emit(event='failed-storage'); b.queue.join()
    assert b.dropped == 1


def test_runtime_repeated_calls_are_cached_and_invalid_loops_end(client, engine, monkeypatch):
    class Repeated:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None): return tool('diagnose_weakness', {})
        def stream(self, messages): yield '资料不足，请先完成练习。'
    monkeypatch.setattr(runtime, 'Model', Repeated)
    h,cid,rid=send(client)
    drain(engine)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(StudentToolInvocation).where(StudentToolInvocation.run_id==rid))==1
        assert db.get(StudentRun,rid).state=='succeeded'


def test_provider_circuit_open_half_open_and_total_failure(monkeypatch):
    def handler(request): return httpx.Response(429)
    mock_http(monkeypatch, handler)
    for _ in range(3):
        with pytest.raises(ValueError): provider.Model().complete([])
    assert all(row['circuit_open'] for row in provider.health())
    with pytest.raises(ValueError, match='健康'): provider.Model().complete([])
    for row in provider._health.values(): row['open_until']=0
    assert provider.health()[0]['circuit_open'] is False


def test_migration_preserves_existing_chat_and_adds_defaults(tmp_path):
    from alembic import command
    from conftest import migration_config
    from app.database import make_engine
    url='sqlite:///'+(tmp_path/'old-chat.db').as_posix()
    config=migration_config(url);command.upgrade(config,'0010')
    engine=make_engine(url)
    with engine.begin() as db:
        # Existing account shape permits isolated teacher-less student conversation ownership.
        db.execute(text("INSERT INTO parents(display_name,created_at,updated_at) VALUES ('legacy',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        db.execute(text("INSERT INTO accounts(username,password_hash,role,status,parent_id,token_version,created_at,updated_at) VALUES ('old','hash','parent','active',1,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        db.execute(text("INSERT INTO student_conversations(account_id,title,deleted,created_at) VALUES (1,'旧会话',0,CURRENT_TIMESTAMP)"))
        db.execute(text("INSERT INTO student_runs(account_id,conversation_id,kind,request_key,request_hash,payload,state,auth_version,created_at) VALUES (1,1,'chat','old-key','hash','{}','succeeded',0,CURRENT_TIMESTAMP)"))
        db.execute(text("INSERT INTO student_messages(account_id,conversation_id,run_id,role,text,created_at) VALUES (1,1,1,'assistant','旧文字',CURRENT_TIMESTAMP)"))
    command.upgrade(config,'head')
    with engine.connect() as db:
        assert db.scalar(text('SELECT protocol_version FROM student_runs'))==1
        assert db.scalar(text('SELECT text FROM student_messages'))=='旧文字'
        assert not db.execute(text('PRAGMA foreign_key_check')).all()
    command.check(config)
    engine.dispose()


def test_provider_budget_and_post_output_no_retry(monkeypatch):
    b=provider.Budget()
    for _ in range(9): b.request()
    with pytest.raises(ValueError): b.request()
    b.request(final=True)
    with pytest.raises(ValueError): b.request(final=True)
    b=provider.Budget();b.deadline=time.monotonic()-1
    with pytest.raises(ValueError): b.tick()


def test_deepseek_tool_protocol_disables_reasoning_without_retaining_traces(monkeypatch):
    requests=[]
    original=httpx.Client
    def handler(request):
        data=json.loads(request.content);requests.append(data)
        assert data['thinking']=={'type':'disabled'}
        if data['stream']:
            return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"提示"}}]}\n\ndata: [DONE]\n\n')
        return httpx.Response(200,json={'choices':[{'finish_reason':'tool_calls','message':{
            'content':'','reasoning_content':'PRIVATE-REASONING','tool_calls':[{
                'id':'source','function':{'name':'diagnose_weakness','arguments':'{}'},'type':'function'}]}}]})
    monkeypatch.setattr(provider.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv('LLM_BASE_URL','https://api.deepseek.com');monkeypatch.setenv('LLM_MODEL','deepseek-flash');monkeypatch.setenv('LLM_API_KEY','test')
    model=provider.Model();reply=model.complete([],tools.schemas())
    assert 'reasoning_content' not in reply
    assert list(model.stream([reply]))==['提示']
    assert 'PRIVATE-REASONING' not in str(requests)


def test_direct_conversation_needs_no_tool_and_memory_failure_is_not_fatal(client,engine,monkeypatch):
    class Direct:
        def __init__(self,*args): pass
        def complete(self,messages,schemas=None): return {'role':'assistant','content':'可以直接解释'}
        def stream(self,messages): yield '先说说你对这个概念的理解？'
    monkeypatch.setattr(runtime,'Model',Direct)
    async def failed(*args): raise OSError('memory unavailable')
    monkeypatch.setattr(memory,'exchange',failed)
    h,cid,rid=send(client,text='什么是化学平衡？')
    drain(engine)
    with Session(engine) as db:
        run=db.get(StudentRun,rid)
        assert run.state=='succeeded' and run.result['tool_count']==0
        assert run.result['memory_status']=='database_fallback'


def test_active_provider_probe_resets_unhealthy_status(monkeypatch):
    mock_http(monkeypatch,lambda request:httpx.Response(200,json={'data':[]}))
    for p in provider.providers():
        for _ in range(3): provider.record(p,False,503)
    assert all(r['circuit_open'] for r in provider.health())
    assert all(r['status']=='healthy' and not r['circuit_open'] for r in provider.health(probe=True))
