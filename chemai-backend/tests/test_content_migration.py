"""Upgrade populated 0013 with an old OCR card; no formal data rewritten."""
import json
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from app.database import make_engine, utcnow
from app.models import Account
from app.student_models import StudentConversation, StudentRun, StudentMessage, StudentPlan
from app.ocr_models import OCRConversation
from app.parent_models import WeeklyReport, ReportVersion
from test_models import teaching_data
from conftest import migration_config


def test_0014_preserves_old_dialogue_ocr_plan_and_parent_versions(tmp_path):
    url='sqlite:///'+(tmp_path/'populated.db').as_posix();cfg=migration_config(url)
    command.upgrade(cfg,'0013');engine=make_engine(url)
    with Session(engine) as db:
        school, student, _, paper, _, _, _=teaching_data(db)
        teacher=Account(username='migration-teacher',password_hash='fixture',role='teacher',teacher_id=paper.teacher_id)
        account=Account(username='migration-student',password_hash='fixture',role='student',student=student)
        db.add_all([teacher,account]);db.flush()
        conv=StudentConversation(account_id=account.account_id,title='原辅导');db.add(conv);db.flush()
        run=StudentRun(account_id=account.account_id,conversation_id=conv.conversation_id,kind='chat',request_key='old-turn',request_hash='h',payload={},state='succeeded');db.add(run);db.flush()
        db.add(StudentMessage(account_id=account.account_id,conversation_id=conv.conversation_id,run_id=run.run_id,role='assistant',text='原历史正文'))
        planrun=StudentRun(account_id=account.account_id,kind='plan',request_key='old-plan',request_hash='h',payload={},state='succeeded');db.add(planrun);db.flush()
        db.add(StudentPlan(account_id=account.account_id,run_id=planrun.run_id,state='active',revision=1,basis_hash='h',basis={},content={'title':'原计划','tasks':[]}))
        # Seed the older schema explicitly; the current ORM includes later OCR columns.
        batch_id = db.execute(text("""
            INSERT INTO ocr_batches(account_id,teacher_id,school_id,class_id,purpose,request_key,
                                    request_hash,revision,generation,session_state,cancelled,created_at)
            VALUES (:account,:teacher,:school,:class,'answer_sheet','old-batch','h',0,0,'UPLOADED',0,CURRENT_TIMESTAMP)
        """), {'account': teacher.account_id, 'teacher': paper.teacher_id,
               'school': school.school_id, 'class': student.class_id}).lastrowid
        oconv=OCRConversation(account_id=teacher.account_id,batch_id=batch_id);db.add(oconv);db.flush()
        db.execute(text("INSERT INTO ocr_actions(action_id,conversation_id,kind,scope,fingerprint,state,expires_at,created_at) VALUES ('old-card',:cid,'save',:scope,'old','pending',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"),{'cid':oconv.conversation_id,'scope':json.dumps({'batch_id':batch_id,'revision':0,'sheets':[]})})
        report=WeeklyReport(student_id=student.student_id,week_start='2026-11-02',head_revision=1);db.add(report);db.flush()
        db.add(ReportVersion(report_id=report.report_id,revision=1,basis_hash='h',facts={},interpretation={'summary':'原发布周报'},state='succeeded'))
        db.commit()
    tables=tuple(t for t in inspect(engine).get_table_names() if t!='alembic_version')
    columns={t:','.join(c['name'] for c in inspect(engine).get_columns(t)) for t in tables}
    def snapshot():
        with engine.connect() as conn:return {t:conn.execute(text('SELECT '+columns[t]+' FROM '+t+' ORDER BY 1')).all() for t in tables}
    before=snapshot();command.upgrade(cfg,'head')
    assert snapshot()==before
    with engine.connect() as conn:
        assert conn.execute(text('PRAGMA foreign_key_check')).all()==[]
        assert conn.scalar(text("SELECT lease_token FROM ocr_actions WHERE action_id='old-card'")) is None
    command.check(cfg);command.downgrade(cfg,'0013');assert snapshot()==before
    command.upgrade(cfg,'head');assert snapshot()==before
    engine.dispose()
