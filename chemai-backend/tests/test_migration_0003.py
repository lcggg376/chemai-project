import pytest
from alembic import command, op
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text, select
from sqlalchemy.orm import Session

from app.database import make_engine
from app.models import ExamBank, ExamBankQuestion, ExamBankShare
from conftest import migration_config
from test_migration_0002 import setup_old, assert_integrity


def snapshot(engine):
    with engine.connect() as connection:
        tables = set(inspect(engine).get_table_names()) - {'alembic_version'}
        return {name: ([c['name'] for c in inspect(engine).get_columns(name)],
                       [tuple(row) for row in connection.exec_driver_sql(f'SELECT * FROM "{name}" ORDER BY rowid')])
                for name in tables}


def assert_original_values(engine, before):
    with engine.connect() as connection:
        for table, (columns, rows) in before.items():
            names = ','.join('"'+c+'"' for c in columns)
            assert [tuple(row) for row in connection.exec_driver_sql(f'SELECT {names} FROM "{table}" ORDER BY rowid')] == rows


def old_0002(tmp_path):
    path, config, engine = setup_old(tmp_path)
    command.upgrade(config, '0002')
    return path, config, engine


def test_data_upgrade_roundtrip_and_schema(tmp_path):
    _, config, engine = old_0002(tmp_path)
    before = snapshot(engine)
    indexes = {name: inspect(engine).get_indexes(name) for name in before}
    command.upgrade(config, 'head')
    assert_original_values(engine, before)
    with engine.connect() as c:
        assert c.scalar(text('SELECT COUNT(*) FROM questions')) == c.scalar(text('SELECT COUNT(*) FROM exam_bank_questions'))
        assert not c.execute(text('SELECT q.question_id FROM questions q JOIN exam_banks b ON b.bank_id=q.bank_id WHERE q.teacher_id != b.teacher_id')).all()
        assert not c.exec_driver_sql('PRAGMA foreign_key_check').all()
    assert_integrity(engine)
    command.check(config)
    command.downgrade(config, '0002')
    assert snapshot(engine) == before
    assert {name: inspect(engine).get_indexes(name) for name in before} == indexes
    command.upgrade(config, 'head'); command.check(config)
    assert_original_values(engine, before)


@pytest.mark.parametrize('mode', ['unclassified', 'metadata', 'sharing', 'multiple', 'order'])
def test_downgrade_refuses_unrepresentable_state(tmp_path, mode):
    _, config, engine = old_0002(tmp_path)
    command.upgrade(config, 'head')
    with engine.begin() as c:
        if mode == 'unclassified':
            c.execute(text('DELETE FROM exam_bank_questions'))
        elif mode == 'metadata':
            c.execute(text("UPDATE exam_banks SET region='湖南'"))
        elif mode == 'sharing':
            c.execute(text('INSERT INTO exam_bank_shares (bank_id,teacher_id,school_id,created_at) SELECT bank_id,teacher_id,school_id,created_at FROM exam_banks'))
        elif mode == 'multiple':
            c.execute(text("INSERT INTO exam_banks (bank_id,school_id,teacher_id,name,is_system,order_version,created_at,updated_at) SELECT 999,school_id,teacher_id,'B',0,0,created_at,updated_at FROM exam_banks LIMIT 1"))
            c.execute(text('INSERT INTO exam_bank_questions (bank_id,question_id,teacher_id,school_id,position,added_at) SELECT 999,question_id,teacher_id,school_id,0,added_at FROM exam_bank_questions'))
        else:
            c.execute(text('INSERT INTO questions (question_id,school_id,bank_id,teacher_id,content,question_type,answer,knowledge_points,difficulty,source,audit_status,created_at,updated_at) SELECT 999,school_id,bank_id,teacher_id,content,question_type,answer,knowledge_points,difficulty,source,audit_status,created_at,updated_at FROM questions LIMIT 1'))
            c.execute(text('UPDATE exam_bank_questions SET position=1'))
            c.execute(text('INSERT INTO exam_bank_questions (bank_id,question_id,teacher_id,school_id,position,added_at) SELECT bank_id,999,teacher_id,school_id,0,added_at FROM exam_bank_questions LIMIT 1'))
    before = snapshot(engine)
    with pytest.raises(RuntimeError, match='无法无损降级'):
        command.downgrade(config, '0002')
    assert snapshot(engine) == before
    with engine.connect() as c:
        assert c.scalar(text('SELECT version_num FROM alembic_version')) == ScriptDirectory.from_config(config).get_current_head()


def test_upgrade_failure_rolls_back(tmp_path, monkeypatch):
    _, config, engine = old_0002(tmp_path)
    before = snapshot(engine)
    real = op.rename_table
    def fail(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError('injected 0003 failure')
    with monkeypatch.context() as patch:
        patch.setattr(op, 'rename_table', fail)
        with pytest.raises(RuntimeError, match='injected'):
            command.upgrade(config, 'head')
    assert snapshot(engine) == before
    assert not any(name.startswith('_chemai_') for name in inspect(engine).get_table_names())
    with engine.connect() as c:
        assert c.scalar(text('SELECT version_num FROM alembic_version')) == '0002'
        assert c.scalar(text('PRAGMA foreign_keys')) == 1
    command.upgrade(config, 'head'); command.check(config)


def test_multi_teacher_backfill(tmp_path):
    from test_models import teaching_data
    config=migration_config('sqlite:///'+(tmp_path/'multi.db').as_posix())
    command.upgrade(config,'head');engine=make_engine(config.get_main_option('sqlalchemy.url'))
    with Session(engine) as s:
        teaching_data(s);teaching_data(s);s.commit()
    command.downgrade(config,'0002');before=snapshot(engine)
    command.upgrade(config,'head');assert_original_values(engine,before)
    with engine.connect() as c:
        assert c.scalar(text('SELECT COUNT(DISTINCT teacher_id) FROM questions'))==2
        assert c.scalar(text('SELECT COUNT(*) FROM exam_bank_questions'))==2
        assert not c.execute(text('SELECT q.question_id FROM questions q JOIN exam_banks b ON b.bank_id=q.bank_id WHERE q.teacher_id != b.teacher_id')).all()
    command.check(config)


def test_0003_foreign_key_check_failure_is_atomic(tmp_path):
    import sqlite3
    path,config,engine=old_0002(tmp_path)
    with sqlite3.connect(path) as c:
        c.execute('UPDATE students SET school_id=999999')
    before=snapshot(engine)
    with pytest.raises(RuntimeError,match='外键检查'):
        command.upgrade(config,'head')
    assert snapshot(engine)==before
    with engine.connect() as c:
        assert c.scalar(text('SELECT version_num FROM alembic_version'))=='0002'
