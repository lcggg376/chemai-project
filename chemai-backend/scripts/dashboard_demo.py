"""NEW isolated analytics demo: 50 students, 10 exams, 10,000 graded answers.

Never opens an existing DB. Synthetic fixtures only; no AI calls or business data.
"""
import argparse
import json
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
from sqlalchemy import insert, event
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient
from app.auth import AuthSettings, hash_password, create_access_token
from app.database import make_engine, utcnow
from app.models import (School, Grade, Class, Teacher, Student, TeacherClassSubject, Account,
    Question, ExamPaper, ExamPaperQuestion, ExamRecord, StudentAnswer, AnswerDiagnosis)
from app.practice_models import PracticeSession, PracticeItem, PracticeAnswer
from app.services.diagnosis import digest
from main import create_app


def seed(engine):
    now = utcnow()
    with Session(engine) as db:
        school=School(name='学情隔离验收学校');db.add(school);db.flush()
        grade=Grade(school=school,name='高一',year=2026)
        teacher=Teacher(school=school,display_name='学情演示教师',status='approved')
        db.add_all([grade,teacher]);db.flush()
        classroom=Class(grade=grade,name='高一化学一班');empty=Class(grade=grade,name='尚无数据的二班')
        db.add_all([classroom,empty]);db.flush()
        db.add_all([TeacherClassSubject(teacher=teacher,classroom=c) for c in (classroom,empty)])
        students=[Student(classroom=classroom,student_number=f'dashboard-{i+1:03}',display_name=f'学生{i+1:02}',
            created_at=now-timedelta(days=40)) for i in range(50)]
        db.add_all(students);db.flush()
        hashed=hash_password('Dashboard-QA-2026!')
        account=Account(username='dashboard-teacher',password_hash=hashed,role='teacher',teacher=teacher)
        db.add_all([account,Account(username='dashboard-student',password_hash=hashed,role='student',student=students[0])])
        questions=[]
        topics=['化学式','氧化还原','物质的量','离子反应','化学平衡','反应速率','电化学','元素周期律','实验安全','有机基础']
        for i,topic in enumerate(topics):
            q=Question(school_id=school.school_id,teacher_id=teacher.teacher_id,content=f'{topic}基础概念核对题{i+1}',
                question_type='choice',options=[{'label':k,'text':v} for k,v in zip('ABCD',['正确表述','错误表述一','错误表述二','错误表述三'])],
                answer='A',analysis='请核对该知识点的定义与适用条件。',difficulty='medium',knowledge_points=[topic],audit_status='passed',source='manual')
            db.add(q);questions.append(q)
        db.flush()
        snapshots=[{'content':q.content,'question_type':'choice','options':q.options,'answer':'A','analysis':q.analysis,'knowledge_points':q.knowledge_points} for q in questions]
        answer_rows=[]
        diagnosis_inputs=[]
        for exam_index in range(10):
            paper=ExamPaper(classroom=classroom,teacher=teacher,name=f'第{exam_index+1}次化学测验')
            db.add(paper);db.flush()
            items=[ExamPaperQuestion(paper=paper,question=q,sort_order=i,max_score=10,snapshot=snapshots[i]) for i,q in enumerate(questions)]
            db.add_all(items);db.flush()
            records=[ExamRecord(student=s,paper=paper,completed_at=now-timedelta(days=40-exam_index*4)) for s in students]
            db.add_all(records);db.flush()
            for si,record in enumerate(records):
                for qi,item in enumerate(items):
                    score=Decimal((5 if exam_index==8 else 3) if si<5 and exam_index>=8 else 6+(si+exam_index+qi)%5)
                    answer_rows.append({'record_id':record.record_id,'paper_id':paper.paper_id,'item_id':item.item_id,
                        'student_answer':'A' if score==10 else 'B','is_correct':score==10,'score':score})
        db.execute(insert(StudentAnswer),answer_rows)
        db.flush()
        # A small set of valid diagnosis evidence, separate from old three-axis profiles.
        for answer in db.query(StudentAnswer).limit(120):
            if not answer.is_correct:
                db.add(AnswerDiagnosis(answer_id=answer.answer_id,
                    fingerprint=digest([answer.student_answer,answer.is_correct,str(answer.score),answer.paper_question.snapshot]),
                    result={'reason_type':('concept','calculation','reading','forgetting')[answer.answer_id%4],'state':'completed'}))
        students[-1].barrier_profile={'concept':.5,'reading':.3,'expression':.2}
        practice_items=[]
        for si,student in enumerate(students):
            for n in range(10):
                obj=PracticeSession(student_id=student.student_id,teacher_id=teacher.teacher_id,school_id=school.school_id,
                    request_key=f'fixture-{si}-{n}',request_hash='f'*64,config={'knowledge_points':topics,'question_types':['choice']},
                    target_count=10,mode=('adaptive','review','reinforcement')[n%3],state='completed',
                    created_at=now-timedelta(days=8+n),ended_at=now-timedelta(days=8+n))
                db.add(obj);db.flush()
                for i,q in enumerate(questions):
                    practice_items.append({'session_id':obj.session_id,'question_id':q.question_id,'position':i,
                        'snapshot':{**snapshots[i],'difficulty':'medium'},'reason':{},'state':'available'})
        item_ids=list(db.scalars(insert(PracticeItem).returning(PracticeItem.item_id),practice_items))
        db.execute(insert(PracticeAnswer),[{'item_id':ident,'submitted':{'answer':'B'},'submitted_at':now-timedelta(days=7),
            'state':'confirmed','score':i%11,'revision':1,'draft':{}} for i,ident in enumerate(item_ids)])
        pending=PracticeSession(student_id=students[0].student_id,teacher_id=teacher.teacher_id,school_id=school.school_id,
            request_key='fixture-pending',request_hash='p'*64,config={'knowledge_points':topics,'question_types':['choice']},
            target_count=1,mode='adaptive',state='awaiting_review')
        db.add(pending);db.flush()
        item=PracticeItem(session_id=pending.session_id,question_id=questions[0].question_id,position=0,
            snapshot={**snapshots[0],'difficulty':'medium'},reason={},state='available')
        db.add(item);db.flush()
        db.add(PracticeAnswer(item_id=item.item_id,submitted={'answer':'B'},submitted_at=now-timedelta(hours=1),state='awaiting_review'))
        db.commit()
        return {'teacher_account':account.account_id,'teacher_id':teacher.teacher_id,'class_id':classroom.class_id,
                'empty_class_id':empty.class_id,'student_id':students[0].student_id,'student_count':50,
                'exam_count':10,'answer_count':10001,'formal_answer_count':10000}


