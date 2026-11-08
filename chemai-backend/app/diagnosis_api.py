"""Diagnosis entry points; scores always come from persisted grading data."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import select, update

from .api import DB, PositiveID, Offset, Limit, find
from .auth import Principal, current_user, managed_exams, teaching_classes, visible_students
from .models import Class, ExamPaper, ExamRecord, Student, DiagnosisJob, DiagnosisConfig, DiagnosisEvent
from .services.diagnosis import (REASONS, check_record, enqueue, report_for, job_info,
                                 config_for, DEFAULTS, record_fingerprint, teacher_principal, write_transaction)

router=APIRouter(prefix='/api/diagnosis',tags=['障碍诊断'])
User=Annotated[Principal,Depends(current_user)]


def teacher(user):
    if user.role!='teacher':raise HTTPException(403,'仅教师可操作')


class Empty(BaseModel):
    model_config=ConfigDict(extra='forbid')


class Thresholds(BaseModel):
    model_config=ConfigDict(extra='forbid')
    concept: Annotated[StrictInt,Field(ge=1,le=20)]=3
    calculation: Annotated[StrictInt,Field(ge=1,le=20)]=3
    reading: Annotated[StrictInt,Field(ge=1,le=20)]=2
    forgetting: Annotated[StrictInt,Field(ge=1,le=20)]=3
    mastery: Annotated[StrictInt,Field(ge=1,le=20)]=3


class Override(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    reason_type: str
    reason: str=Field(min_length=1,max_length=2000)
    expected_revision: Annotated[StrictInt,Field(ge=0)]

    @field_validator('reason_type')
    @classmethod
    def valid_type(cls,value):
        if value not in REASONS:raise ValueError('类型无效')
        return value


def wake(request):
    worker=getattr(request.app.state,'diagnosis_worker',None)
    if worker:worker.wake()


@router.get('/classes')
def classes(session:DB,user:User,offset:Offset=0,limit:Limit=20):
    teacher(user)
    rows=session.scalars(select(Class).where(Class.class_id.in_(teaching_classes(user))).order_by(Class.class_id)).all()
    return {'items':[{'class_id':c.class_id,'name':c.name} for c in rows[offset:offset+limit]],'total':len(rows)}


@router.get('/exams')
def exams(session:DB,user:User,class_id:Annotated[int,Query(gt=0)],offset:Offset=0,limit:Limit=20):
    teacher(user)
    find(session,select(Class).where(Class.class_id==class_id,Class.class_id.in_(teaching_classes(user))))
    papers=session.scalars(managed_exams(user).where(ExamPaper.class_id==class_id).order_by(ExamPaper.paper_id.desc())).all()
    return {'items':[{'paper_id':p.paper_id,'name':p.name,'record_count':len(p.records)} for p in papers[offset:offset+limit]],'total':len(papers)}


@router.get('/records')
def records(session:DB,user:User,paper_id:Annotated[int|None,Query(gt=0)]=None,offset:Offset=0,limit:Limit=20):
    if user.role=='teacher':
        query=select(ExamRecord).where(ExamRecord.paper_id.in_(managed_exams(user).with_only_columns(ExamPaper.paper_id)))
    elif user.role=='student':query=select(ExamRecord).where(ExamRecord.student_id==user.profile_id)
    else:raise HTTPException(403,'本功能仅供教师和学生本人使用')
    if paper_id is not None:query=query.where(ExamRecord.paper_id==paper_id)
    rows=session.scalars(query.order_by(ExamRecord.taken_at.desc(),ExamRecord.record_id.desc())).all()
    return {'items':[{'record_id':r.record_id,'paper_id':r.paper_id,'name':r.paper.name,'student_id':r.student_id,
            'display_name':r.student.display_name,'attempt_number':r.attempt_number,'completed_at':r.completed_at} for r in rows[offset:offset+limit]],'total':len(rows)}


@router.post('/records/{record_id}/complete',status_code=202)
def complete(record_id:PositiveID,data:Empty,session:DB,user:User,request:Request):
    check_record(session,user,record_id)
    with write_transaction(session):
        record=check_record(session,user,record_id)
        if teacher_principal(session,record) is None:raise HTTPException(409,'考试教师或任教关系无效')
        job=enqueue(session,record)
    wake(request)
    return job_info(job)


@router.post('/run-llm/{record_id}',status_code=202)
def run(record_id:PositiveID,data:Empty,session:DB,user:User,request:Request):
    teacher(user)
    return complete(record_id,data,session,user,request)


@router.get('/records/{record_id}/report')
def report(record_id:PositiveID,session:DB,user:User):
    record=check_record(session,user,record_id,report=True)
    return report_for(session,record,user.role=='teacher')


@router.get('/jobs/{job_id}')
def job(job_id:PositiveID,session:DB,user:User):
    task=find(session,select(DiagnosisJob).where(DiagnosisJob.job_id==job_id))
    check_record(session,user,task.record_id,report=True)
    return job_info(task)


@router.post('/jobs/{job_id}/retry',status_code=202)
def retry(job_id:PositiveID,data:Empty,session:DB,user:User,request:Request):
    task=find(session,select(DiagnosisJob).where(DiagnosisJob.job_id==job_id))
    record=check_record(session,user,task.record_id,report=True)
    with write_transaction(session):
        task=session.get(DiagnosisJob,job_id);record=check_record(session,user,task.record_id,report=True)
        if task.fingerprint!=record_fingerprint(record):raise HTTPException(409,'作答来源已变化，请重新完成登记')
        if task.state in ('failed','partial'):
            task.state='pending';task.error_code=None;task.token=None;task.lease_until=None
            task.profile_revision=record.student.diagnosis_revision
    wake(request)
    return job_info(task)


def student_records(session,user,student_id):
    teacher(user)
    find(session,visible_students(user).where(Student.student_id==student_id))
    return session.scalars(select(ExamRecord).where(ExamRecord.student_id==student_id,
        ExamRecord.paper_id.in_(managed_exams(user).with_only_columns(ExamPaper.paper_id))).order_by(ExamRecord.taken_at.desc(),ExamRecord.record_id.desc())).all()


@router.get('/students/{student_id}')
def student_detail(student_id:PositiveID,session:DB,user:User,paper_id:Annotated[int|None,Query(gt=0)]=None):
    rows=student_records(session,user,student_id)
    if paper_id:rows=[r for r in rows if r.paper_id==paper_id]
    if not rows:raise HTTPException(404,'暂无可访问的作答记录')
    return report_for(session,rows[0],True)


@router.get('/history/{student_id}')
def history(student_id:PositiveID,session:DB,user:User,offset:Offset=0,limit:Limit=20):
    if user.role=='student':
        if student_id!=user.profile_id:raise HTTPException(404,'学生不存在')
        rows=session.scalars(select(ExamRecord).where(ExamRecord.student_id==student_id,ExamRecord.completed_at.is_not(None)).order_by(ExamRecord.taken_at.desc())).all()
    else:rows=student_records(session,user,student_id)
    return {'items':[report_for(session,r,user.role=='teacher') for r in rows[offset:offset+limit]],'total':len(rows)}


def class_reports(session,user,class_id,paper_id=None):
    teacher(user)
    find(session,select(Class).where(Class.class_id==class_id,Class.class_id.in_(teaching_classes(user))))
    if paper_id is not None:find(session,managed_exams(user).where(ExamPaper.paper_id==paper_id,ExamPaper.class_id==class_id))
    students=session.scalars(visible_students(user).where(Student.class_id==class_id).order_by(Student.student_id)).all()
    output=[]
    for student in students:
        query=select(ExamRecord).where(ExamRecord.student_id==student.student_id,
            ExamRecord.paper_id.in_(managed_exams(user).with_only_columns(ExamPaper.paper_id)))
        if paper_id:query=query.where(ExamRecord.paper_id==paper_id)
        record=session.scalar(query.order_by(ExamRecord.attempt_number.desc(),ExamRecord.taken_at.desc()).limit(1))
        if record:output.append(report_for(session,record,True))
        else:output.append({'student_id':student.student_id,'display_name':student.display_name,'dominant_reason':None,'knowledge_points':[],'needs_review_count':0})
    return output


@router.get('/barrier/{class_id}/{paper_id}')
def barrier(class_id:PositiveID,paper_id:PositiveID,session:DB,user:User,q:str='',reason_type:str='',needs_review:bool=False,offset:Offset=0,limit:Limit=20):
    rows=class_reports(session,user,class_id,paper_id)
    distribution={k:sum(r['dominant_reason']==k for r in rows) for k in REASONS}
    unknown=sum(r['dominant_reason'] is None for r in rows)
    filtered=[r for r in rows if q.casefold() in r['display_name'].casefold() and (not reason_type or r['dominant_reason']==reason_type) and (not needs_review or r['needs_review_count'])]
    return {'class_id':class_id,'paper_id':paper_id,'distribution':distribution,'unknown_or_mixed':unknown,
            'class_total':len(rows),'students':filtered[offset:offset+limit],'total':len(filtered)}


@router.get('/class/{class_id}/stats')
def stats(class_id:PositiveID,session:DB,user:User):
    rows=class_reports(session,user,class_id)
    return {'class_id':class_id,'students':rows,'total':len(rows)}


@router.get('/class/{class_id}/kp/{kp}')
def knowledge_stats(class_id:PositiveID,kp:str,session:DB,user:User,paper_id:Annotated[int,Query(gt=0)]):
    rows=class_reports(session,user,class_id,paper_id)
    points=[p for r in rows for p in r['knowledge_points'] if p['name']==kp]
    total=sum(p['total'] for p in points);correct=sum(p['correct'] for p in points)
    return {'name':kp,'total':total,'correct':correct,'mastery':correct/total if total else None}


@router.get('/config/{teacher_id}')
def config(teacher_id:PositiveID,session:DB,user:User):
    teacher(user)
    if teacher_id!=user.profile_id:raise HTTPException(404,'配置不存在')
    return config_for(session,teacher_id)


@router.put('/config/{teacher_id}')
def update_config(teacher_id:PositiveID,data:Thresholds,session:DB,user:User):
    config(teacher_id,session,user)
    with write_transaction(session):
        row=session.scalar(select(DiagnosisConfig).where(DiagnosisConfig.teacher_id==teacher_id))
        old=row.thresholds if row else DEFAULTS.copy()
        if row:row.thresholds=data.model_dump()
        else:session.add(DiagnosisConfig(teacher_id=teacher_id,thresholds=data.model_dump()))
        session.add(DiagnosisEvent(teacher_id=teacher_id,kind='config_changed',detail={'old':old,'new':data.model_dump(),'account_id':user.account_id}))
    return data.model_dump()


@router.put('/override/{student_id}')
def override(student_id:PositiveID,data:Override,session:DB,user:User):
    teacher(user)
    find(session,visible_students(user).where(Student.student_id==student_id))
    profile={k:float(k==data.reason_type) for k in REASONS}
    with write_transaction(session):
        student=find(session,visible_students(user).where(Student.student_id==student_id));old=student.diagnosis_profile
        changed=session.execute(update(Student).where(Student.student_id==student_id,Student.diagnosis_revision==data.expected_revision).values(
            diagnosis_profile=profile,diagnosis_revision=data.expected_revision+1,diagnosis_origin='teacher')).rowcount
        if not changed:raise HTTPException(409,'画像已更新，请读取最新版本后重新确认')
        session.add(DiagnosisEvent(student_id=student_id,teacher_id=user.profile_id,kind='profile_override',detail={
            'old':old,'new':profile,'reason':data.reason,'account_id':user.account_id,'revision':data.expected_revision+1}))
    return {'old_profile':old,'profile':profile,'profile_revision':data.expected_revision+1}
