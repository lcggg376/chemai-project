"""Real graded evidence, tenant boundaries, daily recovery and warning races."""
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import select, func, inspect, text, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import load_principal
from app.database import utcnow, make_engine, make_session_factory
from app.models import (Student, ExamRecord, ExamPaper, ExamPaperQuestion, StudentAnswer,
                        TeacherClassSubject, AnswerDiagnosis, DiagnosisEvent, Account)
from app.practice_models import PracticeSession, PracticeItem, PracticeAnswer, PracticeJob
from app.analytics_models import WarningLog, WarningEvent, WarningCheckRun, WarningCheckResult
from app.services import learning_analytics as service, early_warning as warning
from app.dashboard_api import ProcessBody
from main import create_app
from test_auth import seeded, settings, login
from conftest import migration_config


@pytest.fixture
def client(engine, seeded, settings):
    with TestClient(create_app(settings, engine, diagnosis_worker=False, practice_worker=False, warning_worker=False)) as c:
        yield c


def add_exam(db, seeded, score, maximum=100, day=0, name='正式考试', student_id=None, source='monthly'):
    base = db.get(ExamPaper, seeded['paper'])
    original = base.items[0]
    paper = ExamPaper(class_id=base.class_id, teacher_id=base.teacher_id, school_id=base.school_id, name=name, type=source)
    db.add(paper)
    db.flush()
    item = ExamPaperQuestion(paper=paper, question_id=original.question_id, school_id=base.school_id,
        sort_order=1, max_score=maximum, snapshot=dict(original.snapshot))
    db.add(item)
    db.flush()
    record = ExamRecord(student_id=student_id or seeded['student'], class_id=base.class_id, paper=paper,
        completed_at=utcnow()-timedelta(days=day))
    db.add(record)
    db.flush()
    db.add(StudentAnswer(record=record, paper_question=item, student_answer='测试答案', is_correct=score == maximum, score=score))
    db.flush()
    return record


def add_practice(db, seeded, score=5, mode='review', state='completed', answer_state='confirmed'):
    student = db.get(Student, seeded['student'])
    snapshot = dict(db.get(ExamPaper, seeded['paper']).items[0].snapshot)
    obj = PracticeSession(student_id=student.student_id, teacher_id=seeded['teacher_id'], school_id=student.school_id,
        request_key=secrets.token_hex(12), request_hash='a'*64, config={}, target_count=1, mode=mode, state=state,
        ended_at=utcnow())
    db.add(obj)
    db.flush()
    item = PracticeItem(session_id=obj.session_id, question_id=db.get(ExamPaper, seeded['paper']).items[0].question_id,
        position=1, snapshot=snapshot, reason={}, state='available')
    db.add(item)
    db.flush()
    answer = PracticeAnswer(item_id=item.item_id, state=answer_state, score=score,
        submitted={'answer':'答案'}, submitted_at=utcnow()-timedelta(hours=1))
    db.add(answer)
    db.flush()
    return obj, answer


def principal(db, seeded):
    return load_principal(db, seeded['accounts']['teacher'])


def enqueue(engine, seeded, key=None):
    with Session(engine) as db:
        return warning.enqueue_manual(db, principal(db, seeded), seeded['class'], key or secrets.token_hex(12))[0]['run_id']


def test_dashboard_real_scores_heatmap_and_low_highlight(client, engine, seeded):
    with Session(engine) as db:
        add_exam(db, seeded, 29, 50, 2)
        add_exam(db, seeded, 59, 100, 1)
        db.commit()
    headers = login(client)
    body = client.get('/api/dashboard/', headers=headers).json()
    panel = body['panel']
    assert panel['overview']['exam_count'] == 2
    assert panel['overview']['total_students'] == 2
    assert panel['overview']['recent_exam_avg'] == 59
    assert panel['knowledge_points'][0]['score_rate'] == pytest.approx(88/150)
    assert len(panel['low_score_students']) == 1
    heatmap = client.get(f"/api/dashboard/class/{seeded['class']}/heatmap", headers=headers).json()
    assert heatmap['items'][0]['low_score']
    assert heatmap['items'][1]['cells']['化学式']['score_rate'] is None
    assert heatmap['items'][1]['cells']['化学式']['sample_count'] == 0
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(WarningLog)) == 0  # GET never checks/writes.


