import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

// Regression: ISSUE-R001 — an invalid embedded training link lost its error on refresh and had no exit.
// Found by /qa on 2026-11-08
// Report: .gstack/qa-reports/qa-report-localhost-review-2026-11-08.md
test('failed embedded session retries its own ID, retains the error and exposes a return action',async()=>{
 let reads=0,closed=false
 const ui=await mountPractice(async path=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path==='/practice/sessions/999'){reads++;throw Object.assign(new Error('练习不存在'),{status:404})}
  return {items:[],total:0}
 },'student','', 'PracticeWorkbench',{embedded:true,initialSessionId:999,onClose:()=>{closed=true}})
 try{
  assert(ui.text(ui.root).includes('练习不存在'))
  assert(ui.button('返回列表'))
  ui.button('刷新状态').props.onClick();await ui.flush()
  assert.equal(reads,2)
  assert(ui.text(ui.root).includes('练习不存在'))
  ui.button('返回列表').props.onClick();await ui.flush()
  assert.equal(closed,true)
 }finally{ui.unmount()}
})

test('a transient embedded load failure can recover the requested session without entering the generic list',async()=>{
 let available=false,reads=0
 const session={session_id:9,student_id:1,teacher_id:2,state:'active',mode:'reinforcement',revision:1,target_count:3,
  submitted_count:0,confirmed_count:0,score:0,max_score:0,jobs:[],items:[],config:{knowledge_points:['化学式']}}
 const ui=await mountPractice(async path=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path==='/practice/sessions/9'){reads++;if(!available)throw new Error('网络暂不可用');return session}
  if(path.startsWith('/practice/mastery'))return {knowledge_points:[]}
  return {items:[],total:0}
 },'student','', 'PracticeWorkbench',{embedded:true,initialSessionId:9})
 try{
  available=true
  ui.button('刷新状态').props.onClick();await ui.flush()
  assert.equal(reads,2)
  assert(!ui.text(ui.root).includes('网络暂不可用'))
  assert(ui.text(ui.root).includes('等待合规题目'))
  assert(ui.button('练习列表'))
 }finally{ui.unmount()}
})
