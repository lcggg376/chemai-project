import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountOCR} from './ocr-harness.js'
import {mountWorkbench} from './workbench-harness.js'

const makeBatch=()=>({batch_id:1,revision:2,class_id:1,purpose:'answer_sheet',active:false,cancelled:false,status:'needs_review',saved:0,total:1,
 files:[{file_id:1,name:'card.png'}],pages:[{page_id:1,file_id:1,number:0,preview_ready:true,text:'原始识别',revision:1,provider:'baidu:doc_analysis',needs_review:true}],
 jobs:[],drafts:[],sheets:[{sheet_id:1,revision:1,student_id:1,student_name:'学生甲',paper_id:1,paper_name:'周测',taken_at:'2026-11-01T00:00:00Z',grouping_confirmed:true,state:'review',issues:[],record_id:null,attempts:[],page_ids:[1],
 answers:[{draft_id:1,revision:1,label:'1',answer:'B',observed:true,blank_confirmed:false,max_score:'6',final_score:null,reason:'',confirmed:false,suggestion:{score:'3',reason:'过程部分正确'},question:{content:'水的化学式？',question_type:'choice',answer:'B',options:[]}}]}]})
function base(path){if(path==='/dashboard/classes')return {items:[{class_id:1,name:'一班'}]};if(path==='/ocr/capabilities')return {baidu:{configured:false},mineru:{configured:false},llm:{configured:false}};if(path.startsWith('/banks'))return {items:[{bank_id:1,name:'本人题库'}],total:1};if(path.startsWith('/classes'))return {items:[{student_id:1,display_name:'学生甲',student_number:'001'}],total:1};if(path.startsWith('/exams'))return {items:[],total:0};if(path.startsWith('/ocr/batches?'))return {items:[{batch_id:1,purpose:'answer_sheet',created_at:'2026-11-01T00:00:00Z'}],total:1};if(path.includes('/preview'))return new Blob(['image']);return makeBatch()}

