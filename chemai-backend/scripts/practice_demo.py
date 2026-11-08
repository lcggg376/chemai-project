"""Start a localhost practice demo using a NEW isolated database; never opens business data."""
import argparse
import json
from pathlib import Path
import secrets
import sys
import os
backend=Path(__file__).resolve().parents[1]
root=backend.parent
sys.path.insert(0,str(backend))
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from app.database import make_engine,utcnow
from app.auth import AuthSettings,hash_password
from app.models import School,Grade,Class,Teacher,Student,TeacherClassSubject,Account,Question
from main import create_app
import uvicorn

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',type=Path,required=True)
parser.add_argument('--port',type=int,default=8003)
parser.add_argument('--real-ai',action='store_true',help='Use already configured provider with synthetic answers only')
args=parser.parse_args()
path=args.database.resolve()
if not path.is_relative_to((root/'.tools/verification').resolve()) or path.suffix!='.db' or path.exists():
    parser.error('只允许 .tools/verification 下尚不存在的 .db 文件')
path.parent.mkdir(parents=True,exist_ok=True)
path.touch(exist_ok=False)
if not args.real_ai:
    for k in ('LLM_API_KEY','LLM_BASE_URL','LLM_MODEL'):os.environ.pop(k,None)
cfg=Config(str(backend/'alembic.ini'))
cfg.set_main_option('script_location',str(backend/'alembic'))
url='sqlite:///'+path.as_posix();cfg.set_main_option('sqlalchemy.url',url)
command.upgrade(cfg,'head');engine=make_engine(url)
with Session(engine) as db:
    school=School(name='练习验收学校');db.add(school);db.flush()
    grade=Grade(school=school,name='高一',year=2026)
    teacher=Teacher(school=school,display_name='练习演示教师',status='approved')
    db.add_all([grade,teacher]);db.flush()
    classroom=Class(grade=grade,name='一班');db.add(classroom);db.flush()
    student=Student(classroom=classroom,student_number='practice-demo',display_name='练习学生甲',
        diagnosis_profile={'concept':.1,'calculation':.1,'reading':.7,'forgetting':.1})
    db.add_all([student,TeacherClassSubject(teacher=teacher,classroom=classroom)]);db.flush()
    password=hash_password('Practice-QA-2026!')
    db.add_all([Account(username='practice-teacher',password_hash=password,role='teacher',teacher=teacher),
        Account(username='practice-student',password_hash=password,role='student',student=student)])
    for level in ('easy','medium','hard'):
        for n in range(3):
            db.add(Question(school_id=school.school_id,teacher_id=teacher.teacher_id,content=f'水的化学式是？（{level}练习{n+1}）',
                question_type='choice',options=[{'label':k,'text':v} for k,v in zip('ABCD',['H₂O','HO','O₂','H₂'])],
                answer='A',analysis='水由氢、氧元素组成，化学式为 $H_2O$。',difficulty=level,
                knowledge_points=['化学式'],audit_status='passed',source='manual'))
        for kind in ('fill_blank','calculation','experiment'):
            db.add(Question(school_id=school.school_id,teacher_id=teacher.teacher_id,
                content={'fill_blank':'写出水的化学式。','calculation':'已知水的摩尔质量18g/mol，计算2mol水的质量，写出过程。',
                         'experiment':'描述检验无色液体中是否含水的实验操作、现象和结论。'}[kind],
                question_type=kind,answer={'fill_blank':'H2O','calculation':'m=nM=2×18=36g','experiment':'无水硫酸铜遇水变蓝。'}[kind],
                analysis='根据基础定义、给定条件和实验依据核对。',difficulty=level,
                knowledge_points=['化学式'],audit_status='passed',source='manual'))
    db.commit()
    path.with_suffix('.ids.json').write_text(json.dumps({'student_id':student.student_id,'teacher_id':teacher.teacher_id}),encoding='utf-8')
print(f'http://127.0.0.1:{args.port}/practice | practice-teacher / practice-student | demo password: Practice-QA-2026!')
uvicorn.run(create_app(AuthSettings(secrets.token_hex(32)),engine),host='127.0.0.1',port=args.port)
