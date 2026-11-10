from alembic import command
import pytest
from sqlalchemy import inspect,text
from sqlalchemy.orm import Session
from app.database import make_engine,utcnow
from app.models import Parent,StudentParentBinding
from test_models import teaching_data
from conftest import migration_config


def test_student_migration_preserves_legacy_records_and_roundtrips(tmp_path):
    url='sqlite:///'+(tmp_path/'legacy.db').as_posix();cfg=migration_config(url)
    command.upgrade(cfg,'0008');engine=make_engine(url)
    with Session(engine) as db:
        _,student,_,_,_,_,_=teaching_data(db)
        student.bind_code='123456'
        student.current_plan={'title':'旧计划','created_at':utcnow().isoformat(),'daily_tasks':[]}
        parent=Parent(display_name='旧家长');db.add(parent);db.flush()
        pending=Parent(display_name='旧待确认家长');db.add(pending);db.flush()
        # Freeze the 0008 row shape; the current ORM also has newer columns.
        for parent_id,status in [(parent.parent_id,'active'),(pending.parent_id,'pending')]:
            db.execute(text("INSERT INTO student_parent_bindings(student_id,parent_id,relation,status,created_at,updated_at) VALUES (:student,:parent,'other',:status,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"), {'student':student.student_id,'parent':parent_id,'status':status})
        db.commit()
        sid=student.student_id
    with engine.begin() as c:
        c.execute(text("INSERT INTO accounts(username,password_hash,role,status,student_id,created_at,updated_at) VALUES ('old-student','legacy-hash','student','active',:sid,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),{'sid':sid})
    def snapshot():
        with engine.connect() as c:return {name:c.execute(text('SELECT '+('binding_id,student_id,parent_id,relation,status,created_at,updated_at' if name=='student_parent_bindings' else '*')+' FROM '+name+' ORDER BY 1')).all() for name in ('students','student_answers','exam_records','student_parent_bindings')}
    before=snapshot();command.upgrade(cfg,'head')
    assert snapshot()==before
    with engine.connect() as c:
        assert c.scalar(text('SELECT token_version FROM accounts'))==0
        assert not c.execute(text('PRAGMA foreign_key_check')).all()
    command.check(cfg);command.downgrade(cfg,'0008');assert snapshot()==before
    assert 'token_version' not in {r['name'] for r in inspect(engine).get_columns('accounts')}
    command.upgrade(cfg,'head');assert snapshot()==before;engine.dispose()


def test_student_migration_conflict_rolls_back_all_ddl(tmp_path):
    url='sqlite:///'+(tmp_path/'conflict.db').as_posix();cfg=migration_config(url)
    command.upgrade(cfg,'0008');engine=make_engine(url)
    with engine.begin() as c:c.execute(text('CREATE TABLE student_conversations (legacy_id INTEGER PRIMARY KEY)'))
    with pytest.raises(Exception,match='already exists'):command.upgrade(cfg,'head')
    assert 'student_runs' not in inspect(engine).get_table_names()
    assert 'token_version' not in {r['name'] for r in inspect(engine).get_columns('accounts')}
    with engine.connect() as c:assert c.scalar(text('SELECT version_num FROM alembic_version'))=='0008'
    engine.dispose()
