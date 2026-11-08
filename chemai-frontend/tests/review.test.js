import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'
import {mountWorkbench} from './workbench-harness.js'

const row={wrong_id:1,plan_id:2,revision:4,error_count:2,available:true,is_mastered:false,consecutive_correct:0,
 question:{content:'水的组成？',knowledge_points:['化学式'],answer:'A',analysis:'组成解析'},response:{answer:'B'},
 next_review_at:'2026-11-08T00:00:00Z',review_level:0,trainings:[]}
const list=items=>({items,total:items.length,stats:{total:1,new_week:1,mastered:0},knowledge_points:['化学式']})
const summary={due:1,today_completed:0,mastered:0,unavailable:0}
const mount=(api,mode='wrong')=>mountPractice(api,'student','', 'ReviewWorkbench',{mode})

test('review and notebook deep links survive login and Back with student navigation',async()=>{
 const ui=await mountWorkbench(async()=>summary,'/review','student')
 try{
  assert.equal(ui.location.pathname,'/review')
  assert.equal(ui.all(e=>e.props.class==='review-stub').length,1)
  ui.button('错题本').props.onClick();await ui.flush();assert.equal(ui.location.pathname,'/wrong')
  ui.history.go(-1);await ui.flush();assert.equal(ui.location.pathname,'/review')
  assert.equal(ui.button('出题工作台'),undefined)
 }finally{ui.unmount()}
})

test('notebook hides detail until expanded and manual mastery refreshes list',async()=>{
 const calls=[];let mastered=false
 const ui=await mount(async(path,options)=>{
  calls.push([path,options])
  if(path==='/review/summary')return summary
  if(path==='/wrong-questions/1')return row
  if(path.includes('/history'))return {items:[],legacy_history:[]}
  if(path.endsWith('/master')){mastered=true;return {...row,is_mastered:true}}
  return list(mastered?[]:[row])
 })
 try{
  assert(!ui.text(ui.root).includes('组成解析'))
  ui.button('查看错题与解析').props.onClick();await ui.flush()
  assert(ui.text(ui.root).includes('组成解析'))
  ui.button('标记已掌握').props.onClick();await ui.flush()
  assert(ui.text(ui.root).includes('已移至已掌握历史'))
  const call=calls.find(([path])=>path.endsWith('/master'))
  assert.equal(JSON.parse(call[1].body).expected_revision,4)
  assert.equal(ui.button('查看错题与解析'),undefined)
 }finally{ui.unmount()}
})

test('due centre starts an embedded single-question review using plan revision',async()=>{
 const calls=[]
 const ui=await mount(async(path,options)=>{
  calls.push([path,options])
  if(path==='/review/summary')return summary
  if(path.endsWith('/start'))return {session_id:8}
  return list([{...row,question:{content:row.question.content,knowledge_points:['化学式']}}])
 },'review')
 try{
  assert(!ui.text(ui.root).includes('组成解析'))
  ui.button('遮住答案重新作答').props.onClick();await ui.flush()
  assert.equal(ui.all(e=>e.props.class==='practice-embedded-stub').length,1)
  assert.equal(JSON.parse(calls.find(([p])=>p.endsWith('/start'))[1].body).expected_revision,4)
 }finally{ui.unmount()}
})

test('late filter response cannot replace newer wrong notebook results',async()=>{
 let resolveOld,filtered=0
 const ui=await mount(async path=>{
  if(path==='/review/summary')return summary
  if(path.includes('knowledge_point=')){
   filtered++
   if(filtered===1)return new Promise(r=>resolveOld=r)
   return list([{...row,question:{...row.question,content:'最新筛选题'}}])
  }
  return list([row])
 })
 try{
  const select=ui.all(e=>e.type==='select')[0]
  select.props['onUpdate:modelValue']('旧知识点');await ui.flush()
  select.props['onUpdate:modelValue']('新知识点');await ui.flush()
  assert(ui.text(ui.root).includes('最新筛选题'))
  resolveOld(list([{...row,question:{...row.question,content:'旧响应题'}}]));await ui.flush()
  assert(!ui.text(ui.root).includes('旧响应题'))
 }finally{ui.unmount()}
})
