"""Teacher chat HTTP contract; SSE subscriptions never generate replies."""
import asyncio,json
from typing import Annotated
from fastapi import APIRouter,Depends,HTTPException,Query,Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel,ConfigDict,Field,field_validator
from sqlalchemy import select,func,or_,and_
from .api import DB
from .student_api import User
from .auth import authenticate_token
from .teacher_chat_models import Conversation,Message,Run,Event
from .services import teacher_chat as service
from .services.diagnosis import write_transaction
from .services.event_stream import event_cursor

def teacher(db:DB,user:User):service.identity(db,user,'teacher')
router=APIRouter(prefix='/api/teacher/chat',tags=['教师聊天'],dependencies=[Depends(teacher)])
class Key(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_key:str=Field(min_length=1,max_length=100)
class Send(Key):
    text:str=Field(min_length=1,max_length=4000)
    @field_validator('text')
    @classmethod
    def nonblank(cls,v):
        if not v.strip():raise ValueError('请输入问题')
        return v

@router.post('/conversations',status_code=201)
def create(data:Key,db:DB,user:User):
    with write_transaction(db):
        row=db.scalar(select(Conversation).where(Conversation.account_id==user.account_id,Conversation.request_key==data.request_key))
        if not row:
            row=Conversation(account_id=user.account_id,request_key=data.request_key);db.add(row);db.flush()
        return {'conversation_id':row.conversation_id,'title':row.title}

@router.get('/conversations')
def listing(db:DB,user:User,cursor:str|None=None,limit:int=Query(20,ge=1,le=100)):
    activity=select(func.max(Run.run_id)).where(Run.conversation_id==Conversation.conversation_id).correlate(Conversation).scalar_subquery()
    activity=func.coalesce(activity,0)
    query=select(Conversation,activity.label('activity')).where(Conversation.account_id==user.account_id)
    if cursor:
        try:a,c=map(int,cursor.split(':'))
        except ValueError:raise HTTPException(422,'游标无效')
        query=query.where(or_(activity<a,and_(activity==a,Conversation.conversation_id<c)))
    rows=db.execute(query.order_by(activity.desc(),Conversation.conversation_id.desc()).limit(limit+1)).all()
    page=rows[:limit]
    return {'items':[{'conversation_id':r.conversation_id,'title':r.title} for r,_ in page],
            'total':db.scalar(select(func.count()).select_from(Conversation).where(Conversation.account_id==user.account_id)),
            'next_cursor':f'{page[-1][1]}:{page[-1][0].conversation_id}' if len(rows)>limit else None}

@router.get('/conversations/{cid}')
def detail(cid:int,db:DB,user:User,before:int|None=Query(None,ge=1),limit:int=Query(50,ge=1,le=100)):
    conv=service.own(db,user,Conversation,cid)
    query=select(Message).where(Message.conversation_id==cid)
    if before:query=query.where(Message.message_id<before)
    rows=list(db.scalars(query.order_by(Message.message_id.desc()).limit(limit+1)))
    page=rows[:limit]
    # Snapshot cursor and text share this read transaction.
    runs=list(db.scalars(select(Run).where(Run.conversation_id==cid).order_by(Run.run_id)))
    latest=runs[-1] if runs else None
    return {'conversation_id':cid,'title':conv.title,'messages':[{'message_id':r.message_id,'role':r.role,'text':r.text} for r in reversed(page)],
            'before':page[-1].message_id if len(rows)>limit else None,'runs':[service.view(db,r) for r in runs],
            'latest':service.view(db,latest) if latest else None}

@router.post('/conversations/{cid}/messages',status_code=202)
def send(cid:int,data:Send,db:DB,user:User):return service.enqueue(db,user,cid,data.text,data.request_key)

@router.get('/runs/{rid}')
def run(rid:int,db:DB,user:User):return service.view(db,service.own(db,user,Run,rid))

@router.post('/runs/{rid}/cancel')
def cancel(rid:int,db:DB,user:User):
    with write_transaction(db):
        row=service.own(db,user,Run,rid)
        if row.state in service.ACTIVE:
            row.state='cancelled';service.event(db,row,'done',{'state':'cancelled'})
        return service.view(db,row)

@router.post('/runs/{rid}/retry',status_code=202)
def retry(rid:int,data:Key,db:DB,user:User):
    row=service.own(db,user,Run,rid)
    return service.enqueue(db,user,row.conversation_id,db.get(Message,row.question_id).text,data.request_key,retry=rid)

@router.get('/runs/{rid}/events')
def stream(rid:int,request:Request,db:DB,user:User,after:int=Query(0,ge=0)):
    service.own(db,user,Run,rid);cursor=event_cursor(request,after)
    authorization=request.headers.get('authorization','')
    factory=request.app.state.session_factory;settings=request.app.state.auth_settings
    async def events():
        nonlocal cursor
        while True:
            if await request.is_disconnected():return
            with factory() as session:
                try:
                    fresh=authenticate_token(authorization.removeprefix('Bearer '),settings,factory)
                    row=service.own(session,fresh,Run,rid)
                except HTTPException:return
                entries=list(session.scalars(select(Event).where(Event.run_id==rid,Event.sequence>cursor).order_by(Event.sequence)))
                terminal=row.state not in service.ACTIVE
                frames=[(e.sequence,e.kind,e.data) for e in entries]
            for seq,kind,data in frames:
                cursor=seq
                yield f'id: {seq}\nevent: {kind}\ndata: {json.dumps(data,ensure_ascii=False)}\n\n'
            if terminal:return
            if not frames:yield ': heartbeat\n\n'
            await asyncio.sleep(.25)
    return StreamingResponse(events(),media_type='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})
