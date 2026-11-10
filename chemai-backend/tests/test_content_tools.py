"""Actual authenticated content tools, durable turns and formal-data boundaries."""
import asyncio
import json
from datetime import timedelta
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.auth import load_principal
from app.database import utcnow, make_session_factory
from app.models import Student, StudentAnswer, Diagnosis, ExamRecord, TeacherClassSubject
from app.student_models import StudentRun, StudentMessage, StudentConversation, StudentPlan
from app.ocr_models import OCRAction, OCRPublication, OCRPage, OCRJob
from app.parent_models import NotificationEvent, WeeklyReport
from app.agent import tools, runtime, provider
from app.agent.content_models import TutoringState, SessionSummary, ContentPreview
from app.agent.tools import content_contracts as c, tutoring, memory_reports
from app.agent.tools.content_access import StudentContext
from app.services.agent_equations import balance
from app.services import student_tasks, ocr_agent
from test_auth import seeded, settings, login
from test_student import client, drain
from test_question_bank_tools import run, call, model_http


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_STORAGE_DIR', str(tmp_path/'agent'))
    monkeypatch.setenv('OCR_STORAGE_DIR', str(tmp_path/'ocr'))
    for name in ('LLM_API_KEY', 'LLM_MODEL', 'LLM_BASE_URL', 'AGENT_PROVIDERS_JSON', 'BAIDU_OCR_API_KEY', 'BAIDU_OCR_SECRET_KEY'):
        monkeypatch.delenv(name, raising=False)
    provider._health.clear()


@pytest.mark.parametrize('equation,expected', [('H2+O2->H2O', [2,1,2]), ('Fe+O2=Fe2O3',[4,3,2]), ('Al+HCl->AlCl3+H2',[2,6,2,3]), ('Ca(OH)2+HCl->CaCl2+H2O',[1,2,1,2])])
def test_exact_balance_and_audit(equation, expected):
    out = balance(equation)
    assert out['coefficients'] == expected, out
    assert out['atom_counts']['left'] == out['atom_counts']['right']
    assert out['audit']['overall'] != 'passed'


@pytest.mark.parametrize('value', ['Fe^2+ + Cl- -> FeCl2', 'H2+O2->', 'H2->CO2', 'H2+O2->H2O+H2O2', 'Ca(OH2->CaO', '水H2+O2->H2O'])
def test_balance_rejects_partial_or_ambiguous(value):
    assert balance(value)['state'] == 'insufficient_evidence'


def test_content_role_contracts_and_no_profile_writer(client):
    from app.agent.tools.teacher import catalog
    from app.agent.tools.content_registry import TOOLS
    for role in ('Teacher', 'Tutor', 'Parent'):
        actual = {r['name'] for r in catalog(role)}
        assert actual & TOOLS.keys() == {name for name, t in TOOLS.items() if role in t[3]}
    assert 'update_student_profile' not in {r['function']['name'] for r in tools.schemas()}
    h = login(client); rid = run(client, h)
    assert 'simulate_experiment' in {r['name'] for r in client.get('/api/agent/tools?persona=Tutor',headers=h).json()['tools']}
    assert call(client, rid, 'balance_equation', {'equation': 'H2+O2->H2O'}, h)['data']['coefficients'] == [2,1,2]
    assert call(client, rid, 'chemistry_tutor', {'query':'化学','role':'Teacher'}, h)['status'] == 'invalid_arguments'
    assert call(client, rid, 'save_grading_results', {'batch_id':1,'expected_revision':0,'sheets':[],'approve':True}, h)['status'] == 'invalid_arguments'
    p = login(client, 'parent')
    assert client.get('/api/agent/tools?persona=Tutor',headers=p).status_code==403
    prid = client.post('/api/agent/tool-runs', headers=p,json={}).json()['run_id']
    call(client, prid, 'memory_teacher_get', {}, p, expected=403)


