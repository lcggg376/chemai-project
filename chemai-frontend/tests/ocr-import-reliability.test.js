import test from 'node:test'
import assert from 'node:assert/strict'
import {mountOCR} from './ocr-harness.js'

const settings={pathname:'/workbench',search:'?mode=ocr&batch=1',props:{initialPurpose:'question_paper',embedded:true}}
function page(pageId,fileId,number=0){
 return {page_id:pageId,file_id:fileId,number,revision:1,preview_ready:true,text:'原识别文字',geometry:{},content_document:{blocks:[],formulas:[]}}
}
function paper(overrides={}){
 return {
  purpose:'question_paper',batch_id:1,revision:1,class_id:1,active:false,cancelled:false,status:'partial',
  name:'期末试卷',created_at:'2026-11-01T08:00:00Z',files:[{file_id:7,name:'试卷上半.pdf'},{file_id:8,name:'试卷下半.pdf'}],
  pages:[page(71,7),page(81,8)],paper_groups:[[7,8]],drafts:[],sheets:[],jobs:[],
  ...overrides,
 }
}
function progress(batch,overrides={}){
 return {
  pages:batch.pages.map(p=>({page_id:p.page_id,file_id:p.file_id,number:p.number,revision:p.revision,preview_ready:p.preview_ready,state:'succeeded'})),
  page_counts:{succeeded:batch.pages.length},question_counts:{ready:0,extracted:0,pending:0,failed:0,saved:0},
  expected_questions:null,missing_labels:[],pending_questions:[],can_retry:false,...overrides,
 }
}
function snapshot(batch){
 const {batch_id,revision,active,cancelled,status,purpose,progress}=batch
 const draft_versions=batch.drafts.map(({draft_id,revision,label,sources,imports})=>({
  draft_id,revision,label,page_id:sources[0]?.page_id,review_state:imports.length?'saved':'review',
 }))
 return {batch_id,revision,active,cancelled,status,purpose,progress,draft_versions}
}
function service(path,batch,history=[batch]){
 if(path==='/dashboard/classes')return {items:[{class_id:1,name:'一班'}]}
 if(path==='/ocr/capabilities')return {baidu:{configured:true},mineru:{configured:false},llm:{configured:true}}
 if(path.startsWith('/banks')||path.startsWith('/classes')||path.startsWith('/exams'))return {items:[],total:0}
 if(path.startsWith('/ocr/batches?'))return {items:history,total:history.length}
 if(path.includes('/preview'))return new Blob(['fixture image'])
 if(path==='/ocr/batches/'+batch.batch_id)return batch
 throw new Error('Unexpected path '+path)
}
function click(ui,name){return ui.button(name).props.onClick()}
function poll(ui){return [...ui.timers.values()][0].fn()}
function draft(id,label,pageId,overrides={}){
 return {draft_id:id,label,revision:1,sources:[{page_id:pageId}],imports:[],
  data:{content:'试卷题干',question_type:'choice',options:['甲','乙','丙','丁'],answer:'A',knowledge_points:['化学式']},...overrides}
}