test('OCR deep link is teacher-only in the application shell',async()=>{
 const ui=await mountWorkbench(async()=>({items:[],total:0}),'/ocr-grading','student')
 try{assert.equal(ui.location.pathname,'/diagnosis');assert.equal(ui.button('答题卡批改'),undefined)}finally{ui.unmount()}
})
test('OCR reload retains batch/sheet and fetches a protected blob preview',async()=>{
 const calls=[];const ui=await mountOCR(async(p,o)=>{calls.push([p,o]);return base(p)},{search:'?batch=1&sheet=1'})
 try{assert.match(ui.text(ui.root),/批次 #1/);assert.match(ui.text(ui.root),/需人工核对/);assert.match(ui.location.search,/sheet=1/);assert(calls.some(([p,o])=>p==='/ocr/pages/1/preview'&&o.responseType==='blob'));assert.equal(ui.timers.size,0)}finally{ui.unmount();assert(ui.revoked.length)}
})

test('question paper opens at one-question review and identifies missing required fields',async()=>{
 const data=makeBatch();data.purpose='question_paper';data.sheets=[]
 data.drafts=[{draft_id:1,revision:1,label:'1',data:{content:'题干',question_type:'choice',options:['A项','B项','C项','D项'],answer:'',knowledge_points:[]},sources:[{page_id:1,snippet:'源文',origin:'extracted'}],imports:[],audit:null}]
 const calls=[];const ui=await mountOCR(async(p,o)=>{calls.push([p,o]);return p==='/ocr/batches/1'?data:base(p)},{pathname:'/workbench',search:'?mode=ocr&batch=1',props:{initialPurpose:'question_paper',embedded:true}})
 try{
  assert.ok(ui.button('检查题目，准备入库').props.disabled)
  assert.match(ui.text(ui.root),/还需补齐：标准答案、知识点/)
  assert.equal(ui.button('编辑识别文字'),undefined)
  ui.button('原页与修正工具').props.onClick();await ui.flush()
  assert.ok(ui.button('编辑识别文字'))
  assert.ok(calls.every(([,options])=>!options?.method||options.method==='GET'))
 }finally{ui.unmount()}
})

test('cross-page continuation notice opens the exact source page without changing content',async()=>{
 const data=makeBatch();data.purpose='question_paper';data.sheets=[]
 data.pages.push({...data.pages[0],page_id:2,number:1,text:'上一题解析续文',extracted:{notes:['本页开头可能是上一题续文，请核对并合并解析。']}})
 const calls=[];const ui=await mountOCR(async(p,o)=>{calls.push([p,o]);return p==='/ocr/batches/1'?data:base(p)},{pathname:'/workbench',search:'?mode=ocr&batch=1',props:{initialPurpose:'question_paper',embedded:true}})
 try{
  const details=ui.all(e=>e.type==='details'&&e.props.class==='paper-details')[0]
  assert.match(ui.text(details),/第2页\s*本页开头可能是上一题续文/)
  await ui.button('第2页').props.onClick();await ui.flush()
  const pageSelect=ui.all(e=>e.type==='select'&&e.props['aria-label']==='选择原页')[0]
  assert.equal(pageSelect.props.value,2)
  assert.ok(ui.all(e=>e.props.innerHTML?.includes('上一题解析续文')).length)
  assert.ok(calls.some(([p])=>p==='/ocr/pages/2/preview'))
  assert.ok(calls.every(([,o])=>!o?.method||o.method==='GET'))
 }finally{ui.unmount()}
})
test('history deletion confirms the selected revision, clears its workspace and can be undone',async()=>{
 const data=makeBatch(),calls=[];let removed=false
 const ui=await mountOCR(async(p,o)=>{
  calls.push([p,o])
  if(p==='/ocr/batches/1'&&o?.method==='DELETE'){assert.equal(JSON.parse(o.body).revision,2);removed=true;return {batch_id:1,revision:3,deleted:true}}
  if(p==='/ocr/batches/1/restore'){assert.equal(JSON.parse(o.body).revision,3);removed=false;return data}
  if(p.startsWith('/ocr/batches?'))return {items:removed?[]:[{batch_id:1,purpose:'answer_sheet',created_at:'2026-11-01T00:00:00Z'}],total:removed?0:1}
  return p==='/ocr/batches/1'?data:base(p)
 },{search:'?batch=1'})
 try{
  await ui.button('删除').props.onClick();await ui.flush()
  assert.ok(ui.button('确认删除批次'))
  assert.ok(calls.every(([,o])=>o?.method!=='DELETE'))
  ui.all(e=>e.type==='button'&&ui.text(e)==='取消')[0].props.onClick();await ui.flush()
  assert.equal(ui.button('确认删除批次'),undefined)
  await ui.button('删除').props.onClick();await ui.flush()
  await ui.button('确认删除批次').props.onClick();await ui.flush()
  assert.equal(ui.location.search,'')
  assert.equal(removed,true)
  assert.match(ui.text(ui.root),/共0批/)
  await ui.button('撤销删除').props.onClick();await ui.flush()
  assert.equal(removed,false)
  assert.match(ui.text(ui.root),/共1批/)
 }finally{ui.unmount()}
})

test('dirty OCR corrections survive a refused navigation and stop polling on teardown',async()=>{
 const data=makeBatch();data.active=true
 const ui=await mountOCR(async p=>p==='/ocr/batches/1'?data:base(p),{search:'?batch=1'})
 try{ui.button('编辑识别文字').props.onClick();await ui.flush();const textarea=ui.all(e=>e.type==='textarea')[0];textarea.props['onUpdate:modelValue']('人工修正');textarea.props.onInput();await ui.flush();ui.win.confirm=()=>false;let prevented=false;ui.listeners['practice-navigation']({preventDefault(){prevented=true}});assert(prevented);assert.equal(textarea.props.value,'人工修正');assert([...ui.timers.values()].every(t=>t.ms===5000))}finally{ui.unmount();assert.equal(ui.timers.size,0)}
})

test('cancelling history deletion preserves unsaved text and navigation protection',async()=>{
 const ui=await mountOCR(async p=>base(p),{search:'?batch=1'})
 try{
  ui.button('编辑识别文字').props.onClick();await ui.flush()
  const field=ui.all(e=>e.type==='textarea')[0]
  field.props['onUpdate:modelValue']('必须保留的未保存文字');field.props.onInput();await ui.flush()
  await ui.button('删除').props.onClick();await ui.flush()
  ui.all(e=>e.type==='button'&&ui.text(e)==='取消')[0].props.onClick();await ui.flush()
  assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'必须保留的未保存文字')
  ui.win.confirm=()=>false
  let prevented=false;ui.listeners['practice-navigation']({preventDefault(){prevented=true}})
  assert.equal(prevented,true)
 }finally{ui.unmount()}
})
test('AI suggestion never enables formal publication until teacher confirms',async()=>{
 const calls=[];const ui=await mountOCR(async(p,o)=>{calls.push([p,o]);return base(p)},{search:'?batch=1&sheet=1'})
 try{ui.button('2 · 试卷').props.onClick();await ui.flush();assert.equal(ui.button('教师确认，录入').props.disabled,true);assert.match(ui.text(ui.root),/AI建议：3/);assert(!calls.some(([p])=>p.endsWith('/publish')))}finally{ui.unmount()}
})

test('switching OCR steps cannot discard unsaved source corrections after cancel',async()=>{
 const ui=await mountOCR(async p=>base(p),{search:'?batch=1'})
 try{
  ui.button('编辑识别文字').props.onClick();await ui.flush()
  const textarea=ui.all(e=>e.type==='textarea')[0]
  textarea.props['onUpdate:modelValue']('保留当前选区对应的修正');textarea.props.onInput();await ui.flush()
  ui.win.confirm=()=>false;ui.button('2 · 试卷').props.onClick();await ui.flush()
  assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'保留当前选区对应的修正')
  assert.equal(ui.button('保存文本修正').props.disabled,false)
  ui.win.confirm=()=>true;ui.button('2 · 试卷').props.onClick();await ui.flush()
  assert.match(ui.text(ui.root),/试卷配置与学生页面分组/)
 }finally{ui.unmount()}
})
test('authorization loss clears OCR source and editable student content',async()=>{
 let denied=false;const ui=await mountOCR(async p=>{if(denied&&p==='/ocr/batches/1')throw Object.assign(Error('无权访问'),{status:404});return base(p)},{search:'?batch=1'})
 try{denied=true;await ui.button('批次 #1').props.onClick();await ui.flush();assert.doesNotMatch(ui.text(ui.root),/原始识别/);assert.doesNotMatch(ui.location.search,/batch=1/)}finally{ui.unmount()}
})
test('OCR revision conflict compares server content before explicitly rebasing local text',async()=>{
 let conflict=false,body
 const server=makeBatch()
 const ui=await mountOCR(async(p,o)=>{if(o?.method==='PATCH'){body=JSON.parse(o.body);if(!conflict){conflict=true;server.pages[0].revision=2;server.pages[0].text='另一教师端的新修正';throw Object.assign(Error('版本已变化'),{status:409})}return server}return p==='/ocr/batches/1'?structuredClone(server):base(p)},{search:'?batch=1'})
 try{ui.button('编辑识别文字').props.onClick();await ui.flush();const textarea=ui.all(e=>e.type==='textarea')[0];textarea.props['onUpdate:modelValue']('保留的本地修正');textarea.props.onInput();await ui.button('保存文本修正').props.onClick();await ui.flush();assert.match(ui.text(ui.root),/本地输入已保留/);await ui.button('读取服务器当前版本').props.onClick();await ui.flush();assert.match(ui.text(ui.root),/下方为服务器当前内容/);ui.button('已核对服务器内容').props.onClick();await ui.flush();await ui.button('保存文本修正').props.onClick();assert.equal(body.revision,2);assert.equal(body.text,'保留的本地修正')}finally{ui.unmount()}
})

