"""Opt-in synthetic parent/LMS server. Refuses the normal business database."""
import argparse
from datetime import timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import sys
import time
from uuid import uuid4

backend = Path(__file__).resolve().parents[1]
root = backend.parent
sys.path.insert(0, str(backend))
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from app.database import make_engine, make_session_factory, utcnow
from app.auth import AuthSettings, hash_password, load_principal
from app.models import (School, Grade, Class, Teacher, Student, Parent, TeacherClassSubject, Account,
                        StudentParentBinding, ExamBank, ExamPaper, ExamRecord, StudentAnswer)
from app.ocr_schemas import PaperBody
from app.services import ocr_grading, spaced_review, early_warning, student_tasks
from main import create_app
import uvicorn

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database', required=True, type=Path)
parser.add_argument('--port', default=8030, type=int)
parser.add_argument('--resume', action='store_true')
parser.add_argument('--real-providers', action='store_true')
args = parser.parse_args()
path = args.database.resolve()
if not path.is_relative_to((root/'qa-artifacts/parent').resolve()) or path.suffix != '.db':
    parser.error('只允许 qa-artifacts/parent 下的隔离 .db')
marker = path.with_suffix('.ids.json')
mode = 'real' if args.real_providers else 'fixture'
if args.resume:
    if not marker.is_file() or json.loads(marker.read_text(encoding='utf-8')).get('mode') != mode:
        parser.error('仅能恢复同模式合成验收库')
elif path.exists():
    parser.error('数据库已存在，请换新路径或 --resume')
path.parent.mkdir(parents=True, exist_ok=True)
config = Config(str(backend/'alembic.ini'))
config.set_main_option('script_location', str(backend/'alembic'))
url = 'sqlite:///'+path.as_posix()
config.set_main_option('sqlalchemy.url', url)
command.upgrade(config, 'head')
engine = make_engine(url)
factory = make_session_factory(engine)
password = 'Parent-QA-2026!'

if not args.resume:
    with Session(engine) as db:
        hashed = hash_password(password)
        def school(suffix, name):
            s = School(name='家长隔离验收学校'+suffix)
            db.add(s);db.flush()
            g = Grade(school=s, name='高一', year=2026)
            t = Teacher(school=s, display_name='演示教师'+suffix, status='approved')
            db.add_all([g, t]);db.flush()
            c = Class(grade=g, name='合成'+suffix+'班')
            db.add(c);db.flush()
            student = Student(classroom=c, student_number='demo-'+suffix, display_name=name)
            db.add_all([student, TeacherClassSubject(teacher=t, classroom=c),
                ExamBank(school_id=s.school_id, teacher=t, name='合成题库')]);db.flush()
            sa = Account(username='student-demo'+('' if suffix=='一' else 'b'), role='student', student=student, password_hash=hashed)
            ta = Account(username='teacher-demo'+('' if suffix=='一' else 'b'), role='teacher', teacher=t, password_hash=hashed)
            db.add_all([sa, ta]);db.flush()
            return student, t, c, ta
        first, teacher, classroom, teacher_account = school('一', '小禾')
        second, _, _, _ = school('二', '小川')
        empty = Student(classroom=classroom, student_number='empty', display_name='小夏（暂无正式记录）')
        db.add(empty);db.flush()
        db.add(Account(username='student-empty', role='student', student=empty, password_hash=hashed))
        parents = []
        for username in ('parent-demo', 'parent-other', 'parent-unbound'):
            parent = Parent(display_name=username)
            db.add(parent);db.flush()
            db.add(Account(username=username, role='parent', parent=parent, password_hash=hashed))
            parents.append(parent)
        for child in (first, second, empty):
            db.add(StudentParentBinding(student=child, parent=parents[0], status='active', access_epoch=1))
        db.add(StudentParentBinding(student=first, parent=parents[1], status='active', access_epoch=1))
        db.commit()
        definitions = [('choice', '水的化学式是？', 'B', ['H2','H2O','O2','CO2']),
            ('fill_blank', '写出水的化学式。', 'H2O', None),
            ('calculation', '2mol水的质量是多少？', '36g', None),
            ('experiment', '无水硫酸铜检测水时的现象？', '白色变蓝色', None)]
        for n, score in enumerate((6, 7, 5, 5, 2)):
            body = PaperBody.model_validate({'class_id':classroom.class_id, 'name':f'合成周测{n+1}', 'type':'monthly',
                'items':[{'label':str(i+1), 'max_score':'10', 'confirm_review':True, 'question':{
                    'content':stem, 'question_type':kind, 'answer':answer, 'options':options,
                    'analysis':'根据化学式和已知条件逐步推导。', 'difficulty':'medium', 'knowledge_points':['化学式']}}
                    for i,(kind,stem,answer,options) in enumerate(definitions)]})
            paper_id = ocr_grading.configure_paper(db, load_principal(db, teacher_account.account_id), body)
            paper = db.get(ExamPaper, paper_id)
            when = utcnow()-timedelta(days=12-2*n)
            record = ExamRecord(student=first, paper=paper, taken_at=when, completed_at=when)
            db.add(record);db.flush()
            for item in paper.items:
                db.add(StudentAnswer(record=record, paper_question=item, student_answer='合成作答',
                    score=Decimal(score), is_correct=score==10))
            db.flush();spaced_review.sync_exam(db, record);db.commit()
        run = early_warning.enqueue_manual(db, load_principal(db, teacher_account.account_id), classroom.class_id, uuid4().hex)
        ids = {'mode':mode, 'student_id':first.student_id, 'second_student_id':second.student_id,
            'empty_student_id':empty.student_id, 'class_id':classroom.class_id, 'warning_runs':run}
        marker.write_text(json.dumps(ids, default=str), encoding='utf-8')
    while early_warning.process_job(factory):
        pass

if mode == 'fixture':
    def stream(messages):
        if '只输出JSON' in messages[0]['content']:
            yield json.dumps({'summary':'本周有正式平台学习记录。', 'detail':'不同来源的学习表现已分别统计，可以结合最近内容继续巩固。',
                'advice':'和孩子聊一个想弄懂的知识点，一起安排一次短练习。', 'no_data':False}, ensure_ascii=False)
        else:
            for piece in ('这些是平台已有的正式学习记录。', '可以先问问孩子最近想弄懂哪一个知识点。', '家庭支持建议需要结合实际情况判断。'):
                time.sleep(.2)
                yield piece
    student_tasks.stream_model = stream
else:
    from dotenv import dotenv_values
    for name, value in dotenv_values(backend/'.env').items():
        if value and not os.getenv(name):
            os.environ[name] = value

app = create_app(AuthSettings(secrets.token_hex(32)), engine, diagnosis_worker=False, practice_worker=False,
                 warning_worker=False, ocr_worker=False, student_worker=False, parent_worker=True)
@app.middleware('http')
async def demo_header(request, call_next):
    response = await call_next(request)
    response.headers['X-Parent-Demo'] = mode
    return response
print(f'家长隔离验收 http://127.0.0.1:{args.port}/parent/login · {mode}', flush=True)
print('合成账号 parent-demo / parent-other / parent-unbound / student-demo / student-empty / teacher-demo；初始口令 '+password, flush=True)
uvicorn.run(app, host='127.0.0.1', port=args.port)
