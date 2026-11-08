"""Opt-in provider verification using synthetic test accounts and temporary SQLite only."""
import json
import os
from pathlib import Path
import secrets
import pytest
from fastapi.testclient import TestClient
from app.services import adaptive_practice as service
from app.database import make_session_factory
from main import create_app
from test_auth import seeded, settings, login
from test_practice import run_jobs


@pytest.mark.skipif(os.getenv('PRACTICE_REAL_VERIFY') != '1', reason='显式启用才调用真实模型')
def test_real_generation_grading_and_review(engine,seeded,settings):
    if not all(os.getenv(k) for k in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL')):
        pytest.skip('无真实模型配置')
    results=[]
    with TestClient(create_app(settings,engine,diagnosis_worker=False,practice_worker=False)) as client:
        student=login(client,'student');teacher=login(client)
        for kind in ['choice','fill_blank','calculation','experiment']:
            response=client.post('/api/practice/sessions',headers=student,json={
                'teacher_id':seeded['teacher_id'],'knowledge_points':['物质的量'],
                'question_types':[kind],'target_count':1,'request_key':secrets.token_hex(12)})
            assert response.status_code==201,response.text
            ident=response.json()['session_id']
            run_jobs(engine)
            obj=client.get(f'/api/practice/sessions/{ident}',headers=teacher).json()
            job=obj['jobs'][0]
            print('generation',kind,job['state'],job['error'])
            assert job['state'] in ('awaiting_review','completed'),job['error']
            if job['state']=='awaiting_review':
                response=client.post(f"/api/practice/jobs/{job['job_id']}/approve",headers=teacher,
                    json={'confirm':True,'reason':'隔离验收：人工核对题干、标准答案、解析及审核边界'})
                assert response.status_code==200,response.text
                obj=response.json()
            item=obj['items'][0]
            response=client.post(f"/api/practice/items/{item['item_id']}/submit",headers=student,json={
                'answer':item['question']['answer'],'process':'按照标准公式、单位及实验条件作答。',
                'request_key':secrets.token_hex(12),'expected_revision':obj['revision'],'draft_revision':item['draft_revision']})
            assert response.status_code==200,response.text
            if kind!='choice':
                run_jobs(engine)
                obj=client.get(f'/api/practice/sessions/{ident}',headers=teacher).json()
                item=obj['items'][0]
                assert item.get('ai_result'),obj['jobs']
                assert item['ai_result']['model']
                response=client.put(f"/api/practice/answers/{item['answer_id']}/review",headers=teacher,json={
                    'score':item['ai_score'],'reason':'隔离验证：教师依据标准答案确认建议分','feedback':'已复核本次作答。',
                    'expected_revision':item['revision']})
                assert response.status_code==200,response.text
            final=client.get(f'/api/practice/sessions/{ident}',headers=student).json()
            assert final['state']=='completed'
            results.append({'question_type':kind,'state':final['state'],'score':final['score'],
                'generation_audit':job['state'],'model':os.getenv('LLM_MODEL'),'synthetic_data_only':True})
    target=Path(__file__).resolve().parents[2]/'openspec/changes/add-adaptive-practice/evidence/real-model-result.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