test('paper actions use current page progress and labels even after partial publication',async()=>{
 const batch=paper()
 batch.progress=progress(batch,{
  pages:[{...batch.pages[0],state:'failed',error:'识别超时'},{...batch.pages[1],state:'succeeded'}],
  page_counts:{failed:1,succeeded:1},question_counts:{ready:1,extracted:1,pending:1,failed:0,saved:1},
  expected_questions:3,missing_labels:['2','3'],pending_questions:[{label:'2',needed_page_id:71,reason:'缺少续页'}],can_retry:true,
 })
 const changes=[]
 const ui=await mountOCR(async(path,options)=>{
  if(options?.method==='POST'){changes.push([path,JSON.parse(options.body)]);return batch}
  return service(path,batch)
 },settings)
 try{
  const summary=ui.all(e=>e.props.class?.includes('ocr-batch-summary'))[0]
  assert.match(ui.text(summary),/期末试卷/)
  assert.doesNotMatch(ui.text(summary),/批次 #1|#71/)
  assert.match(ui.text(summary),/已识别 1 \/ 2 页/)
  assert.match(ui.text(summary),/预计 3 题 · 已提取 1 题 · 已入库 1 题/)
  const details=ui.all(e=>e.type==='details'&&e.children.some(c=>c.type==='summary'&&ui.text(c).includes('处理详情')),summary)[0]
  assert.ok(details)
  assert.ok(!details.props.open)
  assert.match(ui.text(details),/2、3/)
  assert.match(ui.text(details),/文件1 · 第1页/)
  assert.doesNotMatch(ui.text(summary),/试卷(?:上|下)半\.pdf/)
  assert.equal(ui.button('开始识别'),undefined)
  assert.equal(ui.button('提取已识别题目').props.disabled,false)
  await click(ui,'提取已识别题目')
  await click(ui,'重试失败页')
  assert.deepEqual(changes.map(([path,body])=>[path,body.revision,typeof body.request_key]),[
   ['/ocr/batches/1/extract',1,'string'],['/ocr/batches/1/retry',1,'string'],
  ])
 }finally{ui.unmount()}
})

test('paper grouping sends only confirmed groups in the order chosen by the teacher',async()=>{
 const batch=paper({paper_groups:[]})
 batch.progress=progress(batch)
 const changes=[]
 const ui=await mountOCR(async(path,options)=>{
  if(path.endsWith('/paper-groups')){
   changes.push(JSON.parse(options.body))
   return {...batch,revision:2,paper_groups:changes[0].groups}
  }
  return service(path,batch)
 },settings)
 try{
  await click(ui,'确认分卷顺序');await ui.flush()
  const box=ui.all(e=>e.type==='input'&&e.props.value===7)[0]
  box.props['onUpdate:modelValue']([7,8]);await ui.flush()
  await click(ui,'将选中文件编为同一卷');await ui.flush()
  const reorder=ui.all(e=>e.type==='button'&&e.props['aria-label']==='上移 文件2')[0]
  reorder.props.onClick();await ui.flush()
  await click(ui,'保存分卷顺序');await ui.flush()
  assert.deepEqual(changes,[{revision:1,groups:[[8,7]]}])
  assert.match(ui.text(ui.root),/已确认 1 组分卷/)
 }finally{ui.unmount()}
})

test('continuous file suggestion needs confirmation and saved evidence can be refreshed with zero ready questions',async()=>{
 const batch=paper({paper_groups:[]})
 batch.progress=progress(batch,{can_extract:true,stale_evidence_pages:2,suggested_paper_groups:[[7,8]]})
 const commands=[]
 const ui=await mountOCR(async(path,options)=>{
  if(options?.method==='POST'){
   commands.push([path,JSON.parse(options.body)])
   if(path.endsWith('/paper-groups'))return {...batch,revision:2,paper_groups:[[7,8]],progress:{...batch.progress,suggested_paper_groups:[]}}
   return batch
  }
  return service(path,batch)
 },settings)
 try{
  assert.match(ui.text(ui.root),/发现连续页码/)
  await click(ui,'确认分卷顺序');await ui.flush()
  assert.equal(commands.length,0)
  assert.equal(ui.button('保存分卷顺序').props.disabled,false)
  await click(ui,'保存分卷顺序');await ui.flush()
  assert.deepEqual(commands[0],['/ocr/batches/1/paper-groups',{revision:1,groups:[[7,8]]}])
  await click(ui,'更新图文并提取');await ui.flush()
  assert.equal(commands[1][0],'/ocr/batches/1/extract')
 }finally{ui.unmount()}
})

test('the main extraction action confirms a detected split before sending either command',async()=>{
 const files=[{file_id:7,name:'化学试卷-1-12.pdf'},{file_id:8,name:'化学试卷-13-24.pdf'}]
 const batch=paper({files,paper_groups:[],pages:[page(71,7),page(72,8)]})
 batch.progress=progress(batch,{can_extract:true,stale_evidence_pages:2,suggested_paper_groups:[[7,8]]})
 const commands=[]
 const grouped={...batch,revision:3,paper_groups:[[7,8]],progress:{...batch.progress,suggested_paper_groups:[]}}
 const ui=await mountOCR(async(path,options)=>{
  if(options?.method==='POST'){
   commands.push([path,JSON.parse(options.body)])
   return path.endsWith('/paper-groups')?grouped:{...grouped,revision:4}
  }
  return service(path,batch)
 },settings)
 try{
  await click(ui,'核对分卷并提取');await ui.flush()
  assert.deepEqual(commands,[])
  assert.match(ui.text(ui.root),/小问可能跨文件/)
  await click(ui,'确认分卷并提取');await ui.flush()
  assert.deepEqual(commands[0],['/ocr/batches/1/paper-groups',{revision:batch.revision,groups:[[7,8]]}])
  assert.equal(commands[1][0],'/ocr/batches/1/extract')
  assert.equal(commands[1][1].revision,3)
 }finally{ui.unmount()}
})

test('a suggested split can still be extracted as independent papers by explicit choice',async()=>{
 const batch=paper({files:[{file_id:7,name:'化学-1-12.pdf'},{file_id:8,name:'化学-13-24.pdf'}],
  paper_groups:[],pages:[page(71,7),page(72,8)]})
 batch.progress=progress(batch,{can_extract:true,suggested_paper_groups:[[7,8]]})
 const commands=[]
 const ui=await mountOCR(async(path,options)=>{
  if(options?.method==='POST'){commands.push(path);return batch}
  return service(path,batch)
 },settings)
 try{
  await click(ui,'核对分卷并提取');await ui.flush()
  assert.deepEqual(commands,[])
  await click(ui,'按现有分组提取');await ui.flush()
  assert.deepEqual(commands,['/ocr/batches/1/extract'])
 }finally{ui.unmount()}
})

test('a 24-page split paper keeps filenames out of its compact original-page navigation',async()=>{
 const title='二〇二六年度化学期末考试分卷核对用解析完整教学教研验收材料附加说明及来源编号'
 const files=[{file_id:7,name:title+'上卷.pdf'},{file_id:8,name:title+'下卷.pdf'}]
 const pages=files.flatMap((file,index)=>Array.from({length:12},(_,number)=>page(100+index*12+number,file.file_id,number)))
 const batch=paper({name:files[0].name,files,pages})
 batch.progress=progress(batch)
 const calls=[]
 const ui=await mountOCR(async(path)=>{calls.push(path);return service(path,batch)},settings)
 try{
  const controls=ui.all(e=>e.type==='select'&&e.props['aria-label']==='选择原页')
  assert.equal(controls.length,1)
  const [selector]=controls
  const labels=selector.children.filter(e=>e.type==='option').map(ui.text)
  assert.equal(labels.length,24)
  assert.equal(labels[0],'文件1 · 第1页')
  assert.equal(labels[12],'文件2 · 第1页')
  assert.equal(ui.button('上一页').props.disabled,true)
  await selector.props.onChange({target:{value:'123'}});await ui.flush()
  assert.equal(ui.all(e=>e.type==='select'&&e.props['aria-label']==='选择原页')[0].props.value,123)
  assert.equal(ui.button('下一页').props.disabled,true)
  assert.ok(calls.includes('/ocr/pages/123/preview'))
  for(const file of files)assert.ok(!ui.text(ui.root).includes(file.name))
 }finally{ui.unmount()}
})

test('paper polls use compact progress and fetch the visible source only when it changes',async()=>{
 const initial=paper({active:true})
 initial.progress=progress(initial)
 let next=initial
 const calls=[]
 const ui=await mountOCR(async(path)=>{
  calls.push(path)
  if(path.endsWith('?view=progress'))return snapshot(next)
  if(path==='/ocr/pages/71/detail')return next.pages[0]
  return service(path,initial)
 },settings)
 try{
  calls.length=0
  await poll(ui)
  assert.deepEqual(calls,['/ocr/batches/1?view=progress'])
  next={...initial,revision:2,pages:[{...initial.pages[0],revision:2,text:'更新的识别文字'},initial.pages[1]]}
  next.progress=progress(next)
  calls.length=0
  await poll(ui)
  assert.deepEqual(calls,['/ocr/batches/1?view=progress','/ocr/pages/71/detail'])
  assert.ok(ui.all(e=>e.props.innerHTML?.includes('更新的识别文字')).length)
 }finally{ui.unmount()}
})

test('the preview is loaded when preparation finishes without changing a page revision',async()=>{
 const initial=paper({active:true,pages:[{...page(71,7),preview_ready:false}]})
 initial.progress=progress(initial)
 const next={...initial,revision:2,active:false,pages:[page(71,7)]}
 next.progress=progress(next,{page_counts:{unsubmitted:1}})
 const calls=[]
 const ui=await mountOCR(async path=>{
  calls.push(path)
  if(path.endsWith('?view=progress'))return snapshot(next)
  if(path==='/ocr/pages/71/detail')return next.pages[0]
  return service(path,initial)
 },settings)
 try{
  calls.length=0
  await poll(ui);await ui.flush()
  assert.deepEqual(calls,['/ocr/batches/1?view=progress','/ocr/pages/71/detail','/ocr/pages/71/preview'])
  assert.equal(ui.button('开始识别').props.disabled,false)
 }finally{ui.unmount()}
})

test('a late preview for the previous page cannot replace the selected page',async()=>{
 const initial=paper({active:true,pages:[{...page(71,7),preview_ready:false},page(81,8)]})
 initial.progress=progress(initial)
 const next={...initial,revision:2,pages:[page(71,7),{...page(81,8),revision:2}]}
 next.progress=progress(next)
 let resolveFirst,resolveSecond,startedFirst,startedSecond
 const first=new Promise(done=>{resolveFirst=done}),second=new Promise(done=>{resolveSecond=done})
 const firstRequested=new Promise(done=>{startedFirst=done}),secondRequested=new Promise(done=>{startedSecond=done})
 const ui=await mountOCR(async path=>{
  if(path.endsWith('?view=progress'))return snapshot(next)
  if(path==='/ocr/pages/71/detail')return next.pages[0]
  if(path==='/ocr/pages/71/preview'){startedFirst();return first}
  if(path==='/ocr/pages/81/detail'){startedSecond();return second}
  return service(path,initial)
 },settings)
 try{
  const pending=poll(ui)
  await firstRequested
  const switching=click(ui,'下一页')
  await secondRequested
  resolveFirst(new Blob(['previous page']));await pending
  resolveSecond(next.pages[1]);await switching
  assert.deepEqual(ui.revoked,[])
 }finally{ui.unmount()}
})

test('paper polling reloads only the requested draft and preserves the other paper receipt',async()=>{
 const first=draft(91,'2',71),second=draft(92,'1',81,{imports:[{revision:1,question_id:100}]})
 const initial=paper({active:true,drafts:[first,second]})
 initial.progress=progress(initial)
 const revisedFirst={...first,revision:2,data:{...first.data,content:'更新的题干'}}
 const discovered=draft(93,'3',81)
 const next={...initial,revision:2,drafts:[revisedFirst,second,discovered]}
 const calls=[]
 const ui=await mountOCR(async path=>{
  calls.push(path)
  if(path.endsWith('?view=progress'))return snapshot(next)
  if(path==='/ocr/drafts/91')return revisedFirst
  if(path==='/ocr/drafts/93')return discovered
  return service(path,initial)
 },settings)
 try{
  const picks=()=>ui.all(e=>e.type==='div'&&e.props.class==='question-picks')[0].children.filter(e=>e.type==='button').map(ui.text)
  assert.match(picks()[0],/第2题[\s\S]*待核对[\s\S]*文件1 · 第1页|第2题[\s\S]*文件1 · 第1页[\s\S]*待核对/)
  assert.match(picks()[1],/第1题[\s\S]*已入库[\s\S]*文件2 · 第1页|第1题[\s\S]*文件2 · 第1页[\s\S]*已入库/)
  assert.doesNotMatch(picks().join(' '),/\.pdf/)
  await click(ui,'第1题');await ui.flush()
  calls.length=0
  await poll(ui);await ui.flush()
  assert.deepEqual(calls,['/ocr/batches/1?view=progress'])
  assert.match(ui.text(ui.root),/本版本已入库/)
  assert.match(picks()[2],/第3题待核对/)
  calls.length=0
  await click(ui,'第2题');await ui.flush()
  assert.deepEqual(calls,['/ocr/drafts/91'])
  assert.match(picks()[1],/第1题已入库/)
  calls.length=0
  await click(ui,'第3题');await ui.flush()
  assert.deepEqual(calls,['/ocr/drafts/93'])
 }finally{ui.unmount()}
})

test('an explicitly extractable unnumbered page can start extraction without guessed question counts',async()=>{
 const batch=paper({files:[{file_id:7,name:'未编号题.png'}],pages:[page(71,7)],paper_groups:[]})
 batch.progress=progress(batch,{can_extract:true})
 const actions=[]
 const ui=await mountOCR(async(path,options)=>{
  if(options?.method==='POST'){actions.push(path);return batch}
  return service(path,batch)
 },settings)
 try{
  assert.equal(ui.button('提取已识别题目').props.disabled,false)
  assert.doesNotMatch(ui.text(ui.root),/可提取 1 题/)
  await click(ui,'提取已识别题目');await ui.flush()
  assert.deepEqual(actions,['/ocr/batches/1/extract'])
 }finally{ui.unmount()}
})

test('paper poll preserves an unsaved edit and its base revision, then clears protected content upon revocation',async()=>{
 const initial=paper({active:true})
 initial.progress=progress(initial)
 const next={...initial,revision:2,pages:[{...initial.pages[0],revision:2,text:'更新的服务器文字'},initial.pages[1]]}
 next.progress=progress(next)
 let revoked=false
 const calls=[]
 const ui=await mountOCR(async(path,options)=>{
  calls.push([path,options])
  if(path.endsWith('?view=progress')){
   if(revoked)throw Object.assign(new Error('权限已失效'),{status:403})
   return snapshot(next)
  }
  if(path==='/ocr/pages/71'&&options.method==='PATCH')throw Object.assign(new Error('页面已更新'),{status:409})
  return service(path,initial)
 },settings)
 try{
  await click(ui,'编辑识别文字');await ui.flush()
  const textarea=ui.all(e=>e.type==='textarea')[0]
  textarea.props['onUpdate:modelValue']('未保存的教师文字');textarea.props.onInput();await ui.flush()
  await poll(ui);await ui.flush()
  assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'未保存的教师文字')
  assert.equal(calls.some(([path])=>path==='/ocr/pages/71/detail'),false)
  await click(ui,'保存文本修正');await ui.flush()
  const [,patch]=calls.find(([path,options])=>path==='/ocr/pages/71'&&options?.method==='PATCH')
  assert.equal(JSON.parse(patch.body).revision,1)
  assert.equal(calls.some(([path])=>path==='/ocr/batches/1/extract'),false)
  revoked=true
  await poll(ui);await ui.flush()
  assert.match(ui.text(ui.root),/权限已失效/)
  assert.equal(ui.all(e=>e.type==='textarea').length,0)
  assert.doesNotMatch(ui.location.search,/batch=/)
 }finally{ui.unmount()}
})