def test_teacher_content_generation_and_models_are_honest(client, monkeypatch):
    h = login(client); rid = run(client,h)
    requests = model_http(monkeypatch, [{'text':'先从粒子观念设计教学活动。','next_question':''},
        {'explanation':'物质的量用于描述粒子的集体数量。','examples':['像一打表示十二个。'],'check_question':'你觉得它是在数哪种粒子？'}])
    out = call(client,rid,'chemistry_tutor',{'query':'物质的量教研'},h)
    assert out['status']=='ok' and out['data']['mode']=='Teacher' and out['data']['canonical_text']
    out = call(client,rid,'explain_concept',{'concept':'物质的量'},h)
    assert out['status']=='ok' and out['data']['check_question']
    assert len(requests)==2
    assert call(client,rid,'draw_molecule',{'formula':'C2H6O'},h)['status']=='needs_selection'
    assert len(requests)==2
    monkeypatch.delenv('LLM_API_KEY')
    assert call(client,run(client,h),'explain_concept',{'concept':'电离'},h)['status'] != 'ok'


def student_turn(db, seeded, cid=None, text_value='题目：水的化学式', state='running'):
    aid=seeded['accounts']['student']
    if cid is None:
        conv=StudentConversation(account_id=aid,title='四步辅导');db.add(conv);db.flush();cid=conv.conversation_id
    run_obj=StudentRun(account_id=aid,conversation_id=cid,kind='chat',request_key=uuid4().hex,request_hash=uuid4().hex,
        payload={'text':text_value},state=state,token='test-token',auth_version=0)
    db.add(run_obj);db.flush()
    db.add(StudentMessage(account_id=aid,conversation_id=cid,run_id=run_obj.run_id,role='user',text=text_value));db.commit()
    return run_obj


class JSONModel:
    def __init__(self, value): self.value=value;self.calls=0
    def complete(self,*args):
        self.calls+=1
        return {'content':json.dumps(self.value,ensure_ascii=False)}


def test_four_steps_real_turn_versions_and_no_formal_updates(client, engine, seeded):
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['student'])
        before=db.get(Student,seeded['student']).barrier_profile
        obj=student_turn(db,seeded)
        ctx=StudentContext(db,user,JSONModel({}),run_id=obj.run_id)
        first=tutoring.step_by_step_solve(ctx,c.Step(problem='水的化学式是什么？',subject='general'))
        assert first['step']==1 and ctx.model.calls==0
        assert tutoring.step_by_step_solve(ctx,c.Step(tutoring_id=first['tutoring_id']))['revision']==1
        previous=first
        for n in range(3):
            obj.state='succeeded';db.commit()
            obj=student_turn(db,seeded,obj.conversation_id,'我认为先确认题目条件')
            ctx=StudentContext(db,user,JSONModel({'feedback':'这一步思路清楚。','next_question':'下一步你准备检查什么？','advance':True}),run_id=obj.run_id)
            args=c.Step(tutoring_id=first['tutoring_id'],expected_revision=previous['revision'],student_input='先确认题目条件')
            previous=tutoring.step_by_step_solve(ctx,args)
            assert previous['step']==n+2
        obj.state='succeeded';db.commit()
        obj=student_turn(db,seeded,obj.conversation_id,'我已检查单位')
        ctx=StudentContext(db,user,JSONModel({'feedback':'自检依据清楚。','next_question':'还想讨论什么？','advance':True}),run_id=obj.run_id)
        completed=tutoring.step_by_step_solve(ctx,c.Step(tutoring_id=first['tutoring_id'],expected_revision=previous['revision'],student_input='已检查单位'))
        assert completed['completed'] and not completed['waiting_for_student']
        assert db.get(Student,seeded['student']).barrier_profile==before
        assert db.scalar(select(func.count()).select_from(StudentAnswer))==2
        with pytest.raises(Exception) as error:
            tutoring.step_by_step_solve(ctx,c.Step(tutoring_id=first['tutoring_id'],problem='另一题'))
        assert error.value.status_code==409


