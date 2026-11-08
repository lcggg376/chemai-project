import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

// Regression: ISSUE-R002 — completed reports stopped polling after first confirmation and missed later grades.
// Found by /qa on 2026-11-08
// Report: .gstack/qa-reports/qa-report-localhost-review-2026-11-08.md
function report(score=10,type='experiment'){
 return {session_id:7,student_id:1,teacher_id:2,mode:'review',state:'completed',target_count:1,revision:score===10?2:3,
  config:{knowledge_points:['化学式']},submitted_count:1,confirmed_count:1,score,max_score:10,jobs:[],
  review_result:{is_mastered:false,consecutive_correct:score===10?1:0,next_review_at:'2026-11-09T00:00:00Z'},
  items:[{item_id:4,answer_id:5,position:1,submitted:true,state:'confirmed',score,revision:score===10?2:3,draft_revision:1,
   reason:{knowledge_point:'化学式'},question:{question_type:type,content:'写出水的组成',answer:'2',analysis:'每个水分子含2个氢原子',difficulty:'medium'},response:{answer:'2'}}]}
}

test('completed subjective report polls revised grades and refreshes review progress and knowledge evidence',async()=>{
 let score=10,reads=0,masteryReads=0
 const ui=await mountPractice(async path=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path.startsWith('/practice/assignments')||path.startsWith('/practice/sessions?'))return {items:[],total:0}
  if(path==='/practice/sessions/7'){reads++;return report(score)}
  if(path.startsWith('/practice/mastery')){masteryReads++;return {knowledge_points:[{name:'化学式',mastery:score===10?1:0,correct_count:score===10?1:0,sample_count:1}]}}
  throw new Error('Unexpected '+path)
 })
 try{
  assert(ui.text(ui.root).includes('正式得分 10 / 10'))
  score=4
  await ui.tick();await ui.flush()
  assert(ui.text(ui.root).includes('正式得分 4 / 10'))
  assert(ui.text(ui.root).includes('连续正确 0 / 3'))
  assert(ui.text(ui.root).includes('0 / 1题已确认'))
  assert.equal(masteryReads,2)
  score=10
  await ui.tick();await ui.flush()
  assert(ui.text(ui.root).includes('连续正确 1 / 3'))
  assert.equal(masteryReads,3)
  const lastReads=reads
  ui.unmount();await ui.tick();await ui.flush()
  assert.equal(reads,lastReads)
 }finally{ui.unmount()}
})

test('an immutable confirmed choice report does not add background score polling',async()=>{
 let reads=0
 const ui=await mountPractice(async path=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path.startsWith('/practice/assignments')||path.startsWith('/practice/sessions?'))return {items:[],total:0}
  if(path.startsWith('/practice/mastery'))return {knowledge_points:[]}
  if(path==='/practice/sessions/7'){reads++;return report(10,'choice')}
  throw new Error('Unexpected '+path)
 })
 try{await ui.tick();await ui.flush();assert.equal(reads,1)}finally{ui.unmount()}
})
