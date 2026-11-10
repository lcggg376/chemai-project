"""Upgrade populated 0012 plans without using new ORM columns against old tables."""
import json
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from app.database import make_engine, utcnow
from app.models import Account
from app.student_models import StudentRun
from app.practice_models import PracticeSession
from test_models import teaching_data
from conftest import migration_config


def test_management_upgrade_preserves_active_plan_links_and_messages(tmp_path):
    url = 'sqlite:///'+(tmp_path/'legacy.db').as_posix()
    config = migration_config(url)
    command.upgrade(config, '0012')
    engine = make_engine(url)
    with Session(engine) as db:
        school, student, _, paper, _, _, _ = teaching_data(db)
        account = Account(username='legacy-plan-student', password_hash='fixture-only', role='student', student=student)
        db.add(account); db.flush()
        run = StudentRun(account_id=account.account_id, kind='plan', request_key='old-plan-request', request_hash='a'*64, state='succeeded', payload={})
        db.add(run); db.flush()
        session = PracticeSession(student_id=student.student_id, teacher_id=paper.teacher_id, school_id=school.school_id,
            config={'knowledge_points': ['化学式'], 'question_types': ['choice'], 'target_count': 1}, target_count=1,
            request_key='old-plan-session', request_hash='b'*64)
        db.add(session); db.flush()
        db.execute(text("INSERT INTO student_plans(plan_id,account_id,run_id,state,revision,basis_hash,basis,content,created_at) VALUES (1,:a,:r,'active',1,:h,:basis,:content,CURRENT_TIMESTAMP)"),
            {'a': account.account_id, 'r': run.run_id, 'h': 'c'*64, 'basis': json.dumps({'teacher_id': paper.teacher_id}),
             'content': json.dumps({'title': '原个人计划', 'tasks': []})})
        db.execute(text("INSERT INTO student_plan_links(plan_id,task_key,session_id) VALUES (1,'d1',:sid)"), {'sid': session.session_id})
        db.execute(text("INSERT INTO learning_notifications(account_id,student_id,scope_key,access_epoch,logical_key,kind,source_revision,revision,read_revision,payload,created_at,updated_at) VALUES (:a,:s,:scope,0,'old-plan','learning_plan',1,1,0,:payload,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),
                   {'a': account.account_id, 's': student.student_id, 'scope': 'student:'+str(student.student_id), 'payload': json.dumps({'title': '原消息'})})
        db.commit()
    tables = ('student_plans', 'student_plan_links', 'student_runs', 'practice_sessions', 'learning_notifications')
    columns = {t: ','.join(c['name'] for c in inspect(engine).get_columns(t)) for t in tables}
    def snapshot():
        with engine.connect() as c:
            return {t: c.execute(text('SELECT '+columns[t]+' FROM '+t+' ORDER BY 1')).all() for t in tables}
    before = snapshot()
    command.upgrade(config, 'head')
    assert snapshot() == before
    with engine.connect() as c:
        assert c.scalar(text('SELECT origin_kind FROM student_plans')) == 'personal'
        assert c.execute(text('PRAGMA foreign_key_check')).all() == []
    command.check(config)
    command.downgrade(config, '0012')
    assert snapshot() == before
    command.upgrade(config, 'head')
    assert snapshot() == before
    engine.dispose()
