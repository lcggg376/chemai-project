"""Review scheduling, trusted grades, variants, replay, ownership and migration."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import secrets
import pytest
from sqlalchemy import select, func, inspect
from sqlalchemy.orm import Session
from alembic import command
from app.database import utcnow, make_engine
from app.models import WrongBook, ReviewPlan, Question
from app.practice_models import PracticeItem, PracticeAnswer, PracticeSession
from app.review_models import ReviewEvent, ReinforcementLink
from app.services import spaced_review as review, adaptive_practice as practice
from app.services.wrong_question_training import validate_variant
from app.question_contracts import QuestionData
from test_practice import client, seeded, settings, seed_choices, start, run_jobs, get_session, submit
from test_auth import login
from conftest import migration_config


def wrong_choice(client,engine,seeded):
    seed_choices(engine,seeded)
    obj=start(client,seeded,count=1);run_jobs(engine)
    result=submit(client,get_session(client,obj),'B')
    assert result.status_code==200,result.text
    rows=client.get('/api/wrong-questions',headers=login(client,'student')).json()['items']
    assert len(rows)==1
    return rows[0]


def action(row):
    return {'expected_revision':row['revision'],'request_key':secrets.token_hex(12)}


def plan_row(client):
    return client.get('/api/review/due',headers=login(client,'student')).json()['items'][0]


@pytest.mark.parametrize('level,correct,streak,started,expected,days',[
    (0,True,0,False,0,1),(0,True,1,True,1,3),(1,True,2,True,5,None),
    (3,False,2,True,2,7),(0,False,2,True,0,1),(3,True,0,True,4,30),(4,True,0,True,4,30)])
def test_transition_table(level,correct,streak,started,expected,days):
    now=datetime(2026,11,8,tzinfo=timezone.utc)
    state=dict(review_level=level,consecutive_correct=streak,consecutive_errors=0,started=started)
    result=review.transition(state,correct,now)
    assert result['review_level']==expected
    assert result['next_review_at']==(now+timedelta(days=days) if days else None)
    assert result['consecutive_correct']==(streak+1 if correct else 0)


def test_three_due_correct_hide_answers_and_history(client,engine,seeded,monkeypatch):
    row=wrong_choice(client,engine,seeded)
    now=utcnow()+timedelta(minutes=1)
    monkeypatch.setattr(review,'utcnow',lambda:now)
    h=login(client,'student')
    for attempt,days in enumerate((1,3,None)):
        row=plan_row(client)
        assert 'answer' not in row['question'] and 'response' not in row
        body=action(row)
        url=f"/api/review/plans/{row['plan_id']}/start"
        response=client.post(url,headers=h,json=body)
        assert response.status_code==200,response.text
        obj=response.json()
        assert 'answer' not in obj['items'][0]['question']
        assert client.post(url,headers=h,json=body).json()['session_id']==obj['session_id']
        response=submit(client,obj)
        assert response.status_code==200,response.text
        assert response.json()['items'][0]['question']['answer']=='A'
        detail=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
        assert detail['consecutive_correct']==attempt+1
        if days:
            assert datetime.fromisoformat(detail['next_review_at'])==now+timedelta(days=days)
            assert client.post(url,headers=h,json=action(detail)).status_code==409
            now+=timedelta(days=days,seconds=1)
        else:
            assert detail['is_mastered'] and detail['mastery_source']=='spaced_review'
            assert detail['next_review_at'] is None
    assert client.get('/api/wrong-questions',headers=h).json()['items']==[]
    assert len(client.get('/api/wrong-questions?mastered=true',headers=h).json()['items'])==1
    history=client.get(f"/api/review/plans/{row['plan_id']}/history",headers=h).json()
    assert sum(e['kind']=='review' for e in history['items'])==3


def test_review_error_and_manual_pending_do_not_reopen(client,engine,seeded):
    row=wrong_choice(client,engine,seeded)
    h=login(client,'student')
    obj=client.post(f"/api/review/plans/{row['plan_id']}/start",headers=h,json=action(row)).json()
    response=submit(client,obj,'B')
    assert response.status_code==200,response.text
    r=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert r['consecutive_correct']==0 and r['review_level']==0 and r['error_count']==2
    body=action(r);url=f"/api/wrong-questions/{r['wrong_id']}/master"
    assert client.post(url,headers=h,json=body).status_code==200
    assert client.post(url,headers=h,json=body).status_code==200
    with Session(engine) as db:
        assert len(db.scalars(select(ReviewEvent).where(ReviewEvent.kind=='manual')).all())==1


def test_reinforcement_three_full_scores_and_new_cycle(client,engine,seeded,monkeypatch):
    row=wrong_choice(client,engine,seeded);h=login(client,'student')
    obj=client.post(f"/api/wrong-questions/{row['wrong_id']}/training",headers=h,json=action(row)).json()
    n=0
    def model(kind,payload):
        nonlocal n
        n+=1
        return {'content':f'变式情境{n}：水分子组成选择', 'question_type':'choice','options':['正确','干扰一','干扰二','干扰三'],
            'answer':'A','analysis':'根据组成判断。','difficulty':payload['difficulty'],'knowledge_points':payload['knowledge_points']},'test'
    monkeypatch.setattr(practice,'call_model',model)
    for i in range(3):
        run_jobs(engine);obj=get_session(client,obj)
        for job in obj['jobs']:
            if job['state']=='awaiting_review':
                response=client.post(f"/api/practice/jobs/{job['job_id']}/approve",headers=login(client),
                    json={'confirm':True,'reason':'核对变式情境、答案与解析'})
                assert response.status_code==200,response.text
                obj=response.json()
        assert obj['items'],obj['jobs']
        assert obj['mode']=='reinforcement' and obj['items'][-1]['reason']['actual_difficulty']==row['question']['difficulty']
        response=submit(client,obj)
        assert response.status_code==200,response.text
        obj=response.json()
        if i<2:
            assert client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()['is_mastered'] is False
            obj=client.post(f"/api/practice/sessions/{obj['session_id']}/next",headers=h,json={'expected_revision':obj['revision']}).json()
    detail=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert detail['mastery_source']=='training'
    # A new independent wrong answer on the original reopens the plan, preserving completion history.
    with Session(engine) as db:
        s=db.scalar(select(PracticeSession).where(PracticeSession.mode=='adaptive'))
        item=db.scalar(select(PracticeItem).where(PracticeItem.session_id==s.session_id))
        q=db.get(Question,item.question_id)
        other=PracticeSession(school_id=s.school_id,student_id=s.student_id,teacher_id=s.teacher_id,mode='adaptive',
            config=s.config,target_count=1,request_key=secrets.token_hex(12),request_hash='x')
        db.add(other);db.flush()
        new=practice.add_item(db,other,q,{'knowledge_point':'化学式','difficulty':q.difficulty},'test')
        answer=db.scalar(select(PracticeAnswer).where(PracticeAnswer.item_id==new.item_id))
        answer.submitted_at=utcnow();answer.submitted={'answer':'B'}
        practice.confirm(db,other,new,answer,0,'');db.commit()
    detail=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert not detail['is_mastered'] and detail['cycle']==1 and detail['consecutive_correct']==0


def test_notebook_permissions_blocked_and_summary(client,engine,seeded):
    row=wrong_choice(client,engine,seeded)
    for who in ('other','student2','teacher2','colleague','parent'):
        assert client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=login(client,who)).status_code in (403,404)
    assert client.post(f"/api/wrong-questions/{row['wrong_id']}/master",headers=login(client),json=action(row)).status_code==403
    with Session(engine) as db:
        db.get(Question,row['question_id']).audit_status='blocked';db.commit()
    h=login(client,'student')
    detail=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert detail['question']=={} and not detail['available']
    stats=client.get('/api/review/summary',headers=h).json()
    assert stats['due']==0 and stats['unavailable']==1


def test_migration_round_trip(tmp_path):
    url='sqlite:///'+(tmp_path/'migration.db').as_posix();config=migration_config(url)
    command.upgrade(config,'0005');command.upgrade(config,'head')
    engine=make_engine(url)
    assert 'review_events' in inspect(engine).get_table_names();engine.dispose()
    command.downgrade(config,'0005');command.upgrade(config,'head')


def test_variant_duplicate_rejected():
    raw=dict(content='原题：水？',question_type='choice',options=['a','b','c','d'],answer='A',analysis='解析',difficulty='medium',knowledge_points=['化学式'])
    draft=QuestionData.model_validate(raw)
    with pytest.raises(ValueError):
        validate_variant(draft,{'variant_source':raw,'existing_variants':[],'knowledge_points':['化学式']})


def test_exam_sync_idempotent_and_correction(client,engine,seeded):
    from app.models import ExamRecord
    with Session(engine) as db:
        record=db.get(ExamRecord,1);record.completed_at=utcnow()
        review.sync_exam(db,record);db.commit()
        wrong=db.scalar(select(WrongBook));assert wrong.error_count==1
        review.sync_exam(db,record);db.commit()
        assert wrong.error_count==1
        answer=record.answers[0];answer.score=answer.paper_question.max_score;answer.is_correct=True
        review.sync_exam(db,record);db.commit()
        assert wrong.error_count==0 and wrong.is_mastered
        assert db.scalar(select(ReviewPlan)).mastery_source=='correction'


def test_subjective_review_pending_manual_and_regrade(client,engine,seeded,monkeypatch):
    # Establish a subjective error through the same teacher confirmation API.
    obj=start(client,seeded,['fill_blank'],1);run_jobs(engine);obj=submit(client,get_session(client,obj),'HO').json()
    def grade(obj,score,index=-1):
        a=obj['items'][index]
        response=client.put(f"/api/practice/answers/{a['answer_id']}/review",headers=login(client),
            json={'score':score,'reason':'核对标准答案','expected_revision':a['revision']})
        assert response.status_code==200,response.text
        return response.json()
    obj=grade(obj,0)
    row=plan_row(client);h=login(client,'student')
    pending=client.post(f"/api/review/plans/{row['plan_id']}/start",headers=h,json=action(row)).json()
    pending=submit(client,pending,'H2O').json()
    assert client.get('/api/review/summary',headers=h).json()['due']==0  # reserved by the pending answer
    unchanged=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert unchanged['consecutive_correct']==0 and unchanged['revision']==row['revision']
    assert client.post(f"/api/wrong-questions/{row['wrong_id']}/master",headers=h,json=action(unchanged)).status_code==200
    pending=grade(pending,0)
    final=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert final['is_mastered'] and final['mastery_source']=='manual'
    grade(pending,10)
    assert client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()['mastery_source']=='manual'


def test_review_replay_uses_original_time_and_preserves_later_manual(client,engine,seeded,monkeypatch):
    row=wrong_choice(client,engine,seeded)
    with Session(engine) as db:
        plan=db.get(ReviewPlan,row['plan_id'])
        first=utcnow();monkeypatch.setattr(review,'utcnow',lambda:first)
        review.append(db,plan,'review:unit-a',1,'review',{'correct':True,'cycle':0,'start_sequence':0})
        second=first+timedelta(days=1);monkeypatch.setattr(review,'utcnow',lambda:second)
        review.append(db,plan,'review:unit-b',1,'review',{'correct':True,'cycle':0,'start_sequence':999999})
        monkeypatch.setattr(review,'utcnow',lambda:second+timedelta(days=100))
        review.append(db,plan,'review:unit-a',2,'review',{'correct':False,'cycle':0,'start_sequence':0})
        assert plan.consecutive_correct==1
        assert plan.next_review_at==second+timedelta(days=3)
        review.append(db,plan,'manual:test',0,'manual',{})
        review.append(db,plan,'review:unit-a',3,'review',{'correct':True,'cycle':0,'start_sequence':0})
        assert plan.mastery_source=='manual'
        db.commit()


def test_concurrent_start_and_rollback(client,engine,seeded,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    row=wrong_choice(client,engine,seeded);h=login(client,'student')
    url=f"/api/review/plans/{row['plan_id']}/start"
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:client.post(url,headers=h,json=action(row)),range(2)))
    assert all(r.status_code==200 for r in results)
    assert results[0].json()['session_id']==results[1].json()['session_id']
    obj=results[0].json()
    old=review.replay
    def broken(*args,**kwargs):raise RuntimeError('synthetic rollback')
    monkeypatch.setattr(review,'replay',broken)
    with pytest.raises(RuntimeError):submit(client,obj)
    monkeypatch.setattr(review,'replay',old)
    with Session(engine) as db:
        a=db.get(PracticeAnswer,obj['items'][0]['answer_id']);assert a.submitted_at is None
    assert submit(client,obj).status_code==200


@pytest.mark.parametrize('kind',['fill_blank','calculation','experiment'])
def test_subjective_training_regrade_and_manual_source(client,engine,seeded,monkeypatch,kind):
    row=wrong_choice(client,engine,seeded)
    # Keep the same source identity but use a subjective source to exercise each renderer/grader contract.
    with Session(engine) as db:
        original=db.get(Question,row['question_id']);original.question_type=kind;original.options=None
        original.answer='H2O';db.commit()
        prior=db.scalar(select(PracticeItem).where(PracticeItem.question_id==original.question_id))
        prior.snapshot={**prior.snapshot,'question_type':kind,'options':None,'answer':'H2O'};db.commit()
    h=login(client,'student');obj=client.post(f"/api/wrong-questions/{row['wrong_id']}/training",headers=h,json=action(row)).json()
    n=0
    def model(operation,payload):
        nonlocal n
        if operation=='grade':return {'score':10,'feedback':'按标准答案建议满分，需教师核对。','basis':['标准答案']},'test'
        n+=1
        return {'content':f'变式情境{n}，说明水分子的组成。','question_type':kind,'options':None,'answer':'H2O',
            'analysis':'水由氢氧元素组成。','difficulty':payload['difficulty'],'knowledge_points':payload['knowledge_points']},'test'
    monkeypatch.setattr(practice,'call_model',model)
    for i in range(3):
        run_jobs(engine);obj=get_session(client,obj)
        for j in obj['jobs']:
            if j['state']=='awaiting_review':
                result=client.post(f"/api/practice/jobs/{j['job_id']}/approve",headers=login(client),json={'confirm':True,'reason':'核对题目'})
                assert result.status_code==200,result.text
                obj=result.json()
        obj=submit(client,obj,'H2O').json()
        if i<2:
            obj=client.post(f"/api/practice/sessions/{obj['session_id']}/next",headers=h,json={'expected_revision':obj['revision']}).json()
    run_jobs(engine);obj=get_session(client,obj)
    assert not client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()['is_mastered']
    def grade(index,score):
        nonlocal obj
        a=obj['items'][index]
        result=client.put(f"/api/practice/answers/{a['answer_id']}/review",headers=login(client),json={'score':score,'reason':'复核','expected_revision':a['revision']})
        assert result.status_code==200,result.text
        obj=result.json()
    for i in range(3):grade(i,10)
    assert obj['review_result']['mastery_source']=='training'
    grade(0,5)
    detail=client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()
    assert not detail['is_mastered'] and detail['consecutive_correct']==0
    assert client.post(f"/api/wrong-questions/{row['wrong_id']}/master",headers=h,json=action(detail)).status_code==200
    grade(0,10)
    assert obj['review_result']['mastery_source']=='manual'
    grade(0,2)
    assert obj['review_result']['mastery_source']=='manual'


def test_populated_migration_preserves_history(engine,seeded):
    from sqlalchemy import text
    url=str(engine.url);config=migration_config(url)
    command.downgrade(config,'0005')
    with engine.begin() as conn:
        stamp='2026-10-01 00:00:00.000000'
        conn.execute(text('''INSERT INTO wrong_books(school_id,student_id,question_id,error_count,is_mastered,created_at,updated_at)
          SELECT school_id,:student,question_id,7,0,:t,:t FROM questions WHERE question_id=1'''),{'student':seeded['student'],'t':stamp})
        conn.execute(text('''INSERT INTO review_plans(wrong_id,review_level,status,first_review_at,next_review_at,
          consecutive_correct,consecutive_errors,history,created_at,updated_at) VALUES
          (1,3,'pending',:t,:t,1,0,:h,:t,:t)'''),{'t':stamp,'h':'[{"level":2,"reviewed_at":"2026-09-30T00:00:00Z","is_correct":true}]'})
    command.upgrade(config,'head')
    with Session(engine) as db:
        wrong=db.get(WrongBook,1);plan=db.get(ReviewPlan,1)
        assert wrong.error_count==7 and plan.review_level==3 and plan.consecutive_correct==1
        assert plan.next_review_at==datetime(2026,10,1,tzinfo=timezone.utc)
        assert plan.history[0]['level']==2 and plan.baseline['review_level']==3


def test_training_failure_never_falls_back_to_original(client,engine,seeded):
    row=wrong_choice(client,engine,seeded);h=login(client,'student')
    obj=client.post(f"/api/wrong-questions/{row['wrong_id']}/training",headers=h,json=action(row)).json()
    run_jobs(engine);obj=get_session(client,obj)
    assert obj['items']==[] and obj['jobs'][0]['state']=='manual_required'
    assert not obj['review_result']['is_mastered']
    assert client.get(f"/api/wrong-questions/{row['wrong_id']}",headers=h).json()['error_count']==1


def test_immutable_events_and_teacher_reject(client,engine,seeded,monkeypatch):
    row=wrong_choice(client,engine,seeded)
    with Session(engine) as db:
        event=db.scalar(select(ReviewEvent));event.kind='manual'
        with pytest.raises(ValueError,match='只允许追加'):db.flush()
        db.rollback()
        db.delete(db.scalar(select(ReviewEvent)))
        with pytest.raises(ValueError,match='只允许追加'):db.flush()
        db.rollback()
    obj=client.post(f"/api/wrong-questions/{row['wrong_id']}/training",headers=login(client,'student'),json=action(row)).json()
    def model(kind,payload):
        return {'content':'独立变式：水分子的氢原子有几个？','question_type':'choice','options':['2','1','3','4'],
            'answer':'A','analysis':'根据水的组成判断。','knowledge_points':payload['knowledge_points'],'difficulty':payload['difficulty']},'test'
    monkeypatch.setattr(practice,'call_model',model)
    run_jobs(engine);obj=get_session(client,obj)
    job=obj['jobs'][0];assert job['state']=='awaiting_review'
    response=client.post(f"/api/practice/jobs/{job['job_id']}/reject",headers=login(client),json={'confirm':False,'reason':'需补充情境'})
    assert response.status_code==200,response.text
    assert response.json()['items']==[] and response.json()['jobs'][0]['state']=='manual_required'
    with Session(engine) as db:
        db.get(Question,row['question_id']).audit_status='blocked';db.commit()
    assert client.get(f"/api/practice/sessions/{obj['session_id']}",headers=login(client,'student')).status_code==409


def test_abandoned_review_releases_plan_without_advancing(client,engine,seeded):
    row=wrong_choice(client,engine,seeded);h=login(client,'student')
    url=f"/api/review/plans/{row['plan_id']}/start"
    first=client.post(url,headers=h,json=action(row)).json()
    response=client.post(f"/api/practice/sessions/{first['session_id']}/finish",headers=h,
        json={'expected_revision':first['revision']})
    assert response.status_code==200 and response.json()['state']=='ended_empty'
    assert client.get('/api/review/summary',headers=h).json()['due']==1
    second=client.post(url,headers=h,json=action(row))
    assert second.status_code==200 and second.json()['session_id']!=first['session_id']
    assert second.json()['review_result']['consecutive_correct']==0


def test_downgrade_refuses_new_review_history(client,engine,seeded):
    wrong_choice(client,engine,seeded)
    with pytest.raises(RuntimeError,match='不能无损降级'):
        command.downgrade(migration_config(str(engine.url)),'0005')
