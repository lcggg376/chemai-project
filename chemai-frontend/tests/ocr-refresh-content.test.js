import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountOCR} from './ocr-harness.js'

function savedPaper(){
 const question={content:'教师保留的题干',question_type:'choice',options:['甲','乙','丙','丁'],answer:'B',analysis:'教师核对的解析',knowledge_points:['离子反应'],difficulty:'medium'}
 return {batch_id:1,revision:7,class_id:1,purpose:'question_paper',active:false,cancelled:false,status:'needs_review',saved:1,total:2,
  files:[{file_id:1,name:'paper.pdf'}],jobs:[],sheets:[],
  pages:[1,2].map(id=>({page_id:id,file_id:1,number:id-1,preview_ready:true,text:'第'+id+'页旧识别',revision:id+3,provider:'saved',needs_review:true,content_document:{blocks:[],formulas:[]}})),
  drafts:[1,2].map(id=>({draft_id:id,revision:3,label:String(id),data:{...question,visual_content:{blocks:[]}},sources:[{page_id:id,snippet:'第'+id+'页来源'}],imports:id===1?[{revision:3,question_id:91}]:[],audit:null,field_origins:{content:'teacher',analysis:'teacher'}}))}
}

async function setup(data=savedPaper(),refresh){
 const calls=[]
 const ui=await mountOCR(async(path,options)=>{
  calls.push([path,options])
  if(path==='/dashboard/classes')return {items:[{class_id:1,name:'一班'}]}
  if(path==='/ocr/capabilities')return {baidu:{configured:false},mineru:{configured:false},llm:{configured:false}}
  if(path.startsWith('/banks'))return {items:[{bank_id:1,name:'本人题库'}],total:1}
  if(path.startsWith('/classes')||path.startsWith('/exams'))return {items:[],total:0}
  if(path.startsWith('/ocr/batches?'))return {items:[{batch_id:1,purpose:data.purpose,created_at:'2026-11-01T00:00:00Z'}],total:1}
  if(path==='/ocr/batches/1')return structuredClone(data)
  if(path.endsWith('/preview'))return new Blob(['image'])
  if(path.endsWith('/refresh-draft-content'))return refresh?refresh(path,options):structuredClone(data)
  throw new Error('Unexpected request '+path)
 },{pathname:'/workbench',search:'?mode=ocr&batch=1',props:{initialPurpose:data.purpose,embedded:true}})
 if(data.purpose==='question_paper'){ui.button('原页与修正工具').props.onClick();await ui.flush()}
 return {ui,calls,posts:()=>calls.filter(([,options])=>options?.method==='POST')}
}

test('saved-page repair is explicit, posts the selected page revision and hydrates its returned draft without losing selection',async()=>{
 const initial=savedPaper(),updated=structuredClone(initial)
 updated.revision++;updated.pages[1].revision++;updated.pages[1].text='第2页修复后 $H_2O$'
 updated.drafts[1].revision++;updated.drafts[1].data.visual_content={blocks:[{kind:'image',asset_id:'a'.repeat(32),slot:'content'}]}
 const {ui,calls,posts}=await setup(initial,()=>structuredClone(updated))
 try{
  ui.button('逐题核对与入库').props.onClick();await ui.flush()
  ui.button('第2题').props.onClick();await ui.flush()
  ui.button('原页与修正工具').props.onClick();await ui.flush()
  await ui.button('第2页').props.onClick();await ui.flush()
  assert.equal(posts().length,0,'opening historical evidence is read-only')
  assert.equal(ui.button('修复本页公式与图表').props.disabled,false)
  await ui.button('修复本页公式与图表').props.onClick();await ui.flush()
  assert.equal(posts().length,1)
  assert.equal(posts()[0][0],'/ocr/pages/2/refresh-draft-content')
  assert.deepEqual(JSON.parse(posts()[0][1].body),{revision:5})
  assert.equal(calls.filter(([path])=>path==='/ocr/batches/1').length,1,'use the complete response instead of a stale extra fetch')
  assert.equal(ui.button('第2页').props['aria-pressed'],true)
  assert.ok(ui.all(e=>e.props.innerHTML?.includes('第2页修复后')).length)
  assert.match(ui.text(ui.root),/已基于已保存原图修复本页公式与图表/)
  assert.match(ui.text(ui.root),/教师修改和已入库题目保持不变/)
  ui.button('逐题核对与入库').props.onClick();await ui.flush()
  assert.equal(ui.button('第2题').props['aria-pressed'],true)
  const editor=ui.all(e=>e.props.class==='question-editor-stub')[0]
  assert.equal(editor.props.modelValue.content,'教师保留的题干')
  assert.equal(editor.props.modelValue.analysis,'教师核对的解析')
  assert.equal(editor.props.modelValue.visual_content.blocks[0].asset_id,'a'.repeat(32))
  ui.button('第1题').props.onClick();await ui.flush()
  assert.match(ui.text(ui.root),/本版本已入库/)
  assert.deepEqual(ui.redirects,[])
 }finally{ui.unmount()}
})

test('unsaved page edits disable repair and a queued handler cannot overwrite them',async()=>{
 const {ui,posts}=await setup()
 try{
  ui.button('编辑识别文字').props.onClick();await ui.flush()
  const input=ui.all(e=>e.type==='textarea')[0]
  input.props['onUpdate:modelValue']('尚未保存的人工修正');input.props.onInput();await ui.flush()
  assert.equal(ui.button('修复本页公式与图表').props.disabled,true)
  await ui.button('修复本页公式与图表').props.onClick();await ui.flush()
  assert.equal(posts().length,0)
  assert.equal(input.props.value,'尚未保存的人工修正')
  assert.match(ui.text(ui.root),/请先保存或取消当前修改/)
 }finally{ui.unmount()}
})

test('active or cancelled paper batches cannot repair; answer sheets never offer the action',async()=>{
 for(const variant of [{active:true},{cancelled:true},{purpose:'answer_sheet',drafts:[]}]){
  const {ui,posts}=await setup({...savedPaper(),...variant})
  try{
   const button=ui.button('修复本页公式与图表')
   if(variant.purpose==='answer_sheet')assert.equal(button,undefined)
   else{assert.equal(button.props.disabled,true);await button.props.onClick();await ui.flush()}
   assert.equal(posts().length,0)
  }finally{ui.unmount()}
 }
})

test('repair blocks duplicate requests and preserves the review when its revision conflicts',async()=>{
 let reject
 const {ui,posts}=await setup(undefined,()=>new Promise((resolve,fail)=>{reject=fail}))
 try{
  const action=ui.button('修复本页公式与图表').props.onClick,pending=action()
  await ui.flush()
  assert.equal(ui.button('修复本页公式与图表').props.disabled,true)
  await action();await ui.flush();assert.equal(posts().length,1)
  reject(Object.assign(Error('页面版本已变化，请刷新后重试'),{status:409}))
  await pending;await ui.flush()
  assert.equal(posts().length,1)
  assert.match(ui.text(ui.root),/页面版本已变化/)
  assert.ok(ui.all(e=>e.props.innerHTML?.includes('第1页旧识别')).length)
  assert.equal(ui.button('第1页').props['aria-pressed'],true)
  assert.equal(ui.button('修复本页公式与图表').props.disabled,false)
 }finally{ui.unmount()}
})
