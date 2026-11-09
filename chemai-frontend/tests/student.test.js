import {test} from 'node:test'
import assert from 'node:assert/strict'
import {studentPages,studentRoute,studentNext} from '../src/studentRoutes.js'
import {readStudentStream} from '../src/studentStream.js'

test('six business routes, deep links and legacy aliases have one canonical contract',()=>{
 assert.equal(studentPages.length,6)
 for(const page of studentPages)assert.equal(studentRoute(page.path).page,page.page)
 for(const [old,path] of [['/practice','/student/practice'],['/wrong','/student/wrong'],['/student/me','/student/settings'],['/diagnosis','/student/report?view=diagnosis'],['/wrong/training/12','/student/wrong/training/12']])assert.equal(studentRoute(old).url,path)
 for(const path of ['/student/exams/2?page=3','/student/practice/sessions/12?from=plan&plan_id=2&day=3&question=2','/student/wrong?kp=mol&page=2&expanded=7','/student/chat?conversation=9'])assert.equal(studentRoute(path).url,path)
 assert.equal(studentRoute('/student/review?from=me').tab,'me')
 assert.equal(studentRoute('/student/review').tab,'wrong')
})

test('route queries and login next never navigate to external or teacher targets',()=>{
 for(const value of ['https://evil.invalid/student/home','//evil.invalid/student/home','/workbench','/student/login','/student/exams/0','/student/exams/9007199254740992'])assert.equal(studentNext(value),'/student/home')
 assert.equal(studentRoute('/student/home?student_id=3&teacher_id=4&next=https://evil.invalid').url,'/student/home')
 assert.equal(studentRoute('/student/practice?page=-1&question=0&state=broken').url,'/student/practice')
 assert.equal(studentNext('/student/exams/3?page=2'),'/student/exams/3?page=2')
})

test('fetch SSE parser preserves split UTF-8, CRLF, comments and event boundaries',async()=>{
 const bytes=new TextEncoder().encode(': heartbeat\r\n\r\nid: 1\r\nevent: text_delta\r\ndata: {"text":"氢氧化钠","event_id":1}\r\n\r\nevent: done\ndata: {"state":"succeeded"}\n\n')
 const stream=new ReadableStream({start(c){for(let n=0;n<bytes.length;n+=1)c.enqueue(bytes.slice(n,n+1));c.close()}}),events=[]
 await readStudentStream(stream,(kind,data)=>events.push([kind,data]))
 assert.deepEqual(events,[['text_delta',{text:'氢氧化钠',event_id:1}],['done',{state:'succeeded'}]])
})

test('invalid SSE payload fails visibly rather than generating a successful message',async()=>{
 const stream=new ReadableStream({start(c){c.enqueue(new TextEncoder().encode('event: text_delta\ndata: {broken}\n\n'));c.close()}})
 await assert.rejects(readStudentStream(stream,()=>{}))
})