test('an older paper poll cannot apply its result after navigating to another record',async()=>{
 const initial=paper({active:true})
 initial.progress=progress(initial)
 const other=paper({batch_id:2,name:'另一份试卷'})
 other.progress=progress(other)
 let resolve
 const request=new Promise(done=>{resolve=done})
 const ui=await mountOCR(async path=>{
  if(path.endsWith('?view=progress'))return request
  if(path==='/ocr/batches/2')return other
  return service(path,initial,[initial,other])
 },settings)
 try{
  const pending=poll(ui)
  await click(ui,'另一份试卷');await ui.flush()
  resolve(snapshot({...initial,revision:3,status:'failed'}))
  await pending;await ui.flush()
  const summary=ui.all(e=>e.props.class?.includes('ocr-batch-summary'))[0]
  assert.match(ui.text(summary),/另一份试卷/)
  assert.doesNotMatch(ui.text(summary),/处理失败|期末试卷/)
 }finally{ui.unmount()}
})

test('a batch 404 removes the revoked filename immediately and refreshes authorized history',async()=>{
 const initial=paper({active:true,name:'已撤销试卷.pdf'})
 initial.progress=progress(initial)
 const classPeer=paper({batch_id:2,name:'同班另一份试卷.pdf'})
 const available=paper({batch_id:3,class_id:2,name:'仍可查看的试卷.pdf'})
 let resolveHistory,revoked=false
 const authorizedHistory=new Promise(resolve=>{resolveHistory=resolve})
 const ui=await mountOCR(async path=>{
  if(path.endsWith('?view=progress')){
   revoked=true
   throw Object.assign(new Error('材料或任教班级不存在'),{status:404})
  }
  if(revoked&&path.startsWith('/ocr/batches?'))return authorizedHistory
  return service(path,initial,[initial,classPeer,available])
 },settings)
 try{
  await poll(ui);await ui.flush()
  assert.doesNotMatch(ui.location.search,/batch=/)
  assert.doesNotMatch(ui.text(ui.root),/已撤销试卷/)
  assert.ok(ui.button('仍可查看的试卷'))
  resolveHistory({items:[available],total:1});await ui.flush()
  assert.doesNotMatch(ui.text(ui.root),/同班另一份试卷/)
  assert.match(ui.text(ui.root),/共1批/)
 }finally{ui.unmount()}
})

test('a denied restore removes its saved undo label and leaves the other open batch intact',async()=>{
 const active=paper({name:'当前试卷.pdf'})
 const other=paper({batch_id:2,class_id:2,name:'已删除的试卷.pdf'})
 let deleted=false
 const ui=await mountOCR(async(path,options)=>{
  if(path==='/ocr/batches/2'&&options?.method==='DELETE'){deleted=true;return {batch_id:2,revision:2}}
  if(path==='/ocr/batches/2')return other
  if(path==='/ocr/batches/2/restore')throw Object.assign(new Error('材料或任教班级不存在'),{status:404})
  return service(path,active,deleted?[active]:[active,other])
 },settings)
 try{
  await ui.all(e=>e.type==='button'&&e.props['aria-label']==='删除已删除的试卷')[0].props.onClick()
  await click(ui,'确认删除批次');await ui.flush()
  assert.ok(ui.button('撤销删除'))
  await click(ui,'撤销删除');await ui.flush()
  assert.match(ui.location.search,/batch=1/)
  assert.ok(ui.button('当前试卷'))
  assert.doesNotMatch(ui.text(ui.root),/已删除的试卷/)
  assert.equal(ui.button('撤销删除'),undefined)
 }finally{ui.unmount()}
})