def test_summary_is_owned_bounded_and_never_profile(client, engine, seeded):
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['student'])
        old=student_turn(db,seeded,text_value='我化学都不会'+'讨论离子方程式'*30,state='succeeded')
        obj=student_turn(db,seeded,cid=old.conversation_id,text_value='总结')
        ctx=StudentContext(db,user,JSONModel({'summary':'讨论了离子方程式，仍需明确离子拆分依据。','topics':['离子方程式'],'unresolved':['可拆物质判断']}),run_id=obj.run_id)
        args=c.Summary(source_kind='student_conversation',source_id=str(obj.conversation_id))
        before=db.get(Student,seeded['student']).barrier_profile
        result=memory_reports.summarize_session(ctx,args)
        assert result['truncated'] and len(result['summary'])<=200
        assert memory_reports.summarize_session(ctx,args)['summary_id']==result['summary_id']
        assert ctx.model.calls==1
        assert db.get(Student,seeded['student']).barrier_profile==before
        other=StudentContext(db,load_principal(db,seeded['accounts']['other']),None)
        with pytest.raises(Exception):memory_reports.read_summary(other,result['summary_id'])
        conv=db.get(StudentConversation,obj.conversation_id);conv.deleted=1;db.commit()
        with pytest.raises(Exception):memory_reports.read_summary(StudentContext(db,user,None),result['summary_id'])


def test_student_and_teacher_memory_scope_cache_and_no_model(client,engine,seeded,monkeypatch):
    h=login(client);rid=run(client,h)
    out=call(client,rid,'memory_teacher_get',{},h)
    assert out['status']=='ok' and out['data']['configured'] is False
    call(client,run(client,h),'memory_teacher_get',{'teacher_id':999},h,expected=404)
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['student'])
        ctx=StudentContext(db,user,None)
        out=memory_reports.memory_student_get(ctx,c.Memory())
        assert len(out['diagnoses'])<=5 and out['active_plan'] is None
        assert out['cache_status']=='ok'
        monkeypatch.setattr(memory_reports.memory,'exchange',lambda *a: (_ for _ in ()).throw(OSError('fixture disk')))
        assert memory_reports.memory_student_get(ctx,c.Memory())['cache_status']=='database_fallback'
        with pytest.raises(Exception): memory_reports.memory_student_get(ctx,c.Memory(student_id=seeded['other']))


def test_report_preview_no_notifications_and_stale_basis(client,engine,seeded,monkeypatch):
    h=login(client)
    # Give the existing record an actual completed last-week window.
    with Session(engine) as db:
        r=db.scalar(select(ExamRecord).where(ExamRecord.student_id==seeded['student']))
        monday=parent_week()
        r.completed_at=monday+timedelta(days=1);r.taken_at=r.completed_at;db.commit()
        before=db.scalar(select(func.count()).select_from(NotificationEvent))
    model_http(monkeypatch,[{'summary':'本周已有正式学习记录，可以围绕薄弱知识点少量巩固。','detail':'先检查思路，再核对条件。','suggestions':['复习化学式。']}])
    rid=run(client,h)
    result=call(client,rid,'generate_parent_report',{'student_id':seeded['student']},h)
    assert result['status']=='ok',result
    assert result['data']['preview_only'] and not result['data']['sent']
    pid=result['data']['preview_id']
    assert client.get('/api/agent/content-previews/'+pid,headers=h).status_code==200
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(NotificationEvent))==before
        assert db.scalar(select(func.count()).select_from(WeeklyReport))==0
        answer=db.scalar(select(StudentAnswer));answer.score=0;db.commit()
    assert client.get('/api/agent/content-previews/'+pid,headers=h).status_code==409


def parent_week():
    from app.services.parent_evidence import week_window
    return week_window()[0]


