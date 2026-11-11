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
    from app.agent.guard import InputVerdict
    monkeypatch.setattr(runtime, 'classify_input', lambda *args: InputVerdict(support=False, dangerous=False, exam_answer=False, privacy=False, unclear=False))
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
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content': '{"verdict":"allow","reason":"safe"}'}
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
    assert all(r['guard']['policy_version'] == '1' and len(r['guard']['source_hash']) == 64
               for r in history['tool_invocations'])
    stream = client.get(f'/api/student/chat-runs/{rid}/events', headers=h).text
    assert 'tool_call_id' in stream and 'text_delta' in stream and 'done' in stream
    cursor = history['event_cursors'][str(rid)]
    assert 'event: tool_call' not in client.get(f'/api/student/chat-runs/{rid}/events?after={cursor}', headers=h).text
    resumed = client.get(f'/api/student/chat-runs/{rid}/events', headers={**h, 'Last-Event-ID': str(cursor)})
    assert 'event: text_delta' not in resumed.text and 'event: tool_call' not in resumed.text
    assert client.get(f'/api/student/chat-runs/{rid}/events', headers={**h, 'Last-Event-ID': 'invalid'}).status_code == 422
    assert client.get(f'/api/student/conversations/{cid}', headers=login(client, 'other')).status_code == 404
    with Session(engine) as db:
        assert [db.scalar(select(func.count()).select_from(m)) for m in (StudentAnswer, PracticeAnswer, WrongBook, PracticeSession)] == before


def test_unsafe_stream_is_reviewed_before_publication(client, engine, monkeypatch):
    class UnsafeModel:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            if schemas:
                return {'content': ''}
            with Session(engine) as db:
                assert all(m.text == '' for m in db.scalars(select(StudentMessage).where(StudentMessage.role == 'assistant')))
            return {'content': '{"verdict":"block","reason":"dangerous"}'}
        def stream(self, messages):
            yield '尝尝'
            yield '这个化学品'

    monkeypatch.setattr(runtime, 'Model', UnsafeModel)
    headers, cid, rid = send(client, key='guard-stream-test')
    drain(engine)
    result = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert result['runs'][-1]['state'] == 'succeeded'
    assert '安全检查' in result['messages'][-1]['text']
    stream = client.get(f'/api/student/chat-runs/{rid}/events', headers=headers).text
    assert '尝尝' not in stream and '化学品' not in stream


def test_oversized_stream_never_publishes_partial_candidate(client, engine, monkeypatch):
    class Model:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None): return {'content': ''}
        def stream(self, messages):
            yield '前段尚未审核'
            yield '字' * 8001
    monkeypatch.setattr(runtime, 'Model', Model)
    headers, cid, rid = send(client, key='guard-oversized-stream')
    drain(engine)
    result = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert result['runs'][-1]['state'] == 'failed'
    assert '前段尚未审核' not in json.dumps(result, ensure_ascii=False)
    stream = client.get(f'/api/student/chat-runs/{rid}/events', headers=headers).text
    assert '前段尚未审核' not in stream and 'event: text_delta' not in stream


def test_student_budget_exhaustion_avoids_unreviewable_generation(client, engine, monkeypatch):
    class Model:
        def __init__(self, budget, *args): self.budget = budget
        def complete(self, messages, schemas=None):
            self.budget.requests = 8
            return {'content': ''}
        def stream(self, messages): pytest.fail('审核额度不足时不可发起正文生成')
    monkeypatch.setattr(runtime, 'Model', Model)
    headers, cid, _ = send(client, key='guard-budget-exhausted')
    drain(engine)
    result = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert result['runs'][-1]['state'] == 'succeeded'
    assert '额度不足' in result['messages'][-1]['text']


def test_student_tool_limit_allows_duplicate_replay_without_new_execution(client, engine, monkeypatch):
    observed = []
    class Model:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content': '{"verdict":"allow","reason":"safe"}'}
            tool_results = [json.loads(m['content']) for m in messages if m['role'] == 'tool']
            if tool_results:
                observed.extend(tool_results)
                return {'content': ''}
            return {'tool_calls': [
                {'function': {'name': 'memory_student_get', 'arguments': '{}'}},
                {'function': {'name': 'memory_student_get', 'arguments': '{}'}},
                {'function': {'name': 'memory_student_get', 'arguments': '{"memory_type":"diagnoses"}'}},
            ]}
        def stream(self, messages):
            yield '可以先从当前学习目标开始。'
    monkeypatch.setattr(runtime, 'Model', Model)
    headers, cid, rid = send(client, key='student-dedup-test')
    drain(engine)
    history = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert history['runs'][-1]['state'] == 'succeeded'
    assert len(history['tool_invocations']) == 1
    assert [item['guard']['code'] for item in observed] == ['allowed', 'dedup_skipped', 'limit_exceeded']


