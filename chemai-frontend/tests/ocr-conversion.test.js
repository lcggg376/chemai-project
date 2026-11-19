import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountOCR} from './ocr-harness.js'

function legacyPaperInGrading(){
 return {batch_id:1,revision:7,class_id:1,purpose:'answer_sheet',active:false,cancelled:false,
  status:'needs_review',saved:0,total:0,files:[{file_id:1,name:'paper.png'}],jobs:[],drafts:[],sheets:[],
  pages:[{page_id:1,file_id:1,number:0,preview_ready:true,text:'1. 原始试卷题干\nA.甲\nB.乙\nC.丙\nD.丁',revision:1,
   provider:'baidu:doc_analysis',needs_review:true,content_document:null,
   extracted:{answers:[],questions:[{label:'1',data:{content:'原始试卷题干',question_type:'choice',
    options:'A.甲\nB.乙\nC.丙\nD.丁',answer:''}}]}}]}
}

async function mountLegacy(data=legacyPaperInGrading(),conversion){
 const calls=[]
 const ui=await mountOCR(async(path,options)=>{
  calls.push([path,options])
  if(path==='/dashboard/classes')return {items:[{class_id:1,name:'一班'}]}
  if(path==='/ocr/capabilities')return {baidu:{configured:true},mineru:{configured:false},llm:{configured:true}}
  if(path.startsWith('/banks'))return {items:[{bank_id:1,name:'我的题库'}],total:1}
  if(path.startsWith('/classes')||path.startsWith('/exams'))return {items:[],total:0}
  if(path.startsWith('/ocr/batches?'))return {items:[{batch_id:1,purpose:'answer_sheet',created_at:'2026-11-01T00:00:00Z'}],total:1}
  if(path==='/ocr/batches/1')return structuredClone(data)
  if(path==='/ocr/pages/1/preview')return new Blob(['image'])
  if(path==='/ocr/pages/1/content-rebuild')return {content_document:null}
  if(path==='/ocr/batches/1/convert-to-question-paper')return conversion?conversion(options):{batch_id:1,purpose:'question_paper'}
  throw new Error('Unexpected request '+path)
 },{search:'?batch=1'})
 return {ui,calls,posts:()=>calls.filter(([,options])=>options?.method==='POST')}
}

test('legacy paper evidence shows a purpose notice, but opening and cancelling conversion never writes',async()=>{
 const {ui,calls,posts}=await mountLegacy()
 try{
  assert.match(ui.text(ui.root),/识别到了试卷题目，尚未识别到学生作答/)
  assert.match(ui.text(ui.root),/不能把未识别当作未作答/)
  assert.ok(ui.all(e=>e.props.innerHTML?.includes('原始试卷题干')).length)
  assert.deepEqual(ui.redirects,[])
  assert.equal(posts().length,0)
  ui.button('转为试卷导入').props.onClick();await ui.flush()
  assert.equal(ui.all(e=>e.props.role==='dialog'&&e.props['aria-label']==='转为试卷导入').length,1)
  assert.ok(ui.button('确认转换并提取题目'))
  assert.equal(posts().length,0)
  ui.button('取消转换').props.onClick();await ui.flush()
  assert.equal(ui.button('确认转换并提取题目'),undefined)
  assert.equal(posts().length,0)
  assert.ok(calls.every(([,options])=>!options?.method||options.method==='GET'))
  assert.equal(ui.location.pathname,'/ocr-grading')
 }finally{ui.unmount()}
})

test('only explicit conversion confirmation posts the current revision and a request key, then redirects to import',async()=>{
 let body
 const {ui,posts}=await mountLegacy(undefined,options=>{
  body=JSON.parse(options.body)
  return {batch_id:1,purpose:'question_paper'}
 })
 try{
  ui.button('转为试卷导入').props.onClick();await ui.flush()
  assert.equal(posts().length,0)
  await ui.button('确认转换并提取题目').props.onClick();await ui.flush()
  assert.equal(posts().length,1)
  assert.equal(posts()[0][0],'/ocr/batches/1/convert-to-question-paper')
  assert.equal(body.revision,7)
  assert.equal(typeof body.request_key,'string')
  assert.ok(body.request_key.length>8)
  assert.deepEqual(ui.redirects,['/workbench?mode=ocr&batch=1'])
 }finally{ui.unmount()}
})

test('unsaved OCR text disables both conversion entry and an already-open confirmation',async()=>{
 const {ui,posts}=await mountLegacy()
 try{
  ui.button('转为试卷导入').props.onClick();await ui.flush()
  ui.button('编辑识别文字').props.onClick();await ui.flush()
  const input=ui.all(e=>e.type==='textarea')[0]
  input.props['onUpdate:modelValue']('未保存的题干修正');input.props.onInput();await ui.flush()
  assert.equal(ui.button('转为试卷导入').props.disabled,true)
  assert.equal(ui.button('确认转换并提取题目').props.disabled,true)
  // Handler-level protection also holds if a stale queued click arrives.
  await ui.button('确认转换并提取题目').props.onClick();await ui.flush()
  assert.equal(posts().length,0)
  assert.deepEqual(ui.redirects,[])
  assert.equal(input.props.value,'未保存的题干修正')
  assert.match(ui.text(ui.root),/请先保存或取消当前修改/)
 }finally{ui.unmount()}
})

test('active, cancelled, already-grouped or drafted batches cannot offer conversion',async()=>{
 const variants=[
  {active:true},
  {cancelled:true},
  {sheets:[{sheet_id:1,page_ids:[1],answers:[],attempts:[],issues:[],student_id:1,paper_id:1}]},
  {drafts:[{draft_id:1,revision:1,label:'1',data:{content:'已有草稿'},sources:[],imports:[]}]},
 ]
 for(const variant of variants){
  const {ui,posts}=await mountLegacy({...legacyPaperInGrading(),...variant})
  try{
   assert.equal(ui.button('转为试卷导入'),undefined)
   assert.equal(ui.button('确认转换并提取题目'),undefined)
   assert.equal(posts().length,0)
   assert.deepEqual(ui.redirects,[])
  }finally{ui.unmount()}
 }
})

test('conversion conflict preserves the review and waits for an explicit retry',async()=>{
 const {ui,posts}=await mountLegacy(undefined,()=>{throw Object.assign(Error('批次已被修改，请刷新后重试'),{status:409})})
 try{
  ui.button('转为试卷导入').props.onClick();await ui.flush()
  await ui.button('确认转换并提取题目').props.onClick();await ui.flush()
  assert.equal(posts().length,1)
  assert.deepEqual(ui.redirects,[])
  assert.match(ui.text(ui.root),/批次已被修改/)
  assert.ok(ui.button('取消转换'))
  assert.ok(ui.all(e=>e.props.innerHTML?.includes('原始试卷题干')).length)
 }finally{ui.unmount()}
})

test('student answers on another ungrouped page prevent converting the entire batch',async()=>{
 const data=legacyPaperInGrading()
 data.pages.push({...data.pages[0],page_id:2,number:1,extracted:{answers:[{label:'1',answer:'B'}],questions:[]}})
 const {ui,posts}=await mountLegacy(data)
 try{
  assert.match(ui.text(ui.root),/识别到了试卷题目/)
  assert.equal(ui.button('转为试卷导入'),undefined)
  assert.equal(posts().length,0)
  assert.deepEqual(ui.redirects,[])
 }finally{ui.unmount()}
})
