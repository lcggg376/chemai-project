// Regression: DASH-QA-001 — warning student details disappeared on refresh.
// Found by /qa on 2026-11-09
// Report: .gstack/qa-reports/qa-report-localhost-dashboard-2026-11-09.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountDashboard} from './dashboard-harness.js'
const warning={warning_id:1,name:'测试学生',class_id:1,student_id:7,type:'consecutive_low_score',
 level:'warning',status:'pending',condition_active:true,current_evidence:{records:[]}}
async function api(path){
 if(path==='/dashboard/classes')return {items:[{class_id:1,name:'任教班级'}]}
 if(path==='/warning/summary')return {total:1,critical_count:0,archived_count:0,checks:[]}
 return {items:[warning],total:1}
}
test('warning drilldown persists class/student, refresh restores it and close clears it',async()=>{
 const first=await mountDashboard('WarningCenter',{api})
 let search
 try{first.button('学生详细学情').props.onClick();await first.flush();search=first.location.search;assert.match(search,/student_class_id=1/);assert.match(search,/student_id=7/)}finally{first.unmount()}
 const restored=await mountDashboard('WarningCenter',{api},{search})
 try{
  const drawer=restored.all(e=>e.props.class==='child-stub')[0]
  assert(drawer);assert.equal(drawer.props['class-id'],1);assert.equal(drawer.props['student-id'],7)
  drawer.props.onClose();await restored.flush();assert.doesNotMatch(restored.location.search,/student_id|student_class_id/)
 }finally{restored.unmount()}
})
test('an unauthorized or malformed detail scope is discarded on refresh',async()=>{
 for(const search of ['?student_class_id=999&student_id=7','?student_class_id=1&student_id=-1']){
  const ui=await mountDashboard('WarningCenter',{api},{search})
  try{assert.equal(ui.all(e=>e.props.class==='child-stub').length,0);assert.doesNotMatch(ui.location.search,/student_id|student_class_id/)}finally{ui.unmount()}
 }
})
test('late class response after unmount does not rewrite the next route',async()=>{
 let resolve
 const ui=await mountDashboard('WarningCenter',{api:async path=>path==='/dashboard/classes'?new Promise(r=>resolve=r):api(path)},
 {search:'?student_class_id=1&student_id=7'})
 const previous=ui.location.search
 ui.unmount();resolve({items:[{class_id:1,name:'任教班级'}]});await ui.flush()
 assert.equal(ui.location.pathname,'/dashboard');assert.equal(ui.location.search,previous)
})