test('an ambiguous formula candidate requires an explicit current-text selection',async()=>{
 const data=makeBatch();data.pages[0].text='水是HO'
 data.pages[0].content_document={blocks:[{id:'l',text:'水是HO'}],formulas:[{id:'f',line_id:'l',source:'H _ { 2 } O',latex:'H_{2}O',status:'needs_review',reason:'待核对'}]}
 const ui=await mountOCR(async p=>p==='/ocr/batches/1'?structuredClone(data):base(p),{search:'?batch=1'})
 try{
  ui.button('编辑识别文字').props.onClick();await ui.flush()
  ui.button('用此候选').props.onClick();await ui.flush();assert.match(ui.text(ui.root),/先在识别内容中选中/)
  const text=ui.all(e=>e.type==='textarea')[0]
  text.props.onSelect({target:{selectionStart:2,selectionEnd:4}})
  ui.button('用此候选').props.onClick();await ui.flush()
  assert.equal(text.props.value,'水是$H_{2}O$')
  assert.match(ui.all(e=>e.props.innerHTML)[0].props.innerHTML,/katex/)
 }finally{ui.unmount()}
})


test('embedded paper upload preserves the workbench route and uses question-paper purpose',async()=>{
 const data=makeBatch();data.purpose='question_paper';data.sheets=[]
 let uploadedPurpose
 const ui=await mountOCR(async(p,o)=>{
  if(p==='/ocr/batches'&&o?.method==='POST'){uploadedPurpose=o.body.get('purpose');return {batch_id:1}}
  return p==='/ocr/batches/1'?data:base(p)
 },{pathname:'/workbench',search:'?mode=ocr',props:{initialPurpose:'question_paper',embedded:true}})
 try{
  assert.match(ui.text(ui.root),/点击选择或拖入试卷/)
  assert.doesNotMatch(ui.text(ui.root),/材料用途/)
  const input=ui.all(e=>e.type==='input'&&e.props.type==='file')[0]
  input.props.onChange({target:{files:[new File(['test'],'paper.png',{type:'image/png'})]}});await ui.flush()
  await ui.button('上传并准备预览').props.onClick();await ui.flush()
  assert.equal(uploadedPurpose,'question_paper')
  assert.equal(ui.location.pathname,'/workbench')
  assert.equal(new URLSearchParams(ui.location.search).get('mode'),'ocr')
  assert.equal(new URLSearchParams(ui.location.search).get('batch'),'1')
  ui.button('新建上传').props.onClick();await ui.flush()
  assert.equal(ui.location.pathname,'/workbench')
  assert.equal(ui.location.search,'?mode=ocr')
  assert.match(ui.text(ui.root),/点击选择或拖入试卷/)
 }finally{ui.unmount()}
})

