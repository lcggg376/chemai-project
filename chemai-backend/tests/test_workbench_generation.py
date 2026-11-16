"""Regressions from real DeepSeek generation returning only reasoning tokens."""
import json
import httpx
import pytest
from test_auth import client, seeded, settings, login
from test_workbench import draft


@pytest.mark.parametrize('base,model,thinking', [
    ('https://api.deepseek.com', 'deepseek-flash', True),
    ('https://api.deepseek.com/v1', 'deepseek-v4-pro', True),
    ('https://other.example/v1', 'deepseek-flash', False),
    ('https://api.deepseek.com.other.example/v1', 'deepseek-flash', False),
])
def test_generation_reserves_output_for_question_on_current_deepseek(client, monkeypatch, base, model, thinking):
    for k,v in {'LLM_API_KEY':'test','LLM_BASE_URL':base,'LLM_MODEL':model}.items(): monkeypatch.setenv(k,v)
    def post(url, **kwargs):
        body = kwargs['json']
        assert body['response_format'] == {'type': 'json_object'}
        assert body.get('thinking') == ({'type': 'disabled'} if thinking else None)
        # Simulate the observed provider behavior if thinking was left enabled:
        # all 3000 tokens go to reasoning and final content is empty.
        cut = thinking and body.get('thinking') != {'type': 'disabled'}
        return httpx.Response(200, request=httpx.Request('POST', url), json={'choices':[{
            'finish_reason': 'length' if cut else 'stop',
            'message': {'content': '' if cut else json.dumps(draft())}}]})
    monkeypatch.setattr('app.workbench.httpx.post', post)
    response = client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['盐类水解']})
    assert response.status_code == 200, response.text
    assert response.json()['draft']['knowledge_points'] == ['盐类水解']


def test_truncated_json_is_never_accepted_as_a_complete_question(client, monkeypatch):
    for k in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL'): monkeypatch.setenv(k,'test')
    monkeypatch.setattr('app.workbench.httpx.post', lambda url,**kw: httpx.Response(200,
        request=httpx.Request('POST',url), json={'choices':[{'finish_reason':'length',
            'message':{'content':json.dumps(draft())}}]}))
    result=client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['盐类水解']})
    assert result.status_code == 502 and '截断' in result.json()['detail']
    assert 'draft_token' not in result.json()


def test_generation_timeout_has_actionable_message_without_provider_secrets(client, monkeypatch, caplog):
    for k in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL'): monkeypatch.setenv(k,'test')
    def timeout(*args,**kwargs): raise httpx.ReadTimeout('private provider detail')
    monkeypatch.setattr('app.workbench.httpx.post',timeout)
    result=client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['盐类水解']})
    assert result.status_code == 502 and '超时' in result.json()['detail']
    assert 'private provider detail' not in result.text and 'private provider detail' not in caplog.text
