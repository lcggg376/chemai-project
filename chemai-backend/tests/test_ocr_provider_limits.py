"""Bounded paper extraction budgets; provider checks without network or database."""
import httpx
import pytest

from app.services import ocr_providers as providers


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv('LLM_API_KEY', 'test-placeholder')
    monkeypatch.setenv('LLM_BASE_URL', 'https://llm.example.invalid/v1')
    monkeypatch.setenv('LLM_MODEL', 'test-model')


def response(content='{"questions":[]}', *, finish='stop', status=200):
    return httpx.Response(status, request=httpx.Request('POST', 'https://llm.example.invalid/v1/chat/completions'),
                          json={'choices': [{'finish_reason': finish, 'message': {'content': content}}]})


@pytest.mark.parametrize('payload,paper', [({'purpose': 'question_paper'}, True),
    ({'purpose': 'answer_sheet'}, False), ({'question': 'grading payload'}, False),
    ({'message': 'tool planning payload'}, False)])
def test_only_paper_extraction_has_larger_bounded_budget_and_read_timeout(configured, monkeypatch, payload, paper):
    calls = []
    def post(url, **kwargs):
        calls.append(kwargs)
        return response()
    monkeypatch.setattr(providers.httpx, 'post', post)
    assert providers.model_json('test prompt', payload) == {'questions': []}
    assert len(calls) == 1  # No implicit provider retries.
    assert calls[0]['json']['max_tokens'] == (12000 if paper else 6000)
    if paper:
        timeout = calls[0]['timeout']
        assert (timeout.connect, timeout.read, timeout.write, timeout.pool) == (20, 120, 60, 60)
    else:
        assert calls[0]['timeout'] == 60


@pytest.mark.parametrize('purpose', ['question_paper', 'answer_sheet'])
def test_truncated_response_keeps_its_specific_error_even_when_content_is_valid_json(configured, monkeypatch, purpose):
    calls = []
    def post(*_, **kwargs):
        calls.append(kwargs)
        return response(finish='length')
    monkeypatch.setattr(providers.httpx, 'post', post)
    with pytest.raises(providers.ProviderError) as error:
        providers.model_json('test prompt', {'purpose': purpose})
    assert str(error.value) == 'llm_output_truncated'
    assert len(calls) == 1


@pytest.mark.parametrize('content,status', [('invalid json', 200), ('[]', 200), ('{}', 503)])
def test_other_provider_failures_keep_the_existing_generic_error(configured, monkeypatch, content, status):
    monkeypatch.setattr(providers.httpx, 'post', lambda *_, **__: response(content, status=status))
    with pytest.raises(providers.ProviderError) as error:
        providers.model_json('test prompt', {'purpose': 'question_paper'})
    assert str(error.value) == 'llm_failed_or_invalid_output'