def test_last_five_exams_retake_and_sixty_boundary(client, engine, seeded):
    with Session(engine) as db:
        for i in range(6):
            record = add_exam(db, seeded, 50+i, day=7-i, name=f'考试{i}')
        latest = add_exam(db, seeded, 30, 50, 0)
        item = latest.paper.items[0]
        retry = ExamRecord(student_id=seeded['student'], class_id=seeded['class'], paper=latest.paper,
            attempt_number=2, completed_at=utcnow())
        db.add(retry)
        db.flush()
        db.add(StudentAnswer(record=retry, paper_question=item, student_answer='重考', is_correct=False, score=Decimal(30)))
        db.commit()
    panel = client.get('/api/dashboard/', headers=login(client)).json()['panel']
    assert len(panel['trend']) == 5
    assert panel['overview']['exam_count'] == 7
    assert panel['trend'][-1]['percent_score'] == 60
    assert not panel['low_score_students']
    assert panel['sources']['exam']['sample_count'] == 8


def test_sources_pending_revision_and_original_time(client, engine, seeded):
    with Session(engine) as db:
        _, a = add_practice(db, seeded, score=5)
        _, pending = add_practice(db, seeded, score=None, mode='adaptive', state='awaiting_review', answer_state='awaiting_review')
        db.commit()
        ident, time = a.answer_id, a.submitted_at.isoformat()
    url = f"/api/dashboard/class/{seeded['class']}/student/{seeded['student']}?source=review"
    first = client.get(url, headers=login(client)).json()
    assert first['sources']['review']['score_rate'] == .5 and first['sources']['review']['accuracy'] == 0
    assert first['pending_count'] == 1 and first['sources']['adaptive']['sample_count'] == 0
    with Session(engine) as db:
        answer = db.get(PracticeAnswer, ident)
        answer.score, answer.revision = 10, answer.revision+1
        db.commit()
    second = client.get(url, headers=login(client)).json()
    assert second['sources']['review']['accuracy'] == 1 and second['sources']['review']['sample_count'] == 1
    assert second['knowledge_points'][0]['last_answer_at'] == time
    activities = client.get(f"/api/dashboard/class/{seeded['class']}/student/{seeded['student']}/activities?limit=1", headers=login(client)).json()
    assert activities['next_cursor']
    next_page = client.get(f"/api/dashboard/class/{seeded['class']}/student/{seeded['student']}/activities?cursor={activities['next_cursor']}", headers=login(client)).json()
    assert next_page['items'][0]['key'] != activities['items'][0]['key']


@pytest.mark.parametrize('who,code', [('student',403), ('parent',403), ('teacher2',404), ('colleague',404)])
def test_dashboard_permission_boundaries(client, seeded, who, code):
    assert client.get(f"/api/dashboard/class/{seeded['class']}", headers=login(client,who)).status_code == code


def test_auth_empty_invalid_and_revocation(client, engine, seeded):
    assert client.get('/api/dashboard/').status_code == 401
    assert client.get('/api/dashboard/', headers=login(client,'colleague')).json()['panel'] is None
    headers = login(client)
    assert client.get('/api/dashboard/?source=unknown',headers=headers).status_code == 422
    assert client.get('/api/dashboard/?class_id=0',headers=headers).status_code == 422
    assert client.get(f"/api/dashboard/class/{seeded['class']}/student/{seeded['outside']}",headers=headers).status_code == 404
    with Session(engine) as db:
        db.execute(delete(TeacherClassSubject).where(TeacherClassSubject.teacher_id == seeded['teacher_id']))
        db.commit()
    assert client.get(f"/api/dashboard/class/{seeded['class']}",headers=headers).status_code == 404


