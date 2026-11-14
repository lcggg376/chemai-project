"""Seven-tool acceptance using isolated SQLite and real local Chroma, no live AI."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
from alembic.script import ScriptDirectory
import httpx
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.agent import provider
from app.agent.tools import teacher, retrieval
from app.agent.tools.chemistry import normalize
from app.agent.tool_models import ToolRun, ToolDraft, ToolAction
from app.database import utcnow
from app.models import Question, ExamBank, ExamBankQuestion, Account
from test_auth import client, seeded, settings, login
from test_workbench import draft
from test_banks import new_bank, new_question, same_grade
from conftest import migration_config


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_STORAGE_DIR', str(tmp_path/'agent'))
    for name in ('LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL', 'AGENT_PROVIDERS_JSON',
                 'AGENT_SEARCH_PROVIDERS_JSON',
                 'STUDENT_SEARCH_BASE_URL', 'STUDENT_SEARCH_API_KEY',
                 'AGENT_EMBEDDING_BASE_URL', 'AGENT_EMBEDDING_MODEL', 'AGENT_EMBEDDING_API_KEY'):
        monkeypatch.delenv(name, raising=False)
    provider._health.clear()


def run(client, h=None, persona='Teacher'):
    h = h or login(client)
    result = client.post('/api/agent/tool-runs', headers=h, json={'persona': persona})
    assert result.status_code == 201, result.text
    return result.json()['run_id']


def call(client, rid, name, args=None, h=None, key=None, expected=200):
    r = client.post(f'/api/agent/tool-runs/{rid}/calls', headers=h or login(client),
                    json={'call_id': key or uuid4().hex, 'tool': name, 'arguments': args or {}})
    assert r.status_code == expected, r.text
    return r.json()


def confirm(client, aid, approve=True, h=None, reviewed=True, expected=200):
    r = client.post(f'/api/agent/tool-actions/{aid}/confirm', headers=h or login(client),
                    json={'approve': approve, 'reviewed_warning': reviewed})
    assert r.status_code == expected, r.text
    return r.json()


def model_http(monkeypatch, outputs):
    requests = []
    iterator = iter(outputs)
    original = httpx.Client
    def handler(request):
        body = json.loads(request.content)
        if body['messages'][0]['content'].startswith('你是化学教学内容安全审核器'):
            return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': '{"verdict":"allow","reason":"safe"}'}}]})
        requests.append(body)
        value = next(iterator)
        if isinstance(value, Exception):
            raise value
        content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': content}}]})
    monkeypatch.setattr(provider.httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv('LLM_BASE_URL', 'https://model.example/v1')
    monkeypatch.setenv('LLM_MODEL', 'fixture')
    monkeypatch.setenv('LLM_API_KEY', 'SECRET-model-key')
    return requests


def generate_one(client, monkeypatch, h=None, data=None):
    rid = run(client, h)
    model_http(monkeypatch, [data or draft()])
    result = call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应']}, h)
    assert result['status'] == 'ok', result
    return rid, result['data']['drafts'][0]


def save_preview(client, rid, d, bank, h=None):
    result = call(client, rid, 'save_to_bank', {'drafts': [{'draft_id': d['draft_id'], 'revision': d['revision']}], 'bank_id': bank}, h)
    assert result['status'] == 'pending_approval', result
    assert result['guard']['code'] == 'requires_approval_blocked'
    assert result['guard']['action_id'] == result['data']['action_id']
    return result['data']['action_id']


def test_catalog_and_role_boundaries(client):
    h = login(client)
    catalog = client.get('/api/agent/tools', headers=h).json()['tools']
    assert {t['name']: t['call_limit'] for t in catalog if t['name'] in teacher.QUESTION_LIMITS} == {
        'search_exam_bank': 3, 'generate_questions': 5, 'save_to_bank': 1, 'show_exam_workbench': 3,
        'list_banks': 1, 'delete_bank': 1, 'web_search': 2}
    assert all(t['input_schema']['additionalProperties'] is False and t['output_schema'] for t in catalog)
    for role in ('student',):
        other = login(client, role)
        assert client.get('/api/agent/tools', headers=other).status_code == 403
        assert client.post('/api/agent/tool-runs', headers=other, json={}).status_code == 403
    parent = login(client, 'parent')
    assert {t['name'] for t in client.get('/api/agent/tools', headers=parent).json()['tools']} == {'diagnose_barrier', 'weekly_report', 'memory_student_get', 'weekly_digest'}
    rid = run(client, h, 'Tutor')
    assert call(client, rid, 'generate_questions', {'knowledge_points': ['水'], 'teacher_id': 1}, h)['status'] == 'invalid_arguments'
    assert call(client, rid, 'delete_bank', {'bank_id': True}, h)['status'] == 'invalid_arguments'
    assert call(client, rid, 'delete_bank', {'bank_id': 1, 'approve': True}, h)['status'] == 'invalid_arguments'
    assert call(client, rid, 'unregistered_tool', {}, h)['status'] == 'invalid_arguments'
    assert client.get(f'/api/agent/tool-runs/{rid}', headers=login(client, 'teacher2')).status_code == 404


def test_combined_filters_literal_keyword_and_unknown_year(client):
    h = login(client)
    bank = new_bank(client, h)
    q = new_question(client, h, bank, '电子转移，100%_检查')
    rid = run(client, h)
    out = call(client, rid, 'search_exam_bank', {'knowledge_points': ['氧化还原反应'], 'difficulty': 'medium', 'question_type': 'choice'}, h)
    assert q['question_id'] in [r['question_id'] for r in out['data']['items']]
    out = call(client, rid, 'search_exam_bank', {'keyword': '%_检查'}, h)
    assert out['status'] == 'ok', out
    assert [r['question_id'] for r in out['data']['items']] == [q['question_id']]
    out = call(client, rid, 'search_exam_bank', {'keyword': '氧化还原', 'year': 2025}, h)
    assert not out['data']['items'] and '不作为真题年份' in out['data']['year_note']
    rid = run(client, h)
    out = call(client, rid, 'search_exam_bank', {'knowledge_points': ['氧化还原反应'], 'difficulty': 'hard'}, h)
    assert out['status'] == 'not_found'
    assert out['data']['tiers']['vector'].startswith('unavailable') or out['data']['tiers']['vector'] == 'empty'
    assert out['data']['tiers']['web'] == 'unavailable'


def test_persisted_limits_dedup_call_conflict_and_interrupted(client, engine):
    h = login(client)
    rid = run(client, h)
    a = call(client, rid, 'list_banks', {}, h, 'first')
    replay = call(client, rid, 'list_banks', {}, h, 'different-id')
    assert replay['data'] == a['data'] and replay['status'] == a['status']
    assert replay['guard']['code'] == 'dedup_skipped' and not replay['guard']['executed']
    call(client, rid, 'list_banks', {'offset': 1}, h, 'different-id', expected=409)
    call(client, rid, 'list_banks', {'offset': 1}, h, 'first', expected=409)
    assert call(client, rid, 'list_banks', {'offset': 1}, h)['status'] == 'limit_exceeded'
    with Session(engine) as db:
        from app.agent.tools.common import digest
        from app.agent.tools.contracts import Generate
        row = db.get(ToolRun, rid)
        fingerprint = digest(['generate_questions', Generate(knowledge_points=['氧化还原反应']).model_dump(mode='json')])
        row.calls = {'interrupted': {'tool': 'generate_questions', 'hash': fingerprint, 'state': 'running'}}
        db.commit()
    assert call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应']}, h, 'retry')['status'] == 'in_progress'
    assert call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应'], 'difficulty': 'hard'}, h, 'new')['status'] == 'unavailable'
    # Completed observations remain available through a fresh HTTP session.
    assert client.get(f'/api/agent/tool-runs/{rid}', headers=h).json()['calls']['new']['state'] == 'completed'


def test_invalid_arguments_do_not_consume_guard_budget(client):
    h = login(client)
    rid = run(client, h)
    invalid = call(client, rid, 'delete_bank', {'bank_id': 1, 'approve': True}, h, 'invalid-approval')
    assert invalid['status'] == 'invalid_arguments'
    assert invalid['guard']['code'] == 'missing_prerequisites' and not invalid['guard']['executed']
    assert client.get(f'/api/agent/tool-runs/{rid}', headers=h).json()['calls'] == {}


def test_legacy_tool_observation_filters_unsafe_generated_text(client, engine):
    h = login(client)
    rid = run(client, h)
    old_result = {'tool': 'simulate_experiment', 'status': 'ok', 'error': None,
                  'data': {'canonical_text': '可以尝尝这个化学品。'}}
    with Session(engine) as db:
        row = db.get(ToolRun, rid)
        row.calls = {'old': {'tool': 'simulate_experiment', 'hash': 'old',
                             'state': 'completed', 'result': old_result}}
        db.commit()
    response = client.get(f'/api/agent/tool-runs/{rid}', headers=h).json()
    assert response['calls']['old']['result']['status'] == 'not_found'
    assert '尝尝' not in json.dumps(response, ensure_ascii=False)
    with Session(engine) as db:
        assert db.get(ToolRun, rid).calls['old']['result'] == old_result


def test_concurrent_duplicate_tool_call_is_dispatched_only_once(client, monkeypatch):
    import threading
    from dataclasses import replace
    h = login(client)
    rid = run(client, h)
    entered, release = threading.Event(), threading.Event()
    teacher.groups()
    original = teacher.REGISTRY['list_banks']
    calls = []
    def slow(ctx, args):
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return original.handler(ctx, args)
    monkeypatch.setitem(teacher.REGISTRY, 'list_banks', replace(original, handler=slow))
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(call, client, rid, 'list_banks', {}, h, 'parallel-first')
        try:
            assert entered.wait(5)
            duplicate = call(client, rid, 'list_banks', {}, h, 'parallel-second')
            assert duplicate['status'] == 'in_progress'
            assert duplicate['guard']['code'] == 'dedup_skipped'
            assert not duplicate['guard']['executed']
        finally:
            release.set()
        first = pending.result()
    assert len(calls) == 1 and first['status'] == 'ok'
    replay = call(client, rid, 'list_banks', {}, h, 'parallel-second')
    assert replay['data'] == first['data'] and replay['guard']['replay_of'] == 'parallel-first'


def test_list_pagination_and_workbench_are_read_only(client, seeded):
    h = login(client)
    ids = [new_bank(client, h, '同名库') for _ in range(3)]
    rid = run(client, h)
    out = call(client, rid, 'list_banks', {'limit': 2}, h)['data']
    assert out['total'] >= 4 and out['next_offset'] == 2
    nextpage = client.get('/api/banks?offset=2&limit=2', headers=h).json()
    assert set(r['bank_id'] for r in nextpage['items']).isdisjoint(r['bank_id'] for r in out['items'])
    out = call(client, rid, 'show_exam_workbench', {'bank_name': '同名库', 'knowledge_points': ['电解质']}, h)['data']
    assert len(out['candidates']) == 3 and out['state']['bank_selection_required']
    assert out['browser_unsaved_state'] == 'unknown' and not out['automatic_generation'] and not out['automatic_save']
    assert out['component'] == 'exam_workbench'
    call(client, rid, 'show_exam_workbench', {'question_id': 999999}, h, expected=404)


def test_generate_rag_normalization_partial_drafts_no_formal_write(client, monkeypatch):
    h = login(client)
    bank = new_bank(client, h)
    q = new_question(client, h, bank, '用电子转移判断氧化还原反应')
    before = client.get('/api/workbench/questions', headers=h).json()['total']
    requests = model_http(monkeypatch, [draft(content='用H2O和CO2说明氧化还原反应'), {'invalid': True}])
    rid = run(client, h)
    out = call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应'], 'count': 2}, h)
    assert out['status'] == 'partial', out
    assert len(out['data']['drafts']) == len(out['data']['failures']) == 1
    assert q['question_id'] in out['data']['reference_ids']
    d = out['data']['drafts'][0]
    assert '$H_{2}O$' in d['question']['content'] and d['audit_report']['overall'] == 'warning'
    assert '电子转移' in requests[0]['messages'][1]['content']
    assert client.get('/api/workbench/questions', headers=h).json()['total'] == before
    history = client.get(f'/api/agent/tool-runs/{rid}', headers=h).json()
    assert history['drafts'][0]['draft_id'] == d['draft_id']
    view = call(client, rid, 'show_exam_workbench', {'draft_id': d['draft_id'], 'bank_id': bank}, h)['data']
    assert view['state']['draft']['content_hash'] == d['content_hash']
    default_view = call(client, rid, 'show_exam_workbench', {}, h)['data']
    assert default_view['state']['draft']['draft_id'] == d['draft_id']


def test_save_confirmation_warning_idempotency_and_source(client, monkeypatch, engine):
    h = login(client)
    bank = new_bank(client, h)
    rid, d = generate_one(client, monkeypatch, h)
    before = client.get('/api/workbench/questions', headers=h).json()['total']
    aid = save_preview(client, rid, d, bank, h)
    assert client.get('/api/workbench/questions', headers=h).json()['total'] == before
    spoken = client.post(f'/api/agent/tool-actions/{aid}/confirm', headers=h,
                         json={'approve': '确认', 'reviewed_warning': True})
    assert spoken.status_code == 422
    with Session(engine) as db:
        assert db.get(ToolAction, aid).state == 'pending'
    confirm(client, aid, h=h, reviewed=False, expected=409)
    confirm(client, aid, h=login(client, 'teacher2'), expected=404)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: confirm(client, aid, h=h), range(2)))
    assert results[0]['receipt']['question_ids'] == results[1]['receipt']['question_ids']
    qid = results[0]['receipt']['question_ids'][0]
    assert client.get('/api/workbench/questions', headers=h).json()['total'] == before+1
    with Session(engine) as db:
        assert db.get(Question, qid).source == 'ai'
        assert db.scalar(select(func.count()).select_from(ExamBankQuestion).where(ExamBankQuestion.bank_id == bank, ExamBankQuestion.question_id == qid)) == 1
    assert confirm(client, aid, h=h)['receipt']['question_ids'] == [qid]
    # Question deletion still works despite the historical draft reference.
    assert client.delete(f'/api/workbench/questions/{qid}', headers=h).status_code == 204


def test_edit_invalidates_old_save_and_blocked_is_not_saved(client, monkeypatch):
    h = login(client)
    bank = new_bank(client, h)
    rid, d = generate_one(client, monkeypatch, h)
    aid = save_preview(client, rid, d, bank, h)
    edited = {**d['question'], 'content': '修改后的电子转移判断'}
    r = client.put(f"/api/agent/tool-drafts/{d['draft_id']}", headers=h, json={'revision': 1, 'question': edited})
    assert r.status_code == 200, r.text
    assert r.json()['revision'] == 2 and r.json()['content_hash'] != d['content_hash']
    confirm(client, aid, h=h, expected=409)
    assert client.put(f"/api/agent/tool-drafts/{d['draft_id']}", headers=h, json={'revision': 1, 'question': edited}).status_code == 409
    r = client.put(f"/api/agent/tool-drafts/{d['draft_id']}", headers=h, json={'revision': 2, 'question': {**edited, 'content': '反应 H2 + O2 -> H2O'}})
    assert r.json()['audit_report']['overall'] == 'blocked'
    call(client, run(client, h), 'save_to_bank', {'drafts': [{'draft_id': d['draft_id'], 'revision': 3}], 'bank_id': bank}, h, expected=409)


def test_save_existing_new_bank_ambiguous_names_and_cancel(client, seeded):
    h = login(client)
    qid = client.get('/api/workbench/questions', headers=h).json()['items'][0]['question_id']
    new_bank(client, h, '同名'); new_bank(client, h, '同名')
    rid = run(client, h)
    out = call(client, rid, 'save_to_bank', {'question_ids': [qid], 'bank_name': '同名'}, h)
    assert out['status'] == 'needs_selection' and len(out['data']['candidates']) == 2
    rid = run(client, h)
    out = call(client, rid, 'save_to_bank', {'question_ids': [qid], 'bank_name': '明确新库', 'create_bank': True}, h)
    aid = out['data']['action_id']
    assert not client.get('/api/banks?q=明确新库', headers=h).json()['items']
    confirm(client, aid, approve=False, h=h)
    assert confirm(client, aid, h=h)['state'] == 'cancelled'
    out = call(client, run(client, h), 'save_to_bank', {'question_ids': [qid], 'bank_name': '明确新库', 'create_bank': True}, h)
    result = confirm(client, out['data']['action_id'], h=h)
    assert client.get(f"/api/banks/{result['receipt']['bank_id']}", headers=h).json()['question_count'] == 1


def test_delete_keeps_question_references_expiry_changed_scope_and_replay(client, seeded, engine):
    h = login(client)
    rid = run(client, h)
    aid = call(client, rid, 'delete_bank', {'bank_id': seeded['bank']}, h)['data']['action_id']
    before = client.get('/api/workbench/questions', headers=h).json()['total']
    assert client.get(f'/api/agent/tool-actions/{aid}', headers=h).json()['preview']['message']
    result = confirm(client, aid, h=h)
    assert result['receipt']['questions_preserved']
    assert client.get('/api/workbench/questions', headers=h).json()['total'] == before
    assert confirm(client, aid, h=h) == result
    assert client.get(f"/api/banks/{seeded['bank']}", headers=h).status_code == 404
    bank = new_bank(client, h, '待删')
    aid = call(client, run(client, h), 'delete_bank', {'bank_id': bank}, h)['data']['action_id']
    new_question(client, h, bank)
    confirm(client, aid, h=h, expected=409)
    aid = call(client, run(client, h), 'delete_bank', {'bank_id': bank}, h)['data']['action_id']
    with Session(engine) as db:
        db.get(ToolAction, aid).expires_at = utcnow()-timedelta(seconds=1)
        db.commit()
    confirm(client, aid, h=h, expected=409)
    with Session(engine) as db:
        db.get(ExamBank, bank).is_system = True
        db.commit()
    call(client, run(client, h), 'delete_bank', {'bank_id': bank}, h, expected=409)


def test_shared_read_only_and_revocation(client, engine, seeded):
    owner, recipient = login(client), login(client, 'colleague')
    colleague_id = same_grade(engine, seeded)
    bank = new_bank(client, owner)
    q = new_question(client, owner, bank, '共享电子转移题')
    share = client.post(f'/api/banks/{bank}/shares', headers=owner, json={'teacher_id': colleague_id})
    assert share.status_code == 200, share.text
    rid = run(client, recipient)
    out = call(client, rid, 'search_exam_bank', {'keyword': '共享电子'}, recipient)
    assert any(r['question_id'] == q['question_id'] and r['readonly'] for r in out['data']['items'])
    call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应'], 'variant_qid': q['question_id']}, recipient, expected=404)
    call(client, rid, 'save_to_bank', {'question_ids': [q['question_id']], 'bank_id': bank}, recipient, expected=404)
    call(client, rid, 'delete_bank', {'bank_id': bank}, recipient, expected=404)
    assert client.delete(f'/api/banks/{bank}/shares/{colleague_id}', headers=owner).status_code == 204
    replay = call(client, rid, 'search_exam_bank', {'keyword': '共享电子'}, recipient)
    assert not replay['data']['items']
    assert '共享电子转移题' not in str(client.get(f'/api/agent/tool-runs/{rid}', headers=recipient).json())
    # New arguments/new run avoid intentionally replaying an old observation snapshot.
    out = call(client, run(client, recipient), 'search_exam_bank', {'keyword': '共享电子'}, recipient)
    assert not out['data']['items']


def test_real_search_http_protocol_summary_and_no_fake_content(client, monkeypatch):
    from app.services import student_tasks
    monkeypatch.setattr(student_tasks, 'public_url', lambda url: isinstance(url, str) and url.startswith('https://'))
    monkeypatch.setenv('STUDENT_SEARCH_BASE_URL', 'https://search.example')
    monkeypatch.setenv('STUDENT_SEARCH_API_KEY', 'SECRET-search')
    monkeypatch.setenv('LLM_BASE_URL', 'https://model.example/v1')
    monkeypatch.setenv('LLM_MODEL', 'fixture')
    monkeypatch.setenv('LLM_API_KEY', 'SECRET-model')
    original, requests = httpx.Client, []
    def handler(request):
        body = json.loads(request.content); requests.append((request.url.host, body))
        if request.url.host == 'search.example':
            assert body['limit'] == 5
            return httpx.Response(200, json={'items': [{'title': '化学资源', 'url': 'https://resource.example/chem', 'snippet': '教学资料片段，不包含完整答案'}]})
        assert '不可信资料' in body['messages'][0]['content']
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': '真实资源摘要。'*100}}]})
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    h = login(client); rid = run(client, h)
    out = call(client, rid, 'web_search', {'query': '化学教学资源'}, h)
    assert out['status'] == 'ok' and len(out['data']['summary']) == 400
    assert out['data']['candidate_only'] and out['data']['retrieved_at']
    assert 'answer' not in out['data']['items'][0] and 'SECRET' not in str(out)
    out = call(client, rid, 'search_exam_bank', {'keyword': '未知电化学资源'}, h)
    assert out['data']['tiers']['web'] == 'ok' and out['data']['external']['items']


def test_actual_chroma_embedding_protocol_and_current_content(client, monkeypatch):
    h = login(client); bank = new_bank(client, h)
    q = new_question(client, h, bank, '电子从还原剂转向氧化剂')
    for k, v in {'AGENT_EMBEDDING_BASE_URL': 'https://embedding.example/v1', 'AGENT_EMBEDDING_MODEL': 'test-vector', 'AGENT_EMBEDDING_API_KEY': 'SECRET-embedding'}.items():
        monkeypatch.setenv(k, v)
    original = httpx.Client
    captured = []
    def handler(request):
        body = json.loads(request.content); captured.extend(body['input'])
        assert 'answer' not in str(body)
        return httpx.Response(200, json={'data': [{'index': i, 'embedding': [1.0, 0.0, 0.1]} for i, _ in enumerate(body['input'])]})
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    out = call(client, run(client, h), 'search_exam_bank', {'keyword': '氧化还原本质'}, h)
    assert out['data']['tiers']['vector'] == 'ok', out
    assert any(r['question_id'] == q['question_id'] and r['match'] == 'vector' for r in out['data']['items'])
    assert any('电子从还原剂' in text for text in captured)
    # Old vectors are never returned as current content after an edit.
    assert client.put(f"/api/workbench/questions/{q['question_id']}", headers=h,
        json={**draft(content='新版本电子守恒'), 'bank_id': bank, 'confirm_review': True}).status_code == 200
    out = call(client, run(client, h), 'search_exam_bank', {'keyword': '氧化还原本质'}, h)
    assert '电子从还原剂' not in str(out) and '新版本电子守恒' in str(out)


def test_variant_duplicate_and_invalid_requirements(client, monkeypatch):
    h = login(client); bank = new_bank(client, h)
    q = new_question(client, h, bank, '判断电子转移方向')
    rid = run(client, h)
    model_http(monkeypatch, [draft(content=q['content'])])
    out = call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应'], 'variant_qid': q['question_id']}, h)
    assert out['status'] == 'unavailable' and not out['data']['drafts']
    assert call(client, rid, 'generate_questions', {'knowledge_points': ['错误知识点'], 'variant_qid': q['question_id']}, h)['status'] == 'error'


def test_expired_run_revoked_credentials_and_schema_upgrade(client, engine, seeded):
    h = login(client); rid = run(client, h)
    with Session(engine) as db:
        assert db.execute(text('PRAGMA foreign_key_check')).all() == []
        expected_head = ScriptDirectory.from_config(migration_config(str(engine.url))).get_current_head()
        assert db.execute(text('SELECT version_num FROM alembic_version')).scalar() == expected_head
        db.get(ToolRun, rid).expires_at = utcnow()-timedelta(seconds=1)
        db.commit()
    call(client, rid, 'list_banks', {}, h, expected=409)
    rid = run(client, h)
    with Session(engine) as db:
        db.get(Account, seeded['accounts']['teacher']).token_version += 1
        db.commit()
    call(client, rid, 'list_banks', {}, h, expected=401)


def test_formula_normalization_is_idempotent_and_preserves_structures():
    text = 'H2O、CO2、Fe(OH)3；$H2→H2↑$；SMILES: CCO；`CO2`；<smiles>CO2</smiles>'
    result = normalize(text)
    assert '$H_{2}O$' in result and '$Fe(OH)_{3}$' in result
    assert r'\rightarrow' in result and r'\uparrow' in result
    assert 'SMILES: CCO；`CO2`；<smiles>CO2</smiles>' in result
    assert normalize(result) == result


def test_identity_revoked_during_model_does_not_persist_late_success(client, engine, seeded, monkeypatch):
    h = login(client); rid = run(client, h)
    original = httpx.Client
    def handler(request):
        with Session(engine) as db:
            db.get(Account, seeded['accounts']['teacher']).status = 'disabled'
            db.commit()
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(draft())}}]})
    monkeypatch.setenv('LLM_BASE_URL', 'https://model.example/v1')
    monkeypatch.setenv('LLM_MODEL', 'fixture')
    monkeypatch.setenv('LLM_API_KEY', 'SECRET-model')
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    call(client, rid, 'generate_questions', {'knowledge_points': ['氧化还原反应']}, h, expected=401)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ToolDraft)) == 0


def test_multiple_search_routes_deduplicate_and_keep_available_results(client, monkeypatch):
    monkeypatch.setenv('AGENT_SEARCH_PROVIDERS_JSON', json.dumps([
        {'url': 'https://first.example/search', 'api_key_env': 'SEARCH_FIXTURE_KEY'},
        {'url': 'https://second.example/search', 'api_key_env': 'SEARCH_FIXTURE_KEY'},
        {'url': 'https://failed.example/search', 'api_key_env': 'SEARCH_FIXTURE_KEY'}]))
    monkeypatch.setenv('SEARCH_FIXTURE_KEY', 'SECRET')
    monkeypatch.setattr(retrieval, 'public_url', lambda u: isinstance(u, str) and u.startswith('https://'))
    original = httpx.Client
    def handler(request):
        if request.url.host == 'failed.example':
            return httpx.Response(503)
        return httpx.Response(200, json={'items': [{'title': '资源', 'url': 'https://resource.example/same', 'snippet': '公开资料'}]})
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(transport=httpx.MockTransport(handler)))
    h = login(client)
    out = call(client, run(client, h), 'web_search', {'query': '化学资源搜索'}, h)
    assert out['status'] == 'partial'  # Sources survive absent summary model.
    assert len(out['data']['items']) == 1
    assert out['data']['providers'] == {'search-1': 'ok', 'search-2': 'ok', 'search-3': 'unavailable'}