test('embedded OCR refuses navigation without losing the workbench route or source edits',async()=>{
 const data=makeBatch();data.purpose='question_paper';data.sheets=[]
 const ui=await mountOCR(async p=>p==='/ocr/batches/1'?data:base(p),{
  pathname:'/workbench',search:'?mode=ocr&batch=1',props:{initialPurpose:'question_paper',embedded:true}
 })
 try{
  ui.button('编辑识别文字').props.onClick();await ui.flush()
  const input=ui.all(e=>e.type==='textarea')[0]
  input.props['onUpdate:modelValue']('正在修改的题干');input.props.onInput();await ui.flush()
  ui.win.confirm=()=>false
  let prevented=false
  ui.location.pathname='/exam-banks';ui.location.search=''
  ui.listeners['practice-navigation']({preventDefault(){prevented=true}});await ui.flush()
  assert.equal(prevented,true)
  assert.equal(ui.location.pathname,'/workbench')
  assert.equal(new URLSearchParams(ui.location.search).get('mode'),'ocr')
  assert.equal(new URLSearchParams(ui.location.search).get('batch'),'1')
  assert.equal(input.props.value,'正在修改的题干')
 }finally{ui.unmount()}
})

test('grading entry has one fixed upload purpose and requests only answer-sheet history pages',async()=>{
 const calls=[];let uploadedPurpose
 const ui=await mountOCR(async(p,o)=>{
  calls.push([p,o])
  if(p.startsWith('/ocr/batches?'))return {items:[],total:41}
  if(p==='/ocr/batches'&&o?.method==='POST'){uploadedPurpose=o.body.get('purpose');return {batch_id:1}}
  return base(p)
 })
 try{
  assert.doesNotMatch(ui.text(ui.root),/材料用途|试卷导入题库/)
  assert.match(ui.text(ui.root),/上传与批改记录/)
  await ui.button('下一页批次').props.onClick();await ui.flush()
  assert.ok(calls.some(([p])=>p==='/ocr/batches?offset=20&limit=20&purpose=answer_sheet'))
  const input=ui.all(e=>e.type==='input'&&e.props.type==='file')[0]
  input.props.onChange({target:{files:[new File(['test'],'answer.png',{type:'image/png'})]}});await ui.flush()
  await ui.button('上传并准备预览').props.onClick();await ui.flush()
  assert.equal(uploadedPurpose,'answer_sheet')
 }finally{ui.unmount()}
})