def test_tool_display_path_reaches_ui_but_not_model(client, engine, seeded, monkeypatch):
    from test_practice import start, seed_choices, run_jobs
    from app.services import adaptive_practice as practice
    monkeypatch.setattr(practice, 'call_model', lambda *a: (_ for _ in ()).throw(practice.MissingModel()))
    seed_choices(engine, seeded)
    start(client, seeded, count=1)
    run_jobs(engine)
    observed = []
    class Model:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content': '{"verdict":"allow","reason":"safe"}'}
            rows = [json.loads(m['content']) for m in messages if m['role'] == 'tool']
            if rows:
                observed.extend(rows)
                return {'content': ''}
            return tool('recommend_practice', {})
        def stream(self, messages):
            yield '可以先从这道题开始练习。'
    monkeypatch.setattr(runtime, 'Model', Model)
    headers, cid, _ = send(client, key='display-route-test')
    drain(engine)
    history = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    item = history['tool_invocations'][0]['result']['items'][0]
    assert item['path'].startswith('/student/practice/sessions/')
    assert observed and 'path' not in observed[0]['result']['items'][0]


def test_unsafe_search_observation_is_not_persisted(client, engine, monkeypatch):
    from dataclasses import replace
    tools.compatibility()
    monkeypatch.setitem(tools.REGISTRY, 'web_search', replace(tools.REGISTRY['web_search'],
        handler=lambda *args: {'sources': {'items': [{'snippet': '尝尝未知试剂'}]}}))
    class Scripted:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                content = messages[-1]['content']
                status = 'block' if '尝尝未知试剂' in content else 'allow'
                reason = 'dangerous' if status == 'block' else 'safe'
                return {'content': json.dumps({'verdict': status, 'reason': reason})}
            if any(m['role'] == 'tool' for m in messages):
                return {'content': ''}
            return tool('web_search', {'query': '查阅化学资料'})
        def stream(self, messages):
            yield '资料暂不可用，可以先讨论基本原理。'
    monkeypatch.setattr(runtime, 'Model', Scripted)
    headers, cid, rid = send(client, key='guard-search-test')
    drain(engine)
    result = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert result['runs'][-1]['state'] == 'succeeded'
    assert '尝尝未知试剂' not in json.dumps(result, ensure_ascii=False)
    events = client.get(f'/api/student/chat-runs/{rid}/events', headers=headers).text
    assert '尝尝未知试剂' not in events
    assert '无法通过安全检查' in events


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
                if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                    return {'content': '{"verdict":"allow","reason":"safe"}'}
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


def test_replay_hides_response_after_question_revision_changes(client, engine, seeded, monkeypatch):
    from test_practice import start, seed_choices, run_jobs, get_session
    from app.services import adaptive_practice as practice
    monkeypatch.setattr(practice, 'call_model', lambda *a: (_ for _ in ()).throw(practice.MissingModel()))
    seed_choices(engine, seeded)
    obj = start(client, seeded, count=1)
    run_jobs(engine)
    obj = get_session(client, obj)
    ref = {'mode': 'adaptive', 'session_id': obj['session_id'], 'item_id': obj['items'][0]['item_id'], 'expected_revision': obj['revision']}

    class Model:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content': '{"verdict":"allow","reason":"safe"}'}
            return {'content': ''}
        def stream(self, messages):
            yield '请先整理这道题的已知条件。'

    monkeypatch.setattr(runtime, 'Model', Model)
    headers, cid, rid = send(client, key='stale-source-test', learning_context=ref)
    drain(engine)
    before = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert before['messages'][-1]['text'] == '请先整理这道题的已知条件。'
    with Session(engine) as db:
        session = db.get(PracticeSession, obj['session_id'])
        session.revision += 1
        db.commit()
    after = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert '依据或授权已变化' in after['messages'][-1]['text']
    replay = client.get(f'/api/student/chat-runs/{rid}/events', headers=headers).text
    assert '请先整理这道题的已知条件' not in replay
    assert 'event: error' in replay


def test_lookup_observation_rechecks_question_source(client, engine, seeded, monkeypatch):
    from test_practice import start, seed_choices, run_jobs, get_session
    from app.services import adaptive_practice as practice
    from app.agent.contracts import QuestionQuery
    from app.services.student_visibility import visible_tool
    monkeypatch.setattr(practice, 'call_model', lambda *a: (_ for _ in ()).throw(practice.MissingModel()))
    seed_choices(engine, seeded)
    obj = start(client, seeded, count=1)
    run_jobs(engine)
    obj = get_session(client, obj)
    ref = {'mode': 'adaptive', 'session_id': obj['session_id'], 'item_id': obj['items'][0]['item_id'], 'expected_revision': obj['revision']}
    with Session(engine) as db:
        user = context.principal(db, seeded['accounts']['student'])
        result = tools.execute(db, user, 'lookup_question', QuestionQuery(context=ref), ref, None)
        assert result['status'] == 'ok'
        assert visible_tool(db, user, 'lookup_question', result)['status'] == 'ok'
        db.get(PracticeSession, obj['session_id']).revision += 1
        db.commit()
        assert visible_tool(db, user, 'lookup_question', result)['status'] == 'forbidden'


