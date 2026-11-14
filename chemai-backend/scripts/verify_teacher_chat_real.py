"""Synthetic-only real provider quality probe for an isolated demo server."""
import json,time,uuid
from pathlib import Path
import httpx
out=Path(__file__).resolve().parents[2]/'qa-artifacts/teacher-chat/real.json'
with httpx.Client(base_url='http://127.0.0.1:18770',timeout=20) as c:
    assert c.get('/teacher/chat').headers.get('x-student-demo')=='real'
    auth=c.post('/api/auth/login',data={'username':'teacher-demo','password':'Student-QA-2026!'});auth.raise_for_status()
    c.headers['Authorization']='Bearer '+auth.json()['access_token']
    cid=c.post('/api/teacher/chat/conversations',json={'request_key':str(uuid.uuid4())}).json()['conversation_id']
    results=[]
    for text in ('详细解释锌与稀盐酸反应的氧化还原过程，写出方程式','为什么？','如何安排一天的备课时间？'):
        sent=c.post(f'/api/teacher/chat/conversations/{cid}/messages',json={'text':text,'request_key':str(uuid.uuid4())});sent.raise_for_status()
        rid=sent.json()['run_id'];deadline=time.monotonic()+150
        while time.monotonic()<deadline:
            data=c.get(f'/api/teacher/chat/conversations/{cid}').json()
            if data['latest']['state'] not in ('queued','running'):break
            time.sleep(1)
        run=data['latest'];answer=next(m['text'] for m in data['messages'] if m['message_id']==run['answer_id'])
        results.append({'input':text,'state':run['state'],'error':run['error'],'reply':answer})
        out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(results[-1],ensure_ascii=False),flush=True)
