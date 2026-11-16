import test from 'node:test'
import assert from 'node:assert/strict'
import {mountVisual} from './visual-harness.js'
import {mountPractice} from './practice-harness.js'
const content={blocks:[{asset_id:'f'.repeat(32),slot:'content',kind:'image'}]}
const question={content:'含图题',question_type:'fill_blank',options:null,answer:'H2O',analysis:'解析',knowledge_points:['化学式'],visual_content:content}
const hasImage=ui=>ui.all(n=>n.props['data-visual']===JSON.stringify(content)).length>0

test('student frozen exam reader passes the saved visual version to the image component',async()=>{
 const ui=await mountVisual('StudentExams',{route:{id:1,query:new URLSearchParams()},api:async()=>({name:'冻结考试',taken_at:'2026-11-01',state:'confirmed',score:5,max_score:5,items:[{item_id:1,score:5,max_score:5,question,answer:'H2O'}]})})
 try{assert.ok(hasImage(ui))}finally{ui.unmount()}
})
test('practice reader passes the item snapshot illustration',async()=>{
 const ui=await mountPractice(async path=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path.includes('/mastery'))return {knowledge_points:[]}
  if(path.endsWith('/7'))return {session_id:7,revision:1,state:'active',config:{knowledge_points:['化学式']},target_count:1,jobs:[],items:[{item_id:1,position:1,question,response:{answer:''},reason:{},state:'draft'}]}
  return {items:[],total:0}
 })
 try{assert.ok(hasImage(ui))}finally{ui.unmount()}
})
test('wrong notebook reader passes its authorized source snapshot illustration',async()=>{
 const row={wrong_id:1,available:true,question,error_count:1,trainings:[],revision:1,review_level:0}
 const ui=await mountPractice(async path=>path==='/review/summary'?{due:1}:path==='/wrong-questions/1'?row:path.includes('/history')?{items:[],legacy_history:[]}:{items:[row],total:1,stats:{},knowledge_points:['化学式']},'student','','ReviewWorkbench',{mode:'wrong'})
 try{ui.button('查看错题与解析').props.onClick();await ui.flush();assert.ok(hasImage(ui))}finally{ui.unmount()}
})