def fake_record(score, possible=100, source='exam', age=0, errors=1, count=1):
    return {'key': f'{source}:{age}', 'earned':str(score),'possible':str(possible), 'score_rate':score/possible,
        'student_id':1, 'source':source, 'sample_count':count, 'error_count':errors,
        'time':utcnow()-timedelta(days=age), 'fingerprint':'a'*64}


class FakeEvidence:
    def __init__(self, records): self.records=records
    def student_exams(self, student_id): return [r for r in self.records if r['source']=='exam']
    def low_scores(self, student_id):
        exams=self.student_exams(student_id)[:2]
        return exams if len(exams)==2 and all(Decimal(r['earned'])/Decimal(r['possible'])<Decimal('.6') for r in exams) else []


@pytest.mark.parametrize('latest,previous,level', [(72,80,'warning'),(64,80,'critical'),(73,80,None),(0,0,None)])
def test_drop_exact_thresholds(latest,previous,level):
    now=utcnow()
    result=warning.evaluate(FakeEvidence([fake_record(latest),fake_record(previous,age=1)]),
        SimpleNamespace(student_id=1,created_at=now),now,now)['score_drop']
    assert result['active'] == (level is not None)
    if level: assert result['level']==level


@pytest.mark.parametrize('errors,total,level', [(1,1,'warning'),(5,10,'info'),(7,10,'warning'),(4,10,None)])
def test_error_thresholds_no_minimum(errors,total,level):
    now=utcnow()
    result=warning.evaluate(FakeEvidence([fake_record(0,source='review',errors=errors,count=total)]),
        SimpleNamespace(student_id=1,created_at=now),now,now)['high_error_rate']
    assert result['active'] == (level is not None)
    if level: assert result['level']==level


@pytest.mark.parametrize('hours,active', [(71.999,False),(72,True),(73,True)])
def test_no_activity_boundary(hours,active):
    now=utcnow()
    student=SimpleNamespace(student_id=1,created_at=now-timedelta(days=10))
    assert warning.evaluate(FakeEvidence([]),student,now-timedelta(hours=hours),now)['no_login']['active']==active
    assert warning.evaluate(FakeEvidence([]),student,None,now)['no_login']['active']


def test_four_rules_processing_dedup_recheck_and_get_readonly(client, engine, seeded):
    with Session(engine) as db:
        add_exam(db,seeded,50,100,5)
        add_exam(db,seeded,30,100,4)
        db.get(Student,seeded['student']).created_at=utcnow()-timedelta(days=20)
        db.commit()
    headers=login(client)
    body={'class_id':seeded['class'],'request_key':'manual-check-001'}
    response=client.post('/api/warning/check',headers=headers,json=body)
    assert response.status_code==202,response.text
    run=response.json()['items'][0]['run_id']
    assert client.post('/api/warning/check',headers=headers,json=body).json()['items'][0]['run_id']==run
    assert warning.process_job(make_session_factory(engine),run)
    items=client.get('/api/warning/pending',headers=headers).json()['items']
    assert {w['type'] for w in items}==set(warning.TITLES)
    assert len(items)==4
    obj=next(w for w in items if w['type']=='consecutive_low_score')
    action={'action':'processed','note':'已沟通','expected_revision':obj['revision'],'request_key':'process-001'}
    url=f"/api/warning/{obj['warning_id']}/process"
    assert client.put(url,headers=headers,json=action).status_code==200
    assert client.put(url,headers=headers,json=action).status_code==200
    assert client.put(url,headers=headers,json={**action,'action':'ignored','request_key':'process-002'}).status_code==409
    assert client.get('/api/warning/summary',headers=headers).json()['total']==3
    assert not warning.process_job(make_session_factory(engine),run)
    newrun=enqueue(engine,seeded)
    assert warning.process_job(make_session_factory(engine),newrun)
    assert client.get('/api/warning/summary',headers=headers).json()['total']==4
    history=client.get(f"/api/warning/student/{seeded['student']}",headers=headers).json()
    assert history['total']==5
    panel=client.get('/api/dashboard/',headers=headers).json()['panel']
    assert panel['low_score_students'] # Processing does not hide the current grade condition.
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PracticeJob))==0


