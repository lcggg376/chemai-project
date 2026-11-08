"""Explicit isolated demo; never reads or migrates the configured business database."""
import argparse,secrets,sys,json
from pathlib import Path
from datetime import timedelta
from decimal import Decimal
backend=Path(__file__).resolve().parents[1];root=backend.parent
sys.path.insert(0,str(backend))
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from app.database import make_engine,utcnow
from app.models import Account,Teacher,Question,ExamPaperQuestion,ExamRecord,StudentAnswer
from app.auth import AuthSettings,hash_password
from app.models import School,Grade,Class,Student,TeacherClassSubject,ExamBank

def teaching_data(s):
 school=School(name='诊断演示学校');s.add(school);s.flush()
 grade=Grade(school=school,name='高一',year=2026);teacher=Teacher(school=school,display_name='演示教师',status='approved');s.add_all([grade,teacher]);s.flush()
 classroom=Class(grade=grade,name='演示一班');s.add(classroom);s.flush()
 student=Student(classroom=classroom,student_number='demo-001',display_name='学生甲');s.add_all([student,TeacherClassSubject(teacher=teacher,classroom=classroom)]);s.flush()
 bank=ExamBank(school_id=school.school_id,teacher=teacher,name='诊断演示题库');s.add(bank);s.flush()
 question=Question(bank=bank,content='水的化学式',question_type='fill_blank',answer='H2O',knowledge_points=['化学式'],audit_status='passed')
 from app.models import ExamPaper
 paper=ExamPaper(classroom=classroom,teacher=teacher,name='周测');s.add_all([question,paper]);s.flush()
 item=ExamPaperQuestion(paper=paper,question=question,sort_order=1,max_score=5,snapshot={'content':'水的化学式','question_type':'fill_blank','options':None,'answer':'H2O','analysis':None,'knowledge_points':['化学式']});s.add(item);s.flush()
 record=ExamRecord(student=student,paper=paper);s.add(record);s.flush()
 answer=StudentAnswer(record=record,paper_question=item,student_answer='HO',is_correct=False,score=0);s.add(answer);s.flush()
 return school,student,question,paper,item,record,answer
from main import create_app
import uvicorn
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',type=Path,required=True,help='新建隔离库，必须位于项目 .tools/verification 下')
parser.add_argument('--port',type=int,default=8002)
args=parser.parse_args()
path=args.database.resolve();allowed=(root/'.tools/verification').resolve()
if not path.is_relative_to(allowed) or path.suffix!='.db':parser.error('只允许 .tools/verification 下的新 .db 文件')
if path.exists():parser.error('文件已存在；请选择新的隔离库名称，禁止覆盖')
path.parent.mkdir(parents=True,exist_ok=True);path.touch(exist_ok=False)
url='sqlite:///'+path.as_posix()
cfg=Config(str(backend/'alembic.ini'));cfg.set_main_option('sqlalchemy.url',url);command.upgrade(cfg,'head');engine=make_engine(url)
with Session(engine) as s:
 school,student,question,paper,item,record,answer=teaching_data(s)
 teacher=s.get(Teacher,paper.teacher_id);teacher.status='approved';student.barrier_profile={'concept':.4,'reading':.3,'expression':.3}
 password=hash_password('Diagnosis-QA-2026!')
 s.add_all([Account(username='diagnosis-teacher',password_hash=password,role='teacher',teacher=teacher),Account(username='diagnosis-student',password_hash=password,role='student',student=student)])
 question.content='催化剂会改变平衡位置吗？';question.answer='不会';question.knowledge_points=['化学平衡']
 item.snapshot={'content':question.content,'question_type':'fill_blank','options':None,'answer':'催化剂不改变平衡位置','analysis':'催化剂改变反应速率，不改变平衡常数。','knowledge_points':['化学平衡']}
 answer.student_answer='催化剂会改变平衡位置';answer.score=0
 record.attempt_number=3;record.taken_at=utcnow()
 items=[item]
 rows=[('计算6g物质摩尔质量2g/mol时物质的量','物质的量','3','n=6/2=2',False),('核对题干中不正确这一限定词','离子方程式','选择不正确的陈述','漏看了不正确，选成正确的了',False),('说明氧化剂的电子得失','氧化还原反应','氧化剂得电子，被还原','忘记了电子得失规律',False),('水的化学式','化学式','H2O','H2O',True),('6除以2的值','物质的量','3','3',True)]
 for i,(content,kp,right,actual,correct) in enumerate(rows,2):
  q=Question(bank=question.bank,content=content,question_type='fill_blank',answer=right,knowledge_points=[kp],audit_status='passed');s.add(q);s.flush()
  it=ExamPaperQuestion(paper=paper,question=q,sort_order=i,max_score=5,snapshot={'content':content,'question_type':'fill_blank','options':None,'answer':right,'analysis':'对照定义与条件核对过程。','knowledge_points':[kp]});s.add(it);s.flush();items.append(it)
  s.add(StudentAnswer(record=record,paper_question=it,student_answer=actual,is_correct=correct,score=5 if correct else 0))
 for n in [1,2]:
  old=ExamRecord(student=student,paper=paper,attempt_number=n,taken_at=record.taken_at-timedelta(days=(3-n)*7));s.add(old);s.flush()
  for it in items:s.add(StudentAnswer(record=old,paper_question=it,student_answer=it.snapshot['answer'],is_correct=True,score=5))
 for kp in ['化学平衡','物质的量','离子方程式','氧化还原反应']:
  s.add(Question(bank=question.bank,content='巩固练习：解释'+kp+'的适用条件，并举一个反例。',question_type='fill_blank',answer='请依标准定义作答',analysis='推荐题解析不向学生提前展示',knowledge_points=[kp],difficulty='easy',audit_status='passed'))
 s.commit()
 path.with_suffix('.ids.json').write_text(json.dumps({'record_id':record.record_id,'student_id':student.student_id,'teacher_id':teacher.teacher_id,'paper_id':paper.paper_id}),encoding='utf8')
print(f'隔离演示：http://127.0.0.1:{args.port}/diagnosis；账号 diagnosis-teacher / diagnosis-student；仅演示密码 Diagnosis-QA-2026!')
uvicorn.run(create_app(AuthSettings(secrets.token_hex(32)),engine),host='127.0.0.1',port=args.port)
