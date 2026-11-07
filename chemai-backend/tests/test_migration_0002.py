from datetime import timedelta
import sqlite3
import pytest
from alembic import command
from sqlalchemy import MetaData, Table, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.database import Base, make_engine, utcnow
from app.models import Account, Diagnosis, Parent, ReviewPlan, StudentParentBinding, WrongBook
from conftest import migration_config
from test_models import teaching_data


def setup_old(tmp_path):
    path=tmp_path/'existing.db';url='sqlite:///'+path.as_posix();config=migration_config(url)
    command.upgrade(config,'head');engine=make_engine(url)
    with Session(engine) as s:
        _,student,question,_,_,record,answer=teaching_data(s)
        parent=Parent(display_name='迁移验收家长');s.add(parent);s.flush()
        s.add_all([Account(username='migration-student',password_hash='test-only-hash',role='student',student=student),
                   StudentParentBinding(parent=parent,student=student,status='active'),
                   Diagnosis(student=student,record=record,weak_knowledge_points=[],suggestions=['保留原值'])])
        wrong=WrongBook(student=student,question=question,first_answer=answer);s.add(wrong);s.flush()
        s.add(ReviewPlan(wrong_entry=wrong,next_review_at=utcnow()+timedelta(days=1)))
        s.commit()
    command.downgrade(config,'0001')
    return path,config,engine


def snapshot(engine):
    with engine.connect() as c:
        return {name:[tuple(row) for row in c.exec_driver_sql(f'SELECT * FROM "{name}" ORDER BY rowid')]
                for name in sorted(set(inspect(engine).get_table_names())-{'alembic_version'})}


def index_snapshot(engine):
    i=inspect(engine)
    return {name:sorted((x['name'],tuple(x['column_names']),x['unique']) for x in i.get_indexes(name))
            for name in set(inspect(engine).get_table_names())-{'alembic_version'}}


def assert_integrity(engine):
    with engine.connect() as c:
        assert c.scalar(text('PRAGMA foreign_keys'))==1
        assert not c.exec_driver_sql('PRAGMA foreign_key_check').all()
    i=inspect(engine)
    for name in ('students','exam_papers','exam_paper_questions'):
        original={tuple(c.columns.keys()) for c in Base.metadata.tables[name].constraints if c.__class__.__name__=='UniqueConstraint'}
        actual={tuple(c['column_names']) for c in i.get_unique_constraints(name)}
        assert actual==original
    with engine.begin() as c:
        with pytest.raises(IntegrityError):c.exec_driver_sql('UPDATE students SET class_id=999999')
    # Both exam-item uniqueness dimensions remain active after replacement.
    for repeated in ('question','position'):
        with engine.connect() as c:
            transaction=c.begin()
            metadata=MetaData();items=Table('exam_paper_questions',metadata,autoload_with=c)
            values=dict(c.execute(select(items)).mappings().first());values.pop('item_id')
            if repeated=='question':values['sort_order']+=1
            else:
                questions=Table('questions',metadata,autoload_with=c)
                q=dict(c.execute(select(questions)).mappings().first());q['question_id']=999999
                c.execute(questions.insert().values(**q));values['question_id']=999999
            with pytest.raises(IntegrityError):c.execute(items.insert().values(**values))
            transaction.rollback()


def test_existing_data_upgrade_downgrade(tmp_path):
    _,config,engine=setup_old(tmp_path)
    before=snapshot(engine);indexes=index_snapshot(engine)
    command.upgrade(config,'0002')
    assert snapshot(engine)==before and index_snapshot(engine)==indexes
    assert_integrity(engine)
    for name in set(inspect(engine).get_table_names())-{'alembic_version'}:
        names=[c['name'] for c in inspect(engine).get_unique_constraints(name)]
        assert len(names)==len(set(names)),name
    command.downgrade(config,'0001')
    assert snapshot(engine)==before and index_snapshot(engine)==indexes
    assert_integrity(engine)
    command.upgrade(config,'0002')
    assert snapshot(engine)==before
    engine.dispose()


def test_mid_rebuild_failure_is_atomic(tmp_path,monkeypatch):
    _,config,engine=setup_old(tmp_path);before=snapshot(engine)
    from alembic import op
    rename=op.rename_table
    def fail_after_replacement(*args,**kwargs):
        rename(*args,**kwargs)
        raise RuntimeError('injected migration interruption')
    with monkeypatch.context() as m:
        m.setattr(op,'rename_table',fail_after_replacement)
        with pytest.raises(RuntimeError,match='injected'):command.upgrade(config,'0002')
    assert snapshot(engine)==before
    assert not any(name.startswith('_chemai_') for name in inspect(engine).get_table_names())
    with engine.connect() as c:assert c.scalar(text('SELECT version_num FROM alembic_version'))=='0001'
    command.upgrade(config,'0002');engine.dispose()


def test_foreign_key_check_failure_rolls_back(tmp_path):
    path,config,engine=setup_old(tmp_path)
    with sqlite3.connect(path) as c:c.execute('UPDATE students SET school_id=999999')
    before=snapshot(engine)
    with pytest.raises(RuntimeError,match='外键检查'):command.upgrade(config,'0002')
    assert snapshot(engine)==before
    with engine.connect() as c:assert c.scalar(text('SELECT version_num FROM alembic_version'))=='0001'
    assert not any(name.startswith('_chemai_') for name in inspect(engine).get_table_names())
    engine.dispose()