def test_grade_correction_preserves_original_pending_evidence(engine, seeded):
    with Session(engine) as db:
        add_exam(db,seeded,40,day=2)
        record=add_exam(db,seeded,20,day=1)
        db.commit()
        record_id=record.record_id
    warning.process_job(make_session_factory(engine),enqueue(engine,seeded))
    with Session(engine) as db:
        row=db.get(ExamRecord,record_id).answers[0]
        row.score=100
        row.is_correct=True
        db.commit()
    warning.process_job(make_session_factory(engine),enqueue(engine,seeded))
    with Session(engine) as db:
        obj=db.scalar(select(WarningLog).where(WarningLog.type=='consecutive_low_score'))
        assert obj.status=='pending' and not obj.condition_active
        assert obj.original_evidence['active'] and not obj.current_evidence['active']
        assert db.scalar(select(WarningEvent).where(WarningEvent.kind=='condition_cleared'))


def test_daily_schedule_recovery_and_concurrent_pending(engine, seeded):
    factory=make_session_factory(engine)
    now=utcnow()
    assert warning.enqueue_daily(factory,now)==2 # Both seeded teachers have their own class.
    assert warning.enqueue_daily(factory,now)==0
    with Session(engine) as db:
        add_exam(db,seeded,40,day=2)
        add_exam(db,seeded,20,day=1)
        db.commit()
    a,b=enqueue(engine,seeded),enqueue(engine,seeded)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(pool.map(lambda i:warning.process_job(factory,i),(a,b)))
    with Session(engine) as db:
        rows=db.scalars(select(WarningLog).where(WarningLog.teacher_id==seeded['teacher_id'])).all()
        assert len(rows)==3
        lease=db.get(WarningCheckRun,a)
        lease.state,lease.lease_until='running',now-timedelta(seconds=1)
        lease.token='old'
        db.commit()
    assert warning.process_job(factory,a)
    with Session(engine) as db:
        assert db.get(WarningCheckRun,a).state=='completed'
        assert len(db.scalars(select(WarningLog)).all())==3
    assert warning.enqueue_daily(factory,now+timedelta(days=3))==2
    with Session(engine) as db:
        assert len({r.created_at.date() for r in db.scalars(select(WarningCheckRun).where(WarningCheckRun.origin=='daily'))})==2


def test_revoked_warning_and_task_hidden(client, engine, seeded):
    with Session(engine) as db:
        add_practice(db,seeded,0)
        db.commit()
    run=enqueue(engine,seeded)
    warning.process_job(make_session_factory(engine),run)
    headers=login(client)
    obj=client.get('/api/warning/pending',headers=headers).json()['items'][0]
    assert client.get(f"/api/warning/{obj['warning_id']}",headers=login(client,'colleague')).status_code==404
    with Session(engine) as db:
        db.execute(delete(TeacherClassSubject).where(TeacherClassSubject.teacher_id==seeded['teacher_id']))
        db.commit()
    assert client.get('/api/warning/summary',headers=headers).json()['total']==0
    assert client.get(f"/api/warning/check/{run}",headers=headers).status_code==404
    assert client.get(f"/api/warning/{obj['warning_id']}",headers=headers).status_code==404


def test_diagnosis_scoped_valid_and_teacher_override(client, engine, seeded):
    from app.services.diagnosis import answer_fingerprint
    with Session(engine) as db:
        record=add_exam(db,seeded,0)
        answer=record.answers[0]
        db.add(AnswerDiagnosis(answer_id=answer.answer_id,fingerprint=answer_fingerprint(answer),
            result={'reason_type':'concept','state':'completed'}))
        db.commit()
        aid=answer.answer_id
    headers=login(client)
    assert client.get('/api/dashboard/',headers=headers).json()['panel']['barriers']['coverage']==1
    with Session(engine) as db:
        answer=db.get(StudentAnswer,aid)
        answer.score=1
        db.commit()
    panel=client.get('/api/dashboard/',headers=headers).json()['panel']
    assert panel['barriers']['coverage']==0 and panel['meta']['quality']['stale_diagnosis']==1


