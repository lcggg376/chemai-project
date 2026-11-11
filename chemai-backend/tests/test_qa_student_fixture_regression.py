"""Regression: ISSUE-001, /qa 2026-11-11; report: qa-artifacts/agent-qa-20261111/report.md."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx


def test_student_fixture_completes_guarded_react_conversation():
    backend = Path(__file__).resolve().parents[1]
    database = backend.parent / 'qa-artifacts' / 'student' / f'qa-regression-{uuid4().hex}.db'
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    env = os.environ.copy()
    for key in ('LLM_API_KEY', 'LLM_BASE_URL', 'LLM_MODEL', 'AGENT_PROVIDERS_JSON',
                'AGENT_EMBEDDING_BASE_URL', 'AGENT_EMBEDDING_API_KEY', 'STUDENT_SEARCH_BASE_URL',
                'STUDENT_SEARCH_API_KEY', 'BAIDU_OCR_API_KEY', 'BAIDU_OCR_SECRET_KEY'):
        env.pop(key, None)
    process = subprocess.Popen([sys.executable, 'scripts/student_demo.py', '--database', str(database),
                                '--port', str(port)], cwd=backend, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=3, trust_env=False) as client:
            deadline = time.monotonic() + 45
            while True:
                try:
                    response = client.get('/student/login')
                    if response.status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                assert process.poll() is None and time.monotonic() < deadline
                time.sleep(.2)
            assert response.headers['x-student-demo'] == 'fixture'
            token = client.post('/api/auth/login', data={'username': 'student-demo',
                                'password': 'Student-QA-2026!'}).json()['access_token']
            headers = {'Authorization': 'Bearer ' + token}
            cid = client.post('/api/student/conversations', headers=headers,
                              json={'title': '合成回归'}).json()['conversation_id']
            run = client.post(f'/api/student/conversations/{cid}/messages', headers=headers,
                              json={'text': '看看我的薄弱点，再推荐练习。', 'request_key': uuid4().hex})
            assert run.status_code == 202
            while True:
                history = client.get(f'/api/student/conversations/{cid}', headers=headers).json()
                if history['runs'][-1]['state'] not in ('pending', 'running'):
                    break
                assert time.monotonic() < deadline
                time.sleep(.2)
            assert history['runs'][-1]['state'] == 'succeeded'
            assert [row['name'] for row in history['tool_invocations']] == ['diagnose_weakness', 'recommend_practice']
            assert '题目里有哪些已知条件' in history['messages'][-1]['text']
    finally:
        process.terminate()
        process.wait(timeout=10)