test('paper-import history uses its own purpose filter and matching total',async()=>{
 const calls=[]
 const ui=await mountOCR(async(p,o)=>{
  calls.push([p,o])
  if(p.startsWith('/ocr/batches?'))return {items:[{batch_id:2,purpose:'question_paper',created_at:'2026-11-01T00:00:00Z'}],total:1}
  return base(p)
 },{pathname:'/workbench',search:'?mode=ocr',props:{initialPurpose:'question_paper',embedded:true}})
 try{
  assert.ok(calls.some(([p])=>p==='/ocr/batches?offset=0&limit=20&purpose=question_paper'))
  assert.match(ui.text(ui.root),/试卷导入记录/)
  assert.match(ui.text(ui.root),/共1批/)
  assert.equal(ui.button('下一页批次').props.disabled,true)
 }finally{ui.unmount()}
})

test('legacy paper deep link redirects to the import workspace and preserves question source',async()=>{
 const data=makeBatch();data.purpose='question_paper';data.sheets=[]
 const calls=[]
 const ui=await mountOCR(async(p,o)=>{
  calls.push([p,o])
  if(p==='/ocr/questions/12/source')return {batch_id:1,draft_id:8}
  return p==='/ocr/batches/1'?data:base(p)
 },{search:'?question_id=12'})
 try{
  assert.deepEqual(ui.redirects,['/workbench?mode=ocr&batch=1&question_id=12'])
  assert.equal(ui.button('开始识别'),undefined)
  assert.ok(calls.every(([,o])=>!o?.method||o.method==='GET'))
 }finally{ui.unmount()}
})

test('answer-sheet deep link in import workspace redirects back to grading with its sheet',async()=>{
 const ui=await mountOCR(async p=>base(p),{pathname:'/workbench',search:'?mode=ocr&batch=1&sheet=1',props:{initialPurpose:'question_paper',embedded:true}})
 try{
  assert.deepEqual(ui.redirects,['/ocr-grading?batch=1&sheet=1'])
  assert.equal(ui.button('开始识别'),undefined)
 }finally{ui.unmount()}
})

test('a rejected cross-purpose deep link never redirects or exposes batch content',async()=>{
 const ui=await mountOCR(async p=>{if(p==='/ocr/batches/1')throw Object.assign(Error('无权访问'),{status:404});return base(p)},{search:'?batch=1'})
 try{
  assert.deepEqual(ui.redirects,[])
  assert.match(ui.text(ui.root),/无权访问/)
  assert.equal(ui.button('开始识别'),undefined)
 }finally{ui.unmount()}
})
