"""Explicit synthetic student acceptance server. Never opens the business database."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import time
from datetime import timedelta
from decimal import Decimal

backend = Path(__file__).resolve().parents[1]
root = backend.parent
sys.path.insert(0, str(backend))
from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy.orm import Session
from app.database import make_engine, utcnow
from app.auth import AuthSettings, hash_password, load_principal
from app.models import School, Grade, Class, Teacher, Student, Parent, TeacherClassSubject, Account, ExamBank, ExamPaper, ExamRecord, StudentAnswer
from app.ocr_schemas import PaperBody
from app.services import ocr_grading, student_tasks, adaptive_practice, spaced_review
from main import create_app
import uvicorn

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database', type=Path, required=True)
parser.add_argument('--port', type=int, default=8014)
parser.add_argument('--resume', action='store_true')
parser.add_argument('--real-providers', action='store_true', help='Use configured providers with synthetic data only')
args = parser.parse_args()
path = args.database.resolve()
if not path.is_relative_to((root/'qa-artifacts/student').resolve()) or path.suffix != '.db':
    parser.error('只允许 qa-artifacts/student 下的新隔离.db')
marker = path.with_suffix('.ids.json')
mode = 'real' if args.real_providers else 'fixture'
os.environ['AGENT_STORAGE_DIR']=str(path.parent/(path.stem+'-agent'))
if args.resume:
    if not marker.is_file() or json.loads(marker.read_text(encoding='utf-8')).get('mode') != mode:
        parser.error('必须为本脚本相同模式创建的隔离库')
elif path.exists():
    parser.error('隔离库已存在，使用新路径或--resume')
path.parent.mkdir(parents=True, exist_ok=True)
assets = path.with_suffix('.assets')
assets.mkdir(exist_ok=True)
os.environ['STUDENT_STORAGE_DIR'] = str(assets/'private')
cfg = Config(str(backend/'alembic.ini'))
cfg.set_main_option('script_location', str(backend/'alembic'))
url = 'sqlite:///'+path.as_posix()
cfg.set_main_option('sqlalchemy.url', url)
command.upgrade(cfg, 'head')
engine = make_engine(url)
if not args.resume:
    with Session(engine) as db:
        school = School(name='学生端隔离验收学校');db.add(school);db.flush()
        grade = Grade(school=school, name='高一', year=2026)
        teacher = Teacher(school=school, display_name='演示教师', status='approved')
        db.add_all([grade, teacher]);db.flush()
        classroom = Class(grade=grade, name='合成一班');db.add(classroom);db.flush()
        student = Student(classroom=classroom, student_number='demo-001', display_name='小禾', current_plan={'title':'历史计划保留','created_at':utcnow().isoformat(),'daily_tasks':[]})
        parent = Parent(display_name='演示家长')
        db.add_all([student, parent, TeacherClassSubject(teacher=teacher, classroom=classroom)]);db.flush()
        hashed = hash_password('Student-QA-2026!')
        accounts = [Account(username='student-demo', role='student', student=student, password_hash=hashed),
                    Account(username='teacher-demo', role='teacher', teacher=teacher, password_hash=hashed),
                    Account(username='parent-demo', role='parent', parent=parent, password_hash=hashed)]
        db.add_all(accounts);db.add(ExamBank(school_id=school.school_id, teacher=teacher, name='合成题库'));db.commit()
        definitions = [
            ('choice','水的化学式是？','B',['H2','H2O','O2','CO2']),
            ('fill_blank','写出水的化学式。','H2O',None),
            ('calculation','水的摩尔质量为18g/mol，2mol水的质量是多少？','36g',None),
            ('experiment','无水硫酸铜检测水时出现什么现象？','白色变蓝色',None)]
        paper_ids = []
        for day in range(5):
            body = PaperBody.model_validate({'class_id':classroom.class_id,'name':f'合成周测{day+1}','type':'monthly','items':[
                {'label':str(n+1),'max_score':'10','confirm_review':True,'question':{
                    'content':stem,'question_type':kind,'answer':answer,'options':options,'analysis':'先核对化学式与已知条件，再逐步推导。',
                    'difficulty':'medium','knowledge_points':['化学式']}} for n,(kind,stem,answer,options) in enumerate(definitions)]})
            pid = ocr_grading.configure_paper(db, load_principal(db, accounts[1].account_id), body)
            paper_ids.append(pid)
            paper = db.get(ExamPaper,pid)
            when = utcnow()-timedelta(days=5-day)
            record = ExamRecord(student=student,paper=paper,taken_at=when,completed_at=when)
            db.add(record);db.flush()
            for n,item in enumerate(paper.items):
                score = Decimal(10) if n < day else Decimal(0)
                db.add(StudentAnswer(record=record,paper_question=item,student_answer=item.snapshot['answer'] if score else '不确定',score=score,is_correct=bool(score)))
            db.flush();spaced_review.sync_exam(db,record);db.commit()
        # More than ten attempts let the browser verify second-page detail return;
        # they remain the same fifth exam in the distinct-exam trend.
        for attempt in range(2,8):
            when=utcnow()-timedelta(days=1)+timedelta(minutes=attempt)
            record=ExamRecord(student=student,paper=paper,attempt_number=attempt,taken_at=when,completed_at=when)
            db.add(record);db.flush()
            for item in paper.items:
                db.add(StudentAnswer(record=record,paper_question=item,student_answer=item.snapshot['answer'],score=Decimal(10),is_correct=True))
            db.commit()
        ids = {'mode':mode,'student_id':student.student_id,'teacher_id':teacher.teacher_id,'class_id':classroom.class_id,'paper_ids':paper_ids}
        marker.write_text(json.dumps(ids),encoding='utf-8')
Image.new('RGB',(400,300),'white').save(assets/'question.png')
if not args.real_providers:
    # Test replacements are restricted to this explicitly named synthetic launcher.
    def stream(messages):
        for chunk in ['先想一想：','题目里有哪些已知条件？','你会先用哪个化学关系式？']:
            time.sleep(.35)
            yield chunk
    student_tasks.stream_model = stream
    from app.agent import runtime as agent_runtime
    class FixtureModel:
        def __init__(self,*args): pass
        def complete(self,messages,tools=None):
            if messages[0]['content'].startswith('你是化学教学请求安全分类器'):
                return {'content':'{"support":false,"dangerous":false,"exam_answer":false,"privacy":false,"unclear":false}'}
            if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
                return {'content':'{"verdict":"allow","reason":"safe"}'}
            if tools:
                observed=[m for m in messages if m['role']=='tool']
                if not observed and any('检查我的答案' in m.get('content','') for m in messages if m['role']=='user'):
                    return {'tool_calls':[{'function':{'name':'check_answer','arguments':'{"answer":"我的解题步骤"}'}}]}
                if observed and any('check_answer' in str(m.get('tool_calls','')) for m in messages):
                    return {'role':'assistant','content':''}
                if len(observed)==0:
                    return {'tool_calls':[{'function':{'name':'diagnose_weakness','arguments':'{}'}}]}
                if len(observed)==1:
                    return {'tool_calls':[{'function':{'name':'recommend_practice','arguments':'{"knowledge_point":"化学式"}'}}]}
            return {'role':'assistant','content':'{"feedback":"先核对单位与已知条件","error_location":"检查量的对应关系","next_hint":"题目给了哪些已知量？"}'}
        def stream(self,messages): return stream(messages)
    agent_runtime.Model=FixtureModel
    student_tasks.model_json = lambda prompt,payload: {'title':'合成夹具 · 七日建议','tasks':[
        {'day':n,'knowledge_point':payload['knowledge_points'][0],'count':3,'mode':'adaptive','source_id':None} for n in range(1,8)]}
    student_tasks.BaiduOCR.recognize = lambda self,path: {'text':'H20：请核对并更正为 H2O','needs_review':True,'provider':'fixture'}
    def practice_model(kind,payload):
        if kind == 'grade':
            return {'score':10,'feedback':'合成夹具AI建议，仍需教师确认','basis':['合成参考答案']},'fixture'
        typ = payload['question_type']
        return {'content':f'合成变式 {secrets.token_hex(3)}：水的化学式'+('是？' if typ=='choice' else '是什么？'),
            'question_type':typ,'options':['H2','H2O','O2','CO2'] if typ=='choice' else None,
            'answer':'B' if typ=='choice' else 'H2O','analysis':'水由氢元素和氧元素组成，分子中氢氧原子个数比为2:1。',
            'difficulty':payload['difficulty'],'knowledge_points':payload['knowledge_points']},'fixture'
    adaptive_practice.call_model = practice_model
    actual_capabilities = __import__('app.student_api',fromlist=['capabilities']).provider_capabilities
    def fixture_capabilities():
        result = actual_capabilities();result['llm']['configured']=result['baidu']['configured']=True;result['demo_mode']='fixture';return result
    __import__('app.student_api',fromlist=['capabilities']).provider_capabilities = fixture_capabilities
app = create_app(AuthSettings(secrets.token_hex(32)),engine,diagnosis_worker=False,practice_worker=True,warning_worker=False,ocr_worker=False,student_worker=True)
@app.middleware('http')
async def demo_header(request,call_next):
    response=await call_next(request);response.headers['X-Student-Demo']=mode;return response
print(f'学生隔离验收: http://127.0.0.1:{args.port}/student/login · {mode}',flush=True)
print('合成账号 student-demo / teacher-demo / parent-demo；'+('恢复演示沿用各账号已修改的口令。' if args.resume else '初始口令 Student-QA-2026!'),flush=True)
uvicorn.run(app,host='127.0.0.1',port=args.port)
