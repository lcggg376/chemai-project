import {test} from 'node:test'
import assert from 'node:assert/strict'
import {parentRoute,parentNext} from '../src/parentRoutes.js'
import {readStudentStream} from '../src/studentStream.js'
import {startStudentActivity} from '../src/studentActivity.js'
import {mountPractice} from './practice-harness.js'

test('parent routes retain legal child/week/chat context and reject external or actor overrides',()=>{
 assert.equal(parentRoute('/parent/').url,'/parent/overview')
 const path='/parent/report?child_id=2&week_start=2026-11-02&panel=assistant&conversation_id=8'
 assert.equal(parentRoute(path).url,path)
 assert.equal(parentRoute('/parent/messages?assistant_child_id=2&message_id=3').query.get('child_id'),null)
 for(const path of ['https://evil.invalid/parent/report','//evil.invalid/parent/messages','/parent/register','/workbench'])assert.equal(parentNext(path),'/parent/overview')
 assert.equal(parentRoute('/parent/report?parent_id=2&student_id=7&child_id=9007199254740992').url,'/parent/report')
})

test('parent stream exposes durable sequence IDs across split UTF-8 frames',async()=>{
 const bytes=new TextEncoder().encode('id: 12\nevent: text_delta\ndata: {"text":"氧化还原"}\n\nid: 13\nevent: done\ndata: {"state":"succeeded"}\n\n')
 const events=[],stream=new ReadableStream({start(c){for(let i=0;i<bytes.length;i+=2)c.enqueue(bytes.slice(i,i+2));c.close()}})
 await readStudentStream(stream,(kind,data,id)=>events.push({kind,data,id}))
 assert.deepEqual(events.map(e=>e.id),[12,13]);assert.equal(events[0].data.text,'氧化还原')
})

test('activity sends server-timed events only while visible and recently interactive',async()=>{
 const handlers=new Map(),sent=[];let now=0,tick
 const surface={addEventListener:(k,f)=>handlers.set(k,f),removeEventListener:k=>handlers.delete(k)}
 const doc={...surface,visibilityState:'visible',hasFocus:()=>true}
 const tracker=startStudentActivity(async(path,o)=>sent.push({path,body:o.body}),doc,surface,{now:()=>now,set:fn=>{tick=fn;return 1},clear:()=>{tick=null}})
 const flush=async()=>{for(let i=0;i<8;i++)await Promise.resolve()}
 await flush();now=30000;tick();await flush();doc.visibilityState='hidden';handlers.get('visibilitychange')();await flush()
 now=45000;doc.visibilityState='visible';handlers.get('visibilitychange')();await flush()
 now=110000;tick();await flush()
 assert.deepEqual(sent.map(x=>x.body.event),['start','heartbeat','pause','start','pause'])
 assert.ok(sent.every(x=>x.path==='/student/activity'&&!('elapsed_seconds' in x.body)))
 tracker.stop();assert.equal(tick,null);assert.equal(handlers.size,0)
})

test('message detail GET does not mark read; explicit read submits the observed revision',async()=>{
 let reads=0;const item={notification_id:4,student_id:2,child_name:'小禾',revision:2,read:false,kind:'announcement',updated_at:'2026-11-09T00:00:00Z',content:{title:'班级消息',body:'公开内容',target:{type:'message'}}}
 const ui=await mountPractice(async(path,o)=>{
  if(path.startsWith('/notifications?'))return {items:[{...item,read:reads>0}],next_cursor:null}
  if(path==='/notifications/4'&&!o)return {...item,read:reads>0}
  if(path==='/notifications/4/read'){assert.equal(o.body.expected_revision,2);reads++;return {read:true}}
  throw Error(path)
 },'parent','','NotificationCenter',{role:'parent',children:[]})
 try{await ui.button('班级消息').props.onClick();await ui.flush();assert.equal(reads,0);assert.match(ui.text(ui.root),/公开内容/)
  await ui.button('标记为已读').props.onClick();await ui.flush();assert.equal(reads,1);assert.ok(ui.button('已读').props.disabled)
 }finally{ui.unmount()}
})

test('late message detail cannot replace a newer selection',async()=>{
 let finish
 const base={student_id:1,child_name:'小禾',revision:1,read:false,updated_at:'2026-11-09T00:00:00Z',content:{target:{type:'message'}}}
 const one={...base,notification_id:1,content:{...base.content,title:'第一条'}},two={...base,notification_id:2,content:{...base.content,title:'第二条'}}
 const ui=await mountPractice(async path=>path.startsWith('/notifications?')?{items:[one,two]}:path.endsWith('/1')?new Promise(r=>finish=r):two,'parent','','NotificationCenter',{role:'parent',children:[]})
 try{const first=ui.button('第一条'),second=ui.button('第二条');const pending=first.props.onClick();await second.props.onClick();await ui.flush();finish(one);await pending;await ui.flush();assert.match(ui.text(ui.root),/第二条/);assert.doesNotMatch(ui.text(ui.root),/第一条/)}finally{ui.unmount()}
})
