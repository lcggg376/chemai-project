// Regression: switching mastery while the notebook first loads ignored the selection.
// Found during full regression on 2026-11-10.
// Report: qa-artifacts/regression-20261110/report.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

test('mastered selection during initial load wins over the older unmastered response',async()=>{
 let finishInitial;const calls=[]
 const result=content=>({items:[{wrong_id:1,is_mastered:true,mastery_source:'training',available:true,error_count:1,question:{content,knowledge_points:['化学式']}}],total:1,stats:{total:1,new_week:1,mastered:1},knowledge_points:['化学式']})
 const ui=await mountPractice(async path=>{
  if(path==='/review/summary')return {due:0,today_completed:0,mastered:1}
  calls.push(path)
  if(calls.length===1)return new Promise(resolve=>finishInitial=resolve)
  return result('已掌握的题目')
 },'student','','ReviewWorkbench',{mode:'wrong'})
 try{
  ui.all(e=>e.type==='select')[1].props['onUpdate:modelValue']('true');await ui.flush()
  assert.ok(calls.some(path=>path.includes('mastered=true')))
  assert.match(ui.text(ui.root),/已掌握的题目/)
  finishInitial(result('过时的待巩固结果'));await ui.flush()
  assert.match(ui.text(ui.root),/已掌握的题目/);assert.doesNotMatch(ui.text(ui.root),/过时的待巩固结果/)
 }finally{finishInitial?.(result('过时的待巩固结果'));ui.unmount()}
})