def test_constraints_and_migration_upgrade_downgrade(tmp_path, engine, seeded):
    with Session(engine) as db:
        student=db.get(Student,seeded['student'])
        kwargs={'teacher_id':seeded['teacher_id'],'class_id':student.class_id,'school_id':student.school_id,
            'student_id':student.student_id,'type':'high_error_rate','level':'warning','original_evidence':{},'current_evidence':{}}
        db.add_all([WarningLog(**kwargs),WarningLog(**kwargs)])
        with pytest.raises(IntegrityError): db.commit()
        db.rollback()
        db.add(WarningLog(**{**kwargs,'school_id':99999}))
        with pytest.raises(IntegrityError): db.commit()
    url=f"sqlite:///{(tmp_path/'migrate.db').as_posix()}"
    config=migration_config(url)
    command.upgrade(config,'0006')
    migration_engine=make_engine(url)
    with Session(migration_engine) as db:
        from test_models import teaching_data
        _, student, _, paper, _, _, _ = teaching_data(db)
        add_practice(db, {'student':student.student_id,'teacher_id':paper.teacher_id,'paper':paper.paper_id}, 5)
        db.commit()
    with migration_engine.connect() as conn:
        practice_before = {name: conn.exec_driver_sql(f'SELECT * FROM {name} ORDER BY 1').fetchall()
                           for name in ('practice_items','practice_answers')}
    command.upgrade(config,'head')
    constraints = inspect(migration_engine).get_unique_constraints('practice_items')
    assert {c['name'] for c in constraints} == {'uq_practice_items_session_id_position','uq_practice_items_session_id_question_id'}
    assert {tuple(c['column_names']) for c in constraints} == {('session_id','position'),('session_id','question_id')}
    with migration_engine.connect() as conn:
        assert conn.scalar(text('SELECT count(*) FROM student_answers'))==1
        for name, rows in practice_before.items():
            assert conn.exec_driver_sql(f'SELECT * FROM {name} ORDER BY 1').fetchall()==rows
        assert not conn.exec_driver_sql('PRAGMA foreign_key_check').fetchall()
    with migration_engine.begin() as conn:
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.exec_driver_sql("INSERT INTO practice_items(session_id,question_id,position,snapshot,reason,state) SELECT session_id,question_id,999,snapshot,reason,state FROM practice_items LIMIT 1")
        question_id = conn.exec_driver_sql("INSERT INTO questions(school_id,teacher_id,content,question_type,answer,knowledge_points,difficulty,source,audit_status,created_at,updated_at) SELECT school_id,teacher_id,content,question_type,answer,knowledge_points,difficulty,source,audit_status,created_at,updated_at FROM questions LIMIT 1 RETURNING question_id").scalar()
        with pytest.raises(IntegrityError), conn.begin_nested():
            conn.exec_driver_sql("INSERT INTO practice_items(session_id,question_id,position,snapshot,reason,state) SELECT session_id,?,position,snapshot,reason,state FROM practice_items LIMIT 1", (question_id,))
    command.downgrade(config,'0006')
    assert 'warning_logs' not in inspect(migration_engine).get_table_names()
    with migration_engine.connect() as conn:
        assert conn.scalar(text('SELECT count(*) FROM student_answers'))==1
        for name, rows in practice_before.items():
            assert conn.exec_driver_sql(f'SELECT * FROM {name} ORDER BY 1').fetchall()==rows
        assert not conn.exec_driver_sql('PRAGMA foreign_key_check').fetchall()
    migration_engine.dispose()


