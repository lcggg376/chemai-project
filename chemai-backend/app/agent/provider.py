"""Compatible HTTP providers with bounded failover before any public text."""
import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlparse
import httpx
from .audit import logger


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    api_key: str

    @property
    def fingerprint(self):
        return hashlib.sha256(repr(self).encode()).hexdigest()


def providers():
    rows = []
    if all(os.getenv(k) for k in ('LLM_BASE_URL', 'LLM_MODEL', 'LLM_API_KEY')):
        rows.append(Provider('primary', os.environ['LLM_BASE_URL'], os.environ['LLM_MODEL'], os.environ['LLM_API_KEY']))
    try:
        for r in json.loads(os.getenv('AGENT_PROVIDERS_JSON', '[]')):
            key = os.getenv(r['api_key_env'], '')
            if key:
                rows.append(Provider(r['name'], r['base_url'], r['model'], key))
    except (KeyError, TypeError, ValueError):
        raise ValueError('Agent供应商配置格式无效') from None
    if len(rows) > 5 or any(not isinstance(p.name, str) or len(p.name) > 80 or
            urlparse(p.base_url).scheme not in ('https', 'http') or urlparse(p.base_url).username for p in rows):
        raise ValueError('Agent供应商配置无效')
    return rows


def options(p):
    # DeepSeek defaults to thinking for current models. Tool turns then require
    # reasoning passback; use non-thinking mode so internal traces never enter
    # our retained messages, public events or database.
    return {'thinking': {'type': 'disabled'}} if urlparse(p.base_url).hostname == 'api.deepseek.com' else {}


_health = {}
_lock = threading.Lock()


def state(p):
    with _lock:
        return dict(_health.get(p.fingerprint, {'failures': 0, 'open_until': 0, 'status': 'unknown'}))


def record(p, ok, code=None):
    with _lock:
        row = _health.setdefault(p.fingerprint, {'failures': 0, 'open_until': 0, 'status': 'unknown'})
        row.update(status='healthy' if ok else 'unhealthy', checked_at=time.time(), error_code=code)
        row['failures'] = 0 if ok else row['failures']+1
        row['open_until'] = 0 if ok else time.monotonic()+60 if row['failures'] >= 3 else 0


def health(probe=False):
    result = []
    for p in providers():
        if probe:
            try:
                with httpx.Client(timeout=3, follow_redirects=False) as c:
                    r = c.get(p.base_url.rstrip('/')+'/models', headers={'Authorization': 'Bearer '+p.api_key})
                    r.raise_for_status()
                record(p, True)
            except httpx.HTTPError:
                record(p, False, 'probe_failed')
        row = state(p)
        result.append({'name': p.name, 'status': row['status'], 'failures': row['failures'],
                       'circuit_open': row['open_until'] > time.monotonic(), 'checked_at': row.get('checked_at')})
    return result


class Budget:
    def __init__(self, check=lambda: None):
        self.deadline = time.monotonic()+120
        self.requests, self.bytes = 0, 0
        self.check = check

    def tick(self):
        self.check()
        if time.monotonic() >= self.deadline:
            raise ValueError('回答超时，请重试')

    def request(self, final=False):
        self.tick()
        if self.requests >= (10 if final else 9):
            raise ValueError('模型调用预算已用完，请缩小问题范围')
        self.requests += 1

    def count(self, value):
        self.bytes += len(value.encode('utf-8'))
        self.tick()
        if self.bytes > 500000:
            raise ValueError('模型响应超出长度限制')


class ProtocolError(ValueError):
    pass


class Model:
    def __init__(self, budget=None, run_id=None):
        self.budget = budget or Budget()
        self.run_id = run_id

    def _candidates(self):
        rows = [p for p in providers() if state(p)['open_until'] <= time.monotonic()]
        if not rows:
            raise ValueError('AI服务尚未配置或暂无健康供应商，可稍后重试')
        return rows

    def _failure(self, p, error):
        code = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else 'connection'
        record(p, False, code)
        logger().emit(run_id=self.run_id, event='provider_failover', provider=p.name, code=code)

    def complete(self, messages, tools=None):
        for p in self._candidates():
            self.budget.request()
            body = {'model': p.model, 'messages': messages, 'max_tokens': 2000, 'stream': False, **options(p)}
            if tools:
                body.update(tools=tools, tool_choice='auto')
            try:
                with httpx.Client(timeout=httpx.Timeout(min(30, self.budget.deadline-time.monotonic()), connect=10), follow_redirects=False) as c:
                    with c.stream('POST', p.base_url.rstrip('/')+'/chat/completions',
                                  headers={'Authorization': 'Bearer '+p.api_key}, json=body) as r:
                        r.raise_for_status()
                        data = bytearray()
                        for part in r.iter_bytes():
                            self.budget.count(part.decode('utf-8', errors='replace'))
                            data.extend(part)
                raw = json.loads(data)
                choice = raw['choices'][0]
                if choice.get('finish_reason') not in ('stop', 'tool_calls'):
                    raise ProtocolError('AI决策未完整返回')
                msg = choice['message']
                # Retain only the public protocol fields, never reasoning_content.
                result = {'role': 'assistant', 'content': msg.get('content') or ''}
                if msg.get('tool_calls'):
                    result['tool_calls'] = msg['tool_calls']
                record(p, True)
                return result
            except (httpx.HTTPError, ProtocolError, KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
                self._failure(p, e)
        raise ValueError('所有AI供应商均未能返回有效工具决策，请重试')

    def stream(self, messages):
        emitted = False
        for p in self._candidates():
            self.budget.request(final=True)
            try:
                with httpx.Client(timeout=httpx.Timeout(min(30, self.budget.deadline-time.monotonic()), connect=10), follow_redirects=False) as c:
                    with c.stream('POST', p.base_url.rstrip('/')+'/chat/completions',
                        headers={'Authorization': 'Bearer '+p.api_key}, json={
                            'model': p.model, 'messages': messages, 'stream': True, 'max_tokens': 2000, **options(p)}) as r:
                        r.raise_for_status()
                        for line in r.iter_lines():
                            self.budget.count(line)
                            if not line.startswith('data:'):
                                continue
                            payload = line[5:].strip()
                            if payload == '[DONE]':
                                if not emitted:
                                    raise ProtocolError('AI未返回正文')
                                record(p, True)
                                return
                            for choice in json.loads(payload).get('choices', []):
                                if choice.get('finish_reason') in ('length', 'content_filter'):
                                    raise ProtocolError('AI回复未完整返回')
                                delta = choice.get('delta', {})
                                if delta.get('tool_calls'):
                                    raise ProtocolError('最终回复不允许调用工具')
                                content = delta.get('content')
                                if content:
                                    if not isinstance(content, str):
                                        raise ProtocolError('AI正文格式无效')
                                    emitted = True
                                    yield content
                        raise ProtocolError('AI连接提前结束')
            except (httpx.HTTPError, ProtocolError, KeyError, TypeError, json.JSONDecodeError) as e:
                self._failure(p, e)
                if emitted:
                    raise ValueError('回答连接中断，已有文字保留为未完成，请明确重试') from None
        raise ValueError('所有AI供应商暂不可用，请重试')
