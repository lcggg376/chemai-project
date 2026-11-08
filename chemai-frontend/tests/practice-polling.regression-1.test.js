import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

// Regression: ISSUE-P001 — teacher confirmation did not reach an active practice.
// Found by /qa on 2026-11-08
// Report: .gstack/qa-reports/qa-report-localhost-practice-2026-11-08.md
export const session=(confirmed=false)=>({session_id:7,student_id:1,teacher_id:2,config:{knowledge_points:['化学式']},revision:confirmed?3:2,state:'active',target_count:3,
 submitted_count:1,confirmed_count:confirmed?1:0,score:confirmed?10:0,max_score:confirmed?10:0,
 jobs:[{job_id:1,kind:'grade',state:confirmed?'cancelled':'manual_required'}],items:[{item_id:4,answer_id:5,position:1,submitted:true,
 state:confirmed?'confirmed':'manual_required',score:confirmed?10:null,reason:{knowledge_point:'化学式',strategy:'巩固',sample_count:0},
 question:{question_type:'fill_blank',content:'写出水的化学式',answer:'H2O',analysis:'水是H2O',difficulty:'medium'},response:{answer:'H2O'},draft_revision:1,revision:1}]})

test('active practice polls manual-required answers and uses confirmed revision for next question',async()=>{
 let confirmed=false,reads=0,nextRevision
 const ui=await mountPractice(async(path,options)=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path.startsWith('/practice/assignments')||path.startsWith('/practice/sessions?'))return {items:[],total:0}
  if(path.startsWith('/practice/mastery'))return {knowledge_points:confirmed?[{name:'化学式',mastery:1,correct_count:1,sample_count:1}]:[]}
  if(path.endsWith('/next')){nextRevision=JSON.parse(options.body).expected_revision;return session(true)}
  if(path==='/practice/sessions/7'){reads++;return session(confirmed)}
  throw Error(path)
 })
 try{
  assert.match(ui.text(ui.root),/等待批改/)
  confirmed=true;await ui.tick();await ui.flush()
  assert.equal(reads,2)
  assert.match(ui.text(ui.root),/正式得分 10 \/ 10/)
  assert.match(ui.text(ui.root),/知识掌握记录/)
  assert.match(ui.text(ui.root),/1 \/ 1题已确认/)
  await ui.button('获取下一题').props.onClick();await ui.flush()
  assert.equal(nextRevision,3)
  await ui.tick();assert.equal(reads,2,'fully confirmed active sessions stop idle polling')
 }finally{ui.unmount()}
})
