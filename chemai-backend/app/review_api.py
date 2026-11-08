"""Wrong notebook, due centre, and source-linked reinforcement endpoints."""
from datetime import timedelta, timezone
from fastapi import APIRouter, HTTPException, Request, Query
from sqlalchemy import select
from .api import DB, PositiveID, Offset, Limit
from .practice_api import User, Strict, Key, view, wake
from pydantic import Field
from .models import WrongBook, ReviewPlan, Question
from .practice_models import PracticeSession
from .review_models import ReviewEvent, ReinforcementLink
from .services import adaptive_practice as practice, spaced_review as review
from .services.wrong_question_training import create_training

router=APIRouter(prefix='/api', tags=['错题与复习'])


class Action(Strict):
    request_key: Key
    expected_revision: int = Field(ge=0, strict=True)


def visible(db, user, student_id=None):
    practice.role(user)
    if user.role=='student':
        if student_id and student_id!=user.profile_id:
            raise HTTPException(404,'学生不存在')
        student_id=user.profile_id
    query=select(WrongBook).where(WrongBook.school_id==user.school_id)
    if student_id:
        query=query.where(WrongBook.student_id==student_id)
    if user.role=='teacher':
        query=query.join(Question).where(Question.teacher_id==user.profile_id)
    result=[]
    for wrong in db.scalars(query):
        q=db.get(Question,wrong.question_id)
        if practice.relationship_valid(db,wrong.student_id,q.teacher_id,wrong.school_id):
            result.append(wrong)
    return result


@router.get('/wrong-questions')
def notebook(db:DB,user:User, offset:Offset=0,limit:Limit=20, knowledge_point:str|None=Query(None,max_length=100),
             mastered:bool|None=False, student_id:int|None=None):
    rows=[review.plan_info(db,w) for w in visible(db,user,student_id) if w.error_count>0]
    now=review.utcnow()
    stats={'total':len(rows), 'new_week':sum(r['created_at']>=now-timedelta(days=7) for r in rows),
        'mastered':sum(r['is_mastered'] for r in rows)}
    points=sorted({kp for r in rows for kp in r['question'].get('knowledge_points',[])})
    rows=[r for r in rows if (mastered is None or r['is_mastered']==mastered) and
        (not knowledge_point or knowledge_point in r['question'].get('knowledge_points',[]))]
    rows.sort(key=lambda r:(-r['error_count'], -(r['last_error_at'] or r['created_at']).timestamp(), r['wrong_id']))
    return {'items':rows[offset:offset+limit], 'total':len(rows),'stats':stats,'knowledge_points':points}


@router.get('/wrong-questions/{wrong_id}')
def detail(wrong_id:PositiveID,db:DB,user:User):
    wrong=review.authorized_wrong(db,user,wrong_id)
    result=review.plan_info(db,wrong)
    links=db.scalars(select(ReinforcementLink).join(ReviewPlan).where(ReviewPlan.wrong_id==wrong_id).order_by(ReinforcementLink.link_id.desc())).all()
    result['trainings']=[{'session_id':l.session_id,'created_at':l.created_at,
        'state':db.get(PracticeSession,l.session_id).state} for l in links]
    return result


@router.post('/wrong-questions/{wrong_id}/master')
def master(wrong_id:PositiveID,data:Action,db:DB,user:User):
    with practice.transaction(db):
        wrong=review.authorized_wrong(db,user,wrong_id,True)
        plan=review.ensure_plan(db,wrong)
        key='manual:'+data.request_key
        old=db.scalar(select(ReviewEvent).where(ReviewEvent.plan_id==plan.plan_id, ReviewEvent.source_key==key))
        if old:
            if old.payload['expected_revision']!=data.expected_revision:
                raise HTTPException(409,'请求标识参数冲突')
        else:
            if plan.revision!=data.expected_revision:
                raise HTTPException(409,'计划版本已变化，请刷新')
            review.append(db,plan,key,0,'manual',{'actor':user.account_id,'expected_revision':data.expected_revision})
    return review.plan_info(db,wrong)


@router.post('/wrong-questions/{wrong_id}/training',status_code=202)
def training(wrong_id:PositiveID,data:Action,db:DB,user:User,request:Request):
    with practice.transaction(db):
        wrong=review.authorized_wrong(db,user,wrong_id,True)
        session=create_training(db,wrong,data.request_key,data.expected_revision)
    wake(request)
    return view(db,session,user)


@router.get('/review/summary')
def summary(db:DB,user:User):
    practice.role(user,'student')
    rows=[review.plan_info(db,w) for w in visible(db,user) if w.error_count>0]
    now=review.utcnow()
    local=now.astimezone(timezone(timedelta(hours=8)))
    midnight=local.replace(hour=0,minute=0,second=0,microsecond=0)
    plans=[r['plan_id'] for r in rows if r['plan_id']]
    events=db.scalars(select(ReviewEvent).where(ReviewEvent.plan_id.in_(plans),ReviewEvent.kind=='review')).all()
    first={}
    for event in events:
        first.setdefault(event.source_key,event.created_at)
    return {'due':sum(not r['is_mastered'] and r['available'] and not r['pending_session_id'] and
        r['next_review_at'] is not None and r['next_review_at']<=now for r in rows),
        'today_completed':sum(midnight<=t<=now for t in first.values()),
        'mastered':sum(r['is_mastered'] and r['mastery_source']!='correction' for r in rows),
        'unavailable':sum(not r['available'] and not r['is_mastered'] for r in rows)}


@router.get('/review/due')
def due(db:DB,user:User,offset:Offset=0,limit:Limit=20):
    practice.role(user,'student')
    now=review.utcnow()
    rows=[review.plan_info(db,w) for w in visible(db,user) if w.error_count>0 and not w.is_mastered]
    rows=[r for r in rows if r['next_review_at'] and r['next_review_at']<=now]
    rows.sort(key=lambda r:(r['next_review_at'],r['plan_id']))
    # The list is a summary; the quiz endpoint alone provides a hidden-answer projection.
    for row in rows:
        row['question']={k:v for k,v in row['question'].items() if k not in ('answer','analysis')}
        row.pop('response',None)
    return {'items':rows[offset:offset+limit], 'total':len(rows)}


def plan_guard(db,user,plan_id,mutate=False):
    plan=db.get(ReviewPlan,plan_id)
    if not plan:
        raise HTTPException(404,'计划不存在')
    return review.authorized_wrong(db,user,plan.wrong_id,mutate)


@router.post('/review/plans/{plan_id}/start')
def start(plan_id:PositiveID,data:Action,db:DB,user:User):
    with practice.transaction(db):
        wrong=plan_guard(db,user,plan_id,True)
        session=review.start_review(db,wrong,data.request_key,data.expected_revision)
    return view(db,session,user)


@router.get('/review/plans/{plan_id}/history')
def history(plan_id:PositiveID,db:DB,user:User,offset:Offset=0,limit:Limit=20):
    wrong=plan_guard(db,user,plan_id)
    plan=db.get(ReviewPlan,plan_id)
    rows=list(db.scalars(select(ReviewEvent).where(ReviewEvent.plan_id==plan_id).order_by(ReviewEvent.event_id.desc())))
    trace=review.replay(db,plan,with_trace=True)
    return {'items':[{'event_id':e.event_id,'kind':e.kind,'source':e.source_key,'revision':e.source_revision,
        'detail':e.payload,'transition':trace.get(e.source_key),'created_at':e.created_at} for e in rows[offset:offset+limit]], 'total':len(rows),
        'legacy_history':plan.history,'plan':review.plan_info(db,wrong)}