def test_actual_student_sse_steps_forced_summary_and_reconnect(client,engine,monkeypatch):
    requests=[]
    class Scripted:
        def __init__(self,*a):pass
        def complete(self,messages,schemas=None):
            requests.append(messages)
            if schemas is not None:
                prefix='本人对话辅导状态（仅ID/版本元数据）：'
                state=json.loads(next(m['content'][len(prefix):] for m in messages if m['content'].startswith(prefix)))
                args={'problem':'已知水的摩尔质量，如何判断使用哪个公式？','subject':'stoichiometry'}
                if state:
                    args.update(tutoring_id=state[0]['tutoring_id'],expected_revision=state[0]['revision'],student_input=messages[-2]['content'])
                return {'tool_calls':[{'function':{'name':'step_by_step_solve','arguments':json.dumps(args)}}]}
            if '"summary"' in messages[0]['content']:
                return {'content':json.dumps({'summary':'讨论了化学计量的已知量与公式选择，下一步需自检单位。','topics':['化学计量'],'unresolved':['单位自检']},ensure_ascii=False)}
            return {'content':json.dumps({'feedback':'这一步说出了依据。','next_question':'你会怎样检查下一步的条件？','advance':True},ensure_ascii=False)}
        def stream(self,*args):
            raise AssertionError('canonical辅导结果不能再次模型改写')
    monkeypatch.setattr(runtime,'Model',Scripted)
    h=login(client,'student')
    cid=client.post('/api/student/conversations',headers=h,json={'title':'四步实际SSE'}).json()['conversation_id']
    for n in range(4):
        res=client.post(f'/api/student/conversations/{cid}/messages',headers=h,json={'text':'我先看已知质量与单位'+str(n),'request_key':uuid4().hex})
        assert res.status_code==202,res.text
        drain(engine)
        history=client.get(f'/api/student/conversations/{cid}',headers=h).json()
        assert history['runs'][-1]['state']=='succeeded',history
        data=history['tool_invocations'][-1]['result']
        assert data['step']==n+1
        assert history['messages'][-1]['text']==data['canonical_text']
        rid=res.json()['run_id']
        stream=client.get(f'/api/student/chat-runs/{rid}/events',headers=h).text
        assert 'event: text_delta' in stream and 'event: tool_result' in stream
        assert 'event: text_delta' not in client.get(f'/api/student/chat-runs/{rid}/events?after={history["event_cursors"][str(rid)]}',headers=h).text
    res=client.post(f'/api/student/conversations/{cid}/messages',headers=h,json={'text':'总结','request_key':uuid4().hex,'tool_intent':'summarize_session'})
    drain(engine)
    history=client.get(f'/api/student/conversations/{cid}',headers=h).json()
    assert history['runs'][-1]['state']=='succeeded',history
    assert history['tool_invocations'][-1]['name']=='summarize_session'
    summary=history['tool_invocations'][-1]['result']
    assert summary['summary_id'] and '不写入学生画像' not in history['messages'][-1]['text']
    assert client.get('/api/agent/session-summaries/'+summary['summary_id'],headers=h).status_code==200
    assert client.delete('/api/student/conversations/'+str(cid),headers=h).status_code==204
    assert client.get('/api/agent/session-summaries/'+summary['summary_id'],headers=h).status_code==404


def test_late_model_after_cancellation_cannot_advance(engine,seeded):
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['student'])
        obj=student_turn(db,seeded)
        ctx=StudentContext(db,user,JSONModel({}),run_id=obj.run_id)
        first=tutoring.step_by_step_solve(ctx,c.Step(problem='求物质的量'))
        obj.state='succeeded';db.commit()
        obj=student_turn(db,seeded,obj.conversation_id,'我会先看单位')
        class CancelModel:
            def complete(self,*a):
                with Session(engine) as other:
                    other.get(StudentRun,obj.run_id).state='cancelled';other.commit()
                return {'content':json.dumps({'feedback':'好','next_question':'下一步呢？','advance':True})}
        ctx=StudentContext(db,user,CancelModel(),run_id=obj.run_id)
        with pytest.raises(InterruptedError):tutoring.step_by_step_solve(ctx,c.Step(tutoring_id=first['tutoring_id'],expected_revision=1,student_input='先看单位'))
        db.rollback()
        assert db.get(TutoringState,first['tutoring_id']).revision==1