def benchmark(engine, settings, ids):
    queries=[]
    def count(*args):queries.append(1)
    event.listen(engine,'before_cursor_execute',count)
    measurements=[]
    with TestClient(create_app(settings,engine,diagnosis_worker=False,practice_worker=False,warning_worker=False)) as client:
        headers={'Authorization':'Bearer '+create_access_token(ids['teacher_account'],settings)}
        for _ in range(3):
            queries.clear();start=time.perf_counter()
            response=client.get('/api/dashboard/',headers=headers)
            response.raise_for_status()
            measurements.append({'seconds':round(time.perf_counter()-start,4),'sql_queries':len(queries)})
            assert len(response.json()['panel']['trend'])==5
    event.remove(engine,'before_cursor_execute',count)
    return {'data':ids,'measurements':measurements,'python':sys.version.split()[0],
        'note':'隔离SQLite、50名学生、10场考试、10000条答案；首次请求及两次热请求，不含登录耗时'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--port',type=int,default=8010)
    parser.add_argument('--no-serve',action='store_true')
    args=parser.parse_args()
    path=args.database.resolve()
    if not path.is_relative_to((root/'.tools/verification').resolve()) or path.suffix!='.db' or path.exists():
        parser.error('仅允许.tools/verification下尚不存在的.db文件')
    path.parent.mkdir(parents=True,exist_ok=True);path.touch(exist_ok=False)
    url='sqlite:///'+path.as_posix()
    config=Config(str(backend/'alembic.ini'));config.set_main_option('script_location',str(backend/'alembic'))
    config.set_main_option('sqlalchemy.url',url);command.upgrade(config,'head')
    engine=make_engine(url);ids=seed(engine);settings=AuthSettings(secrets.token_hex(32))
    report=benchmark(engine,settings,ids)
    path.with_suffix('.metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    path.with_suffix('.ids.json').write_text(json.dumps(ids,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)
    if not args.no_serve:
        import uvicorn
        print(f'http://127.0.0.1:{args.port}/dashboard | dashboard-teacher / Dashboard-QA-2026!',flush=True)
        uvicorn.run(create_app(settings,engine,diagnosis_worker=False,practice_worker=False,warning_worker=True),host='127.0.0.1',port=args.port)


if __name__=='__main__':main()
