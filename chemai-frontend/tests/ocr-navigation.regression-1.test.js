// Regression: OCR-QA-001 — rejecting browser Back cleared the batch/sheet URL.
// Found by /qa on 2026-11-09
// Report: .gstack/qa-reports/qa-report-localhost-ocr-2026-11-09.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountOCR} from './ocr-harness.js'

async function api(path){
 if(path==='/dashboard/classes')return {items:[{class_id:1,name:'一班'}]}
 if(path==='/ocr/capabilities')return {baidu:{configured:false},mineru:{configured:false},llm:{configured:false}}
 if(path.includes('/preview'))return new Blob(['image'])
 if(path.startsWith('/ocr/batches?'))return {items:[],total:0}
 if(path==='/ocr/batches/7')return {batch_id:7,revision:1,class_id:1,purpose:'answer_sheet',active:false,cancelled:false,status:'needs_review',saved:0,total:1,
  files:[{file_id:1,name:'card.png'}],pages:[{page_id:1,file_id:1,number:0,preview_ready:true,text:'原文',revision:1}],jobs:[],drafts:[],
  sheets:[{sheet_id:5,revision:1,student_id:1,student_name:'学生甲',paper_id:1,paper_name:'周测',taken_at:'2026-11-01T00:00:00Z',grouping_confirmed:true,state:'review',issues:[],record_id:null,attempts:[],page_ids:[1],answers:[]}]}
 return {items:[],total:0}
}

async function edit(ui){ui.button('编辑识别文字').props.onClick();await ui.flush();const field=ui.all(e=>e.type==='textarea')[0];field.props['onUpdate:modelValue']('未保存的修正');field.props.onInput();return field}

test('cancelled history navigation restores batch/sheet after shell rollback and retains text',async()=>{
 const ui=await mountOCR(api,{search:'?batch=7&sheet=5'})
 try{
  const field=await edit(ui);ui.win.confirm=()=>false
  let prevented=false
  ui.location.pathname='/dashboard';ui.location.search='?class_id=1'
  ui.listeners['practice-navigation']({preventDefault(){prevented=true}})
  // The shell synchronously rolls a rejected popstate back to its bare route.
  ui.location.pathname='/ocr-grading';ui.location.search=''
  await ui.flush()
  assert(prevented);assert.equal(ui.location.pathname,'/ocr-grading')
  assert.equal(ui.location.search,'?batch=7&sheet=5');assert.equal(field.props.value,'未保存的修正')
 }finally{ui.unmount()}
})

test('accepting discard permits navigation without restoring the OCR URL',async()=>{
 const ui=await mountOCR(api,{search:'?batch=7&sheet=5'})
 try{
  await edit(ui);ui.win.confirm=()=>true;let prevented=false
  ui.location.pathname='/dashboard';ui.location.search='?class_id=1'
  ui.listeners['practice-navigation']({preventDefault(){prevented=true}})
  await ui.flush()
  assert.equal(prevented,false);assert.equal(ui.location.pathname,'/dashboard');assert.equal(ui.location.search,'?class_id=1')
 }finally{ui.unmount()}
})

test('a queued cancelled-navigation restore cannot rewrite a route after unmount',async()=>{
 const ui=await mountOCR(api,{search:'?batch=7&sheet=5'})
 await edit(ui);ui.win.confirm=()=>false
 ui.listeners['practice-navigation']({preventDefault(){}})
 ui.unmount();ui.location.pathname='/diagnosis';ui.location.search=''
 await ui.flush()
 assert.equal(ui.location.pathname,'/diagnosis');assert.equal(ui.location.search,'')
})