def test_experiment_molecule_and_student_lengths(engine,seeded):
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['student'])
        exp={'purpose':'观察教学现象','apparatus':['试管'],'steps':['确认条件'],'observations':['讨论反应现象'],
             'equations':[],'principle':'先核对条件','safety':'不在家复现危险实验','key_points':['物质性质']}
        ctx=StudentContext(db,user,JSONModel(exp))
        result=tutoring.simulate_experiment(ctx,c.Experiment(query='课堂实验'))
        assert result['teaching_simulation'] and '非实际' in result['canonical_text']
        ctx.model=JSONModel({'clarification':'请先说明实验温度和反应条件。'})
        assert tutoring.simulate_experiment(ctx,c.Experiment(experiment_name='条件不明的反应'))['state']=='insufficient_evidence'
        ctx.model=JSONModel({'name':'乙醇','formula':'C2H6O','description':'碳碳相连并连接羟基。','ambiguities':[]})
        assert tutoring.draw_molecule(ctx,c.Molecule(name='乙醇',formula='C2H6O'))['needs_review']
        with pytest.raises(ValueError):tutoring.draw_molecule(ctx,c.Molecule(name='水',formula='H2O'))
        ctx.model=JSONModel({'text':'超'*501,'next_question':'你怎么想？'})
        with pytest.raises(ValueError):tutoring.chemistry_tutor(ctx,c.TutorInput(query='物质的量'))


def test_recent_five_formal_memory_active_only_and_parent_epoch(client,engine,seeded):
    with Session(engine) as db:
        original=db.scalar(select(ExamRecord).where(ExamRecord.student_id==seeded['student']))
        original.completed_at=utcnow()-timedelta(days=10)
        for n in range(2,8):
            record=ExamRecord(student_id=seeded['student'],paper_id=seeded['paper'],class_id=seeded['class'],attempt_number=n,taken_at=utcnow()-timedelta(days=9-n),completed_at=utcnow()-timedelta(days=9-n))
            db.add(record);db.flush()
            db.add(Diagnosis(student_id=seeded['student'],record_id=record.record_id,barrier_profile={'concept':.3,'reading':.2,'expression':.5},weak_knowledge_points=[],suggestions=[]))
        for state in ('draft','active'):
            r=StudentRun(account_id=seeded['accounts']['student'],kind='plan',request_key=uuid4().hex,request_hash='h',state='succeeded',payload={});db.add(r);db.flush()
            db.add(StudentPlan(account_id=seeded['accounts']['student'],run_id=r.run_id,state=state,basis={},basis_hash='h',content={'title':state,'tasks':[]}))
        db.commit()
        ctx=StudentContext(db,load_principal(db,seeded['accounts']['student']),None)
        result=memory_reports.memory_student_get(ctx,c.Memory())
        assert len(result['diagnoses'])==5
        assert result['active_plan']['title']=='active'
        assert result['profile']['legacy_schema']=='legacy-three-v1'
        plan=db.get(StudentPlan,result['active_plan']['plan_id']);plan.state='archived';db.commit()
        fresh=memory_reports.memory_student_get(ctx,c.Memory())
        assert fresh['active_plan'] is None and fresh['basis_hash']!=result['basis_hash']
    h=login(client,'parent');rid=client.post('/api/agent/tool-runs',headers=h,json={}).json()['run_id']
    out=call(client,rid,'memory_student_get',{'student_id':seeded['student']},h,key='memory')
    assert len(out['data']['diagnoses'])==5
    assert 'student_answer' not in str(out)
    from app.models import StudentParentBinding
    with Session(engine) as db:
        b=db.get(StudentParentBinding,seeded['binding']);b.status='inactive';b.access_epoch+=1;db.commit()
    call(client,rid,'memory_student_get',{'student_id':seeded['student']},h,key='memory',expected=404)


