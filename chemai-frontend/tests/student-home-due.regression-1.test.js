// Regression: STU-QA-002 - Home retained an old review count after another window changed it.
// Found by /qa on 2026-11-09
// Report: .gstack/qa-reports/qa-report-localhost-student-2026-11-09.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

const summary={latest_exam:null,review:{due:10},learning_days:0,streak:0,pending_count:0}
const mount=(api,due)=>mountPractice(api,'student','','StudentHome',{profile:{display_name:'合成学生'},due})
const count=ui=>ui.text(ui.button('待复习'))

test('home follows the shell review count, including zero after the last due question',async()=>{
 const ui=await mount(async path=>{assert.equal(path,'/student/home');return summary},9)
 try{
  assert.match(count(ui),/待复习9道题/)
  // Drive the same reactive prop updates used by the shell's focus/poll refresh.
  ui.root._vnode.component.props.due=8;await ui.flush()
  assert.match(count(ui),/待复习8道题/)
  ui.root._vnode.component.props.due=0;await ui.flush()
  assert.match(count(ui),/待复习0道题/)
 }finally{ui.unmount()}
})

test('an older home response cannot replace the newer shared review count',async()=>{
 let finish
 const ui=await mount(()=>new Promise(resolve=>finish=resolve),9)
 try{
  ui.root._vnode.component.props.due=8
  finish(summary);await ui.flush()
  assert.match(count(ui),/待复习8道题/)
 }finally{ui.unmount()}
})

test('home uses its own summary until the shared count is available',async()=>{
 const ui=await mount(async()=>summary,null)
 try{assert.match(count(ui),/待复习10道题/)}finally{ui.unmount()}
})
