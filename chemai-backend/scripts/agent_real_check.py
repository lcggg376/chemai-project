"""Run one real model tutoring request against explicitly synthetic QA data."""
import argparse
import json
import os
import sys
from pathlib import Path
import secrets
from dotenv import dotenv_values

backend=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(backend))
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.auth import AuthSettings
from app.database import make_engine, make_session_factory
from app.student_models import StudentRun, StudentToolInvocation
from app.services.student_tasks import process_one
from main import create_app

parser=argparse.ArgumentParser()
parser.add_argument('--database',type=Path,required=True)
parser.add_argument('--preview',action='store_true',help='Write a reviewable request preview; no external requests')
args=parser.parse_args()
path=args.database.resolve()
if not path.is_relative_to((backend.parent/'qa-artifacts/student').resolve()) or not path.with_suffix('.ids.json').is_file():
    parser.error('Only an existing, marked synthetic student QA database is allowed')
for k,v in dotenv_values(backend/'.env').items():
    if v and not os.getenv(k): os.environ[k]=v
os.environ['AGENT_STORAGE_DIR']=str(path.parent/(path.stem+'-real-agent'))
engine=make_engine('sqlite:///'+path.as_posix())
if args.preview:
    from app.agent import runtime, provider
    class Preview:
        def __init__(self,*args): pass
        def complete(self,messages,tools=None):
            targets=[{'name':p.name,'base_url':p.base_url,'model':p.model} for p in provider.providers()]
            target=path.parent/'agent-react/external-request-preview.json'
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps({'targets':targets,'messages':messages,
                'tool_names':[t['function']['name'] for t in tools or []],
                'data_scope':'Only synthetic student-demo data in this explicitly marked QA database'},ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'preview_path':str(target),'targets':targets},ensure_ascii=True))
            raise ValueError('仅生成请求预览，未发起外部调用')
    runtime.Model=Preview
with TestClient(create_app(AuthSettings(secrets.token_hex(32)),engine,diagnosis_worker=False,practice_worker=False,
                           student_worker=False,parent_worker=False)) as client:
    login=client.post('/api/auth/login',data={'username':'student-demo','password':'Student-QA-2026!'})
    login.raise_for_status();headers={'Authorization':'Bearer '+login.json()['access_token']}
    cid=client.post('/api/student/conversations',headers=headers,json={'title':'真实模型合成数据验收'}).json()['conversation_id']
    sent=client.post(f'/api/student/conversations/{cid}/messages',headers=headers,json={
        'text':'请先调用diagnose_weakness读取我的正式学情，再根据实际结果调用recommend_practice推荐练习。不要编造数据，最后用一个问题引导我继续学习。',
        'request_key':'real-agent-'+secrets.token_hex(12)})
    sent.raise_for_status();rid=sent.json()['run_id']
    factory=make_session_factory(engine)
    # Process all prior pending synthetic tasks, then the explicitly requested real run.
    for _ in range(20):
        with Session(engine) as db:
            state=db.get(StudentRun,rid).state
        if state not in ('pending','running'):break
        process_one(factory)
    with Session(engine) as db:
        run=db.get(StudentRun,rid)
        calls=list(db.scalars(select(StudentToolInvocation).where(StudentToolInvocation.run_id==rid)))
        result={'state':run.state,'error':run.error,'metrics':run.result,
                'tools':[{'name':c.name,'status':(c.result or {}).get('status')} for c in calls],
                'synthetic_database':path.name,'run_id':rid}
    target=path.parent/'agent-react/real-model.json';target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=True))
engine.dispose()