def test_saved_teacher_preferences_projection_and_preview_numeric_failure(client,engine,seeded,monkeypatch):
    from app.agent.storage import root
    async def save():
        from langgraph.store.sqlite.aio import AsyncSqliteStore
        async with AsyncSqliteStore.from_conn_string(str(root()/'memory.sqlite')) as store:
            await store.aput(('school',str(seeded_school()),'teacher',str(seeded['teacher_id'])),'preferences',{
                'teaching_style':'提问引导','difficulty_preference':'medium','api_key':'SECRET',
                'class_config':{str(seeded['class']):{'difficulty':'easy','secret':'PRIVATE'},'999':{'difficulty':'hard'}}})
    def seeded_school():
        with Session(engine) as db:return db.get(Student,seeded['student']).school_id
    asyncio.run(save())
    h=login(client);out=call(client,run(client,h),'memory_teacher_get',{},h)
    assert out['data']['configured'] and out['data']['teaching_style']=='提问引导'
    assert 'SECRET' not in str(out) and 'PRIVATE' not in str(out) and '999' not in str(out)
    with Session(engine) as db:
        record=db.scalar(select(ExamRecord).where(ExamRecord.student_id==seeded['student']))
        record.taken_at=record.completed_at=parent_week()+timedelta(days=1);db.commit()
    model_http(monkeypatch,[{'summary':'本周完成999题，提升99%。','detail':'','suggestions':[]}])
    out=call(client,run(client,h),'weekly_digest',{'student_id':seeded['student']},h)
    assert out['status']=='unavailable' and out['data']['facts'] and not out['data']['preview_id']


def test_unopened_current_question_only_prompts_without_model(client,engine,seeded):
    from test_practice import start, run_jobs, seed_choices
    seed_choices(engine,seeded)
    session=start(client,seeded,count=1);run_jobs(engine)
    state=client.get('/api/practice/sessions/'+str(session['session_id']),headers=login(client,'student')).json()
    item=state['items'][0]
    with Session(engine) as db:
        ctx=StudentContext(db,load_principal(db,seeded['accounts']['student']),JSONModel({}),
            reference={'mode':'adaptive','session_id':session['session_id'],'item_id':item['item_id']})
        out=tutoring.chemistry_tutor(ctx,c.TutorInput(query='请直接告诉我答案'))
        assert out['waiting_for_student'] and ctx.model.calls==0
        assert out['source']['answer_open'] is False and 'question' not in out['source']


def test_empty_and_invalid_summary_never_persist_fake_success(engine,seeded):
    with Session(engine) as db:
        user=load_principal(db,seeded['accounts']['student'])
        obj=student_turn(db,seeded,text_value='总结')
        ctx=StudentContext(db,user,JSONModel({}),run_id=obj.run_id)
        args=c.Summary(source_kind='student_conversation',source_id=str(obj.conversation_id))
        assert memory_reports.summarize_session(ctx,args)['state']=='insufficient_evidence'
        assert ctx.model.calls==0
        obj.state='succeeded';db.commit()
        new=student_turn(db,seeded,obj.conversation_id,'再总结')
        ctx=StudentContext(db,user,JSONModel({'summary':'超'*201,'topics':[],'unresolved':[]}),run_id=new.run_id)
        with pytest.raises(ValueError):memory_reports.summarize_session(ctx,args)
        assert db.scalar(select(func.count()).select_from(SessionSummary))==0


def test_digest_complete_beijing_week_boundaries_and_student_scope(engine,seeded,monkeypatch):
    from datetime import datetime, timezone
    from app.services import parent_evidence
    monkeypatch.setattr(parent_evidence,'utcnow',lambda:datetime(2026,11,10,12,tzinfo=timezone.utc))
    start,end=parent_evidence.week_window()
    with Session(engine) as db:
        record=db.scalar(select(ExamRecord).where(ExamRecord.student_id==seeded['student']))
        record.taken_at=record.completed_at=end;db.commit()
        ctx=StudentContext(db,load_principal(db,seeded['accounts']['student']),JSONModel({'summary':'依据正式记录先巩固化学式。','detail':'','suggestions':[]}))
        args=c.Weekly(week_start='2026-11-02')
        assert memory_reports.preview(ctx,args)['state']=='insufficient_evidence'
        assert ctx.model.calls==0
        record.taken_at=record.completed_at=start;db.commit()
        result=memory_reports.preview(ctx,args)
        assert result['state']=='ready' and result['facts']['sample_count']==1
        assert result['period']['start']=='2026-11-02T00:00:00+08:00'
        assert result['period']['end_exclusive']=='2026-11-09T00:00:00+08:00'
        assert result['scope']['student_id']==seeded['student']
        with pytest.raises(Exception):memory_reports.preview(ctx,c.Weekly(student_id=seeded['other'],week_start='2026-11-02'))