def test_failure_retries_without_replaying_a_processed_finding(engine, seeded, monkeypatch):
    factory=make_session_factory(engine)
    with Session(engine) as db:
        add_practice(db,seeded,0)
        db.commit()
    run=enqueue(engine,seeded)
    original=warning.ClassEvidence
    def fail_other(*args,**kwargs):
        if kwargs.get('student_id')==seeded['other']:
            raise RuntimeError('synthetic evidence failure')
        return original(*args,**kwargs)
    monkeypatch.setattr(warning,'ClassEvidence',fail_other)
    assert warning.process_job(factory,run)
    with Session(engine) as db:
        assert db.get(WarningCheckRun,run).state=='failed'
        obj=db.scalar(select(WarningLog).where(WarningLog.type=='high_error_rate'))
        warning.process_warning(db,principal(db,seeded),obj.warning_id,ProcessBody(action='ignored',note='已核查',
            expected_revision=obj.revision,request_key='failed-run-processed'))
    monkeypatch.setattr(warning,'ClassEvidence',original)
    assert warning.process_job(factory,run)
    with Session(engine) as db:
        assert db.get(WarningCheckRun,run).state=='completed'
        assert db.scalar(select(func.count()).select_from(WarningLog).where(WarningLog.status=='pending'))==0


def test_pending_submission_is_activity_and_not_formal_error_evidence(engine, seeded):
    with Session(engine) as db:
        student=db.get(Student,seeded['student'])
        student.created_at=utcnow()-timedelta(days=10)
        add_practice(db,seeded,None,mode='adaptive',state='awaiting_review',answer_state='awaiting_review')
        db.commit()
    warning.process_job(make_session_factory(engine),enqueue(engine,seeded))
    with Session(engine) as db:
        assert not list(db.scalars(select(WarningLog)))


def test_teacher_override_legacy_tags_and_source_owner(client, engine, seeded):
    with Session(engine) as db:
        record=add_exam(db,seeded,25,50)
        item=record.paper.items[0]
        item.snapshot={**item.snapshot,'knowledge_points':['知识A','知识A','知识B']}
        student=db.get(Student,seeded['student'])
        profile={r:float(r=='reading') for r in service.REASONS}
        student.diagnosis_profile,student.diagnosis_origin,student.diagnosis_revision=profile,'teacher',1
        db.add(DiagnosisEvent(student_id=student.student_id,teacher_id=seeded['teacher_id'],kind='profile_override',
            detail={'new':profile,'revision':1}))
        db.commit()
    panel=client.get('/api/dashboard/',headers=login(client)).json()['panel']
    assert panel['barriers']['values']['reading']==1
    assert len(panel['knowledge_points'])==2
    assert all(k['sample_count']==1 and k['score_rate']==.5 for k in panel['knowledge_points'])
    with Session(engine) as db:
        student=db.get(Student,seeded['student'])
        student.diagnosis_revision=2 # A different/unknown revision cannot borrow this override.
        db.commit()
    assert client.get('/api/dashboard/',headers=login(client)).json()['panel']['barriers']['coverage']==0


def test_processing_race_and_append_only_audit(engine, seeded):
    with Session(engine) as db:
        add_practice(db,seeded,0)
        db.commit()
    warning.process_job(make_session_factory(engine),enqueue(engine,seeded))
    with Session(engine) as db:
        ident=db.scalar(select(WarningLog.warning_id))
        user=principal(db,seeded)
    def process(index):
        from fastapi import HTTPException
        with Session(engine) as db:
            try:
                warning.process_warning(db,user,ident,ProcessBody(action='processed' if index==0 else 'ignored',
                    expected_revision=0,request_key=f'concurrent-process-{index}'))
                return 200
            except HTTPException as exc:
                return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(process,[0,1]))==[200,409]
    with Session(engine) as db:
        event=db.scalar(select(WarningEvent))
        event.detail={'tampered':True}
        with pytest.raises(ValueError,match='只允许追加'):db.commit()


def test_lifecycle_worker_starts_stops_and_writes_only_in_isolated_test(engine, seeded, settings):
    import time
    with TestClient(create_app(settings,engine,diagnosis_worker=False,practice_worker=False,warning_worker=True)) as client:
        worker=client.app.state.warning_worker
        assert worker.thread.is_alive()
        for _ in range(100):
            with Session(engine) as db:
                done=db.scalar(select(WarningCheckRun.run_id).where(WarningCheckRun.state=='completed'))
            if done:break
            time.sleep(.02)
        assert done
    assert not worker.thread.is_alive()
