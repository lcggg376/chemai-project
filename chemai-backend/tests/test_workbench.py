import json
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Question
from app.audit import audit_question, atoms
from test_auth import client, seeded, settings, login


def draft(**changes):
    return {"content":"下列关于氧化还原反应的说法正确的是", "question_type":"choice", "options":["转移电子", "无电子转移", "总是放热", "总是吸热"], "answer":"A", "analysis":"氧化还原反应的本质是电子转移。", "difficulty":"medium", "knowledge_points":["氧化还原反应"], **changes}


def save_data(client, headers, **changes):
    bank=client.post('/api/exam-banks', headers=headers, json={"name":"工作台题库"}).json()
    return {**draft(),"bank_id":bank['bank_id'],"confirm_review":True,**changes}


def test_crud_and_isolation(client):
    h=login(client)
    data=save_data(client,h)
    response=client.post('/api/workbench/questions', headers=h, json=data)
    assert response.status_code==201, response.text
    q=response.json()
    assert q['source']=='manual' and q['audit_status']=='warning'
    assert q['created_at'] and len(q['audit_report'])==6
    for who, status in [('student',403),('parent',403),('colleague',404),('teacher2',404)]:
        other=login(client,who)
        assert client.put(f"/api/workbench/questions/{q['question_id']}",headers=other,json=data).status_code==status
        assert client.delete(f"/api/workbench/questions/{q['question_id']}",headers=other).status_code==status
    assert client.get('/api/workbench/questions',headers=login(client,'colleague')).json()['total']==0
    listing=client.get('/api/workbench/questions?q=氧化还原&difficulty=medium&source=manual',headers=h).json()
    assert any(r['question_id']==q['question_id'] for r in listing['items'])
    data['knowledge_points']=['仅存在于标签中的知识点']
    assert client.put(f"/api/workbench/questions/{q['question_id']}",headers=h,json=data).status_code==200
    assert client.get('/api/workbench/questions?q=仅存在于标签',headers=h).json()['total']==1
    assert client.get('/api/workbench/questions?q=%25',headers=h).json()['total']==0
    data['content']='修改后的题干'
    assert client.put(f"/api/workbench/questions/{q['question_id']}",headers=h,json=data).json()['content']==data['content']
    assert client.delete(f"/api/workbench/questions/{q['question_id']}",headers=h).status_code==204


def test_review_and_server_reaudit(client):
    h=login(client)
    data=save_data(client,h,confirm_review=False)
    assert client.post('/api/workbench/questions',headers=h,json=data).status_code==409
    data.update(confirm_review=True,content='反应 Fe + O2 -> Fe2O3')
    response=client.post('/api/workbench/questions',headers=h,json=data)
    assert response.status_code==409 and response.json()['detail']['audit_report']['overall']=='blocked'
    data['content']='反应 4Fe + 3O2 -> 2Fe2O3'
    q=client.post('/api/workbench/questions',headers=h,json=data).json()
    assert q['audit_report']['coefficient']['status']=='passed'
    data['content']='反应 H2 + O2 -> H2O'
    assert client.put(f"/api/workbench/questions/{q['question_id']}",headers=h,json=data).status_code==409
    rows=client.get('/api/workbench/questions?q=4Fe',headers=h).json()['items']
    assert rows[0]['content']=='反应 4Fe + 3O2 -> 2Fe2O3'


@pytest.mark.parametrize('change',[{'content':' '},{'options':['a','b']},{'answer':'AB'},{'knowledge_points':[' ']},{'knowledge_points':[]},{'audit_status':'passed'},{'source':'ai'}])
def test_validation(client, change):
    h=login(client)
    data=save_data(client,h,**change)
    assert client.post('/api/workbench/questions',headers=h,json=data).status_code==422


def test_cross_owner_bank_and_referenced_delete(client, seeded):
    h=login(client)
    bank=client.get('/api/exam-banks',headers=login(client,'colleague')).json()
    foreign=client.post('/api/exam-banks',headers=login(client,'colleague'),json={'name':'别人的题库'}).json()
    assert client.post('/api/workbench/questions',headers=h,json={**draft(),'bank_id':foreign['bank_id'],'confirm_review':True}).status_code==404
    rows=client.get('/api/workbench/questions',headers=h).json()['items']
    assert client.delete('/api/workbench/questions/'+str(rows[0]['question_id']),headers=h).status_code==409


def test_ai_config_failure(client, monkeypatch):
    monkeypatch.delenv('LLM_API_KEY',raising=False)
    assert client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['氧化还原反应']}).status_code==503


def test_ai_draft_and_provenance(client, monkeypatch, engine):
    for k,v in [('LLM_API_KEY','test-key'),('LLM_BASE_URL','https://test.invalid/v1'),('LLM_MODEL','test')]: monkeypatch.setenv(k,v)
    class Result:
        def raise_for_status(self): pass
        def json(self): return {'choices':[{'message':{'content':json.dumps(draft())}}]}
    monkeypatch.setattr('app.workbench.httpx.post',lambda *a,**kw:Result())
    h=login(client)
    before=client.get('/api/workbench/questions',headers=h).json()['total']
    response=client.post('/api/workbench/generate',headers=h,json={'knowledge_points':['氧化还原反应']})
    assert response.status_code==200,response.text
    generated=response.json()
    assert client.get('/api/workbench/questions',headers=h).json()['total']==before
    data=save_data(client,h,draft_token=generated['draft_token'])
    result=client.post('/api/workbench/questions',headers=h,json=data)
    assert result.status_code==201 and result.json()['source']=='ai'
    data['draft_token']='forged'
    assert client.post('/api/workbench/questions',headers=h,json=data).status_code==422
    other=login(client,'colleague')
    data=save_data(client,other,draft_token=generated['draft_token'])
    assert client.post('/api/workbench/questions',headers=other,json=data).status_code==422


def test_ai_invalid_and_blocked(client,monkeypatch):
    for k in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL'): monkeypatch.setenv(k,'test')
    class Result:
        def raise_for_status(self): pass
        def json(self): return {'choices':[{'message':{'content':json.dumps(draft(content='H2 + O2 -> H2O'))}}]}
    monkeypatch.setattr('app.workbench.httpx.post',lambda *a,**kw:Result())
    assert client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['配平']}).status_code==422
    monkeypatch.setattr(Result,'json',lambda self: {'invalid':'response'})
    assert client.post('/api/workbench/generate',headers=login(client),json={'knowledge_points':['配平']}).status_code==502


@pytest.mark.parametrize('equation', ['2H2 + O2 -> 2H2O', '$2H_2 + O_2 \\rightarrow 2H_2O$', '$\\ce{Ca(OH)2 + 2HCl -> CaCl2 + 2H2O}$', '2H₂ + O₂ → 2H₂O'])
def test_balance_formats(equation):
    assert audit_question(equation)['coefficient']['status']=='passed'


def test_conservative_coverage():
    assert atoms('Al2(SO4)3')=={'Al':2,'S':3,'O':12}
    assert audit_question('$Fe^{3+} + e^- \\rightarrow Fe^{2+}$')['coefficient']['status']=='warning'
    assert audit_question('没有方程式')['overall']=='warning'
    assert audit_question('Fe + O2 -> Fe2O3')['overall']=='blocked'


def test_html_and_api_auth(client):
    assert client.get('/workbench').status_code in (200,503)
    assert client.get('/api/workbench/questions').status_code==401