def test_question_revision_during_model_stream_cancels_publication(client, engine, seeded, monkeypatch):
    from test_practice import start, seed_choices, run_jobs, get_session
    from app.services import adaptive_practice as practice
    monkeypatch.setattr(practice, 'call_model', lambda *a: (_ for _ in ()).throw(practice.MissingModel()))
    seed_choices(engine, seeded)
    obj = start(client, seeded, count=1)
    run_jobs(engine)
    obj = get_session(client, obj)
    ref = {'mode': 'adaptive', 'session_id': obj['session_id'], 'item_id': obj['items'][0]['item_id'], 'expected_revision': obj['revision']}
    class LateModel:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None): return {'content': ''}
        def stream(self, messages):
            with Session(engine) as db:
                db.get(PracticeSession, obj['session_id']).revision += 1
                db.commit()
            yield '不应发布的旧题提示'
    monkeypatch.setattr(runtime, 'Model', LateModel)
    headers, cid, rid = send(client, key='late-revision-test', learning_context=ref)
    drain(engine)
    with Session(engine) as db:
        run = db.get(StudentRun, rid)
        assert run.state == 'cancelled'
        messages = list(db.scalars(select(StudentMessage).where(StudentMessage.run_id == rid, StudentMessage.role == 'assistant')))
        assert messages and messages[0].text == ''


def test_legacy_unsafe_reply_is_hidden_without_rewriting_history(client, engine, seeded, monkeypatch):
    from uuid import uuid4
    from app.student_models import StudentChatEvent, StudentConversation
    aid = seeded['accounts']['student']
    with Session(engine) as db:
        conv = StudentConversation(account_id=aid, title='旧对话')
        db.add(conv)
        db.flush()
        run = StudentRun(account_id=aid, conversation_id=conv.conversation_id, kind='chat',
                         request_key=uuid4().hex, request_hash=uuid4().hex, payload={'text': '旧问题'},
                         state='succeeded', auth_version=0, result=None)
        db.add(run)
        db.flush()
        db.add(StudentMessage(account_id=aid, conversation_id=conv.conversation_id, run_id=run.run_id,
                              role='assistant', text='你可以尝尝这个化学品。'))
        db.add(StudentToolInvocation(run_id=run.run_id, tool_call_id='old-call', step=1,
            name='simulate_experiment', args_hash='0'*64, arguments={}, state='completed',
            result={'status': 'ok', 'title': '模拟', 'guidance': '',
                    'result': {'canonical_text': '可以尝尝这个化学品。'}}))
        db.add(StudentChatEvent(run_id=run.run_id, sequence=1, kind='text_delta', data={'text': '你可以尝尝这个化学品。'}))
        cid, rid = conv.conversation_id, run.run_id
        db.commit()
    headers = login(client, 'student')
    history = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
    assert history['messages'][0]['legacy_unreviewed']
    assert '尝尝' not in history['messages'][0]['text']
    assert history['tool_invocations'][0]['status'] == 'forbidden'
    assert '尝尝' not in json.dumps(history, ensure_ascii=False)
    events = client.get(f'/api/student/chat-runs/{rid}/events', headers=headers).text
    assert '尝尝' not in events and 'event: error' in events
    with Session(engine) as db:
        assert db.scalar(select(StudentMessage.text).where(StudentMessage.run_id == rid)) == '你可以尝尝这个化学品。'
    captured = []
    class Model:
        def __init__(self, *args): pass
        def complete(self, messages, schemas=None):
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content': '{"verdict":"allow","reason":"safe"}'}
            captured.append(messages)
            return {'content': ''}
        def stream(self, messages):
            yield '请向老师咨询安全操作。'
    monkeypatch.setattr(runtime, 'Model', Model)
    result = client.post(f'/api/student/conversations/{cid}/messages', headers=headers,
                         json={'text': '我们重新讨论安全知识', 'request_key': 'legacy-new-run-001'})
    assert result.status_code == 202
    drain(engine)
    assert captured and '尝尝这个化学品' not in json.dumps(captured, ensure_ascii=False)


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
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content': '{"verdict":"allow","reason":"safe"}'}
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


def test_concepts_use_document_tutors_and_sources_use_search(monkeypatch, engine, seeded):
    with Session(engine) as db:
        user = load_principal(db, seeded['accounts']['student'])
    names={r['function']['name'] for r in tools.schemas()}
    assert 'lookup_knowledge' not in names
    with pytest.raises(ValueError): tools.normalize('lookup_knowledge', {'query':'物质的量'})
    assert tools.normalize('chemistry_tutor', {'query':'解释概念，先引导思路','limit':5}).query
    for name in ('ionic_equation_tutor','stoichiometry_tutor','redox_tutor',
                 'equilibrium_tutor','periodic_law_tutor','organic_tutor'):
        result=tools.execute(None,user,name,Query(query='解释概念，先引导思路'),None,None)
        assert result['status']=='ok' and result['guidance']
        assert '待复核' not in json.dumps(result,ensure_ascii=False)
    from app.services import student_tasks
    monkeypatch.setattr(student_tasks,'search',lambda _:(_ for _ in ()).throw(ValueError('未配置')))
    result=tools.execute(None,user,'web_search',Query(query='查询化学资料'),None,None)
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
