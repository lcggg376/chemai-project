import test from 'node:test'
import assert from 'node:assert/strict'
import {mountVisual} from './visual-harness.js'
const a='a'.repeat(32),b='b'.repeat(32)

test('a formula field reads as chemistry and keeps a live preview while editing',async()=>{
 const ui=await mountVisual('FormulaField',{label:'正确答案',modelValue:'$\\mathrm{CO_3^{2-}+H_2O} \\rightleftharpoons \\mathrm{HCO_3^-+OH^-}$'})
 try{
  assert.equal(ui.all(n=>n.type==='textarea').length,0)
  assert.ok(ui.all(n=>n.props.innerHTML?.includes('katex')).length)
  ui.button('编辑文字').props.onClick();await ui.flush()
  ui.all(n=>n.type==='textarea')[0].props.onInput({target:{value:'水是$H_2O$'}});await ui.flush()
  assert.equal(ui.state.modelValue,'水是$H_2O$')
  assert.ok(ui.all(n=>n.props.innerHTML?.includes('<msub>')).length)
  ui.button('完成编辑').props.onClick();await ui.flush()
  assert.equal(ui.all(n=>n.type==='textarea').length,0)
 }finally{ui.unmount()}
})

test('selection is visible during reverse drag, reports dimensions, and cancels without saving',async()=>{
 const ui=await mountVisual('OCRRegionEditor',{page:{page_id:1,revision:1,content_document:{size:[1000,2000],regions:[],layouts:[]}},preview:'blob:source',api:async()=>{throw Error('must not save while dragging')}})
 try{
  ui.button('添加图片').props.onClick();await ui.flush()
  const img=ui.all(n=>n.type==='img')[0],target={getBoundingClientRect:()=>({left:0,top:0,width:200,height:400}),setPointerCapture(){}}
  img.props.onPointerdown({currentTarget:target,clientX:100,clientY:200,preventDefault(){}})
  img.props.onPointermove({currentTarget:target,clientX:20,clientY:80});await ui.flush()
  const rect=ui.all(n=>n.props.class==='selection-live')[0]
  assert.equal(rect.props.x,100);assert.equal(rect.props.y,400)
  assert.equal(rect.props.width,400);assert.equal(rect.props.height,600)
  assert.match(ui.all(n=>n.props.role==='status').map(ui.text).join(''),/400 × 600/)
  assert.ok(!ui.events.length)
  img.props.onPointercancel();await ui.flush()
  assert.equal(ui.all(n=>n.props.class==='selection-live').length,0)
  assert.equal(ui.button('保存图片关联'),undefined)
 }finally{ui.unmount()}
})
test('question review starts as readable content and opens source fields only on edit',async()=>{
 const ui=await mountVisual('OCRQuestionFields',{imageEditable:true,modelValue:{content:'题干$H_{2}O$',question_type:'choice',options:['第一项','第二项','第三项','第四项'],answer:'',analysis:'',knowledge_points:[],difficulty:'medium'},api:async()=>null})
 try{
  assert.equal(ui.all(n=>n.type==='textarea'&&Number(n.props.rows)===4).length,0)
  assert.ok(ui.all(n=>n.props.innerHTML?.includes('katex')).length)
  ui.button('图片不对或缺图').props.onClick();assert.ok(ui.events.some(e=>e[0]==='edit-images'))
  ui.button('修改题干').props.onClick();await ui.flush()
  const stem=ui.all(n=>n.type==='textarea'&&Number(n.props.rows)===4)[0]
  stem.props.onInput({target:{value:'已修正$SO_{4}^{2-}$'}})
  ui.button('返回题目效果').props.onClick();await ui.flush()
  assert.ok(ui.all(n=>n.props.innerHTML?.includes('SO')).length)
  assert.equal(ui.all(n=>n.type==='textarea'&&Number(n.props.rows)===4).length,0)
 }finally{ui.unmount()}
})
test('a stem table never hides unrelated ordinary choices',async()=>{
 const ui=await mountVisual('OCRQuestionFields',{modelValue:{content:'表格题',question_type:'choice',options:['第一项','第二项','第三项','第四项'],answer:'A',analysis:'',knowledge_points:['化学式'],visual_content:{blocks:[{asset_id:a,slot:'content',kind:'table'}]}},api:async()=>null})
 try{
  const options=ui.all(n=>String(n.props.class).split(' ').includes('reading-options'))[0]
  assert.ok(options)
  assert.equal(ui.all(n=>n.props.innerHTML==='第一项').length,1)
  assert.equal(ui.all(n=>n.type==='details'&&ui.text(n).includes('文字选项')).length,0)
 }finally{ui.unmount()}
})

test('saved table cells are visible with formulas while the original table image stays available',async()=>{
 const rows=[['溶液','浓度'],['$H_{2}O$','<script>bad()</script>']]
 const content={blocks:[{asset_id:a,slot:'content',kind:'table',table:{rows},caption:'原表待核对'}]}
 const before=JSON.stringify(content)
 const ui=await mountVisual('QuestionVisuals',{content,api:async()=>new Blob(['image'])})
 try{
  const table=ui.all(n=>n.type==='table')[0]
  assert.ok(table)
  let parent=table.parent
  while(parent){assert.notEqual(parent.type,'details');parent=parent.parent}
  assert.equal(ui.all(n=>n.type==='td').length,4)
  assert.ok(ui.all(n=>n.type==='td'&&n.props.innerHTML?.includes('katex')).length)
  assert.ok(ui.all(n=>n.type==='td'&&n.props.innerHTML?.includes('&lt;script&gt;')).length)
  const original=ui.all(n=>n.type==='details')[0]
  assert.match(ui.text(original),/原表图片/)
  assert.equal(ui.all(n=>n.type==='img').length,1)
  assert.equal(JSON.stringify(content),before)
 }finally{ui.unmount()}
})

test('stem and option visual blocks render in their own positions without hiding ordinary choice text',async()=>{
 const content={blocks:[{asset_id:a,slot:'content',kind:'table',table:{rows:[['实验','结果'],['甲','无变化']]}},
  {asset_id:b,slot:'B',kind:'image'},{asset_id:'c'.repeat(32),slot:'D',kind:'table',table:{rows:[['D项测量'],['12mL']]}}]}
 const calls=[]
 const ui=await mountVisual('OCRQuestionFields',{modelValue:{content:'观察实验',question_type:'choice',options:['普通选项A','图示B','普通选项C','表格D'],answer:'',knowledge_points:[],visual_content:content},api:async path=>{calls.push(path);return new Blob(['image'])}},{realVisuals:true})
 try{
  assert.deepEqual(calls.sort(),[a,b,'c'.repeat(32)].map(id=>'/question-assets/'+id).sort())
  const choiceRows=ui.all(n=>String(n.props.class).split(' ').includes('reading-options'))[0].children.filter(n=>n.type==='div')
  assert.equal(choiceRows.length,4)
  assert.equal(ui.all(n=>n.type==='img',choiceRows[0]).length,0)
  assert.equal(ui.all(n=>n.type==='img',choiceRows[1]).length,1)
  assert.equal(ui.all(n=>n.type==='table',choiceRows[2]).length,0)
  assert.equal(ui.all(n=>n.type==='table',choiceRows[3]).length,1)
  assert.equal(ui.all(n=>n.props.innerHTML==='普通选项A').length,1)
  assert.equal(ui.all(n=>n.props.innerHTML==='普通选项C').length,1)
 }finally{ui.unmount()}
})

test('non-choice review keeps source figures and tables between their original lines',async()=>{
 const stem='(1) 观察颜色______。\n(2) 根据图表完成计算。\n① $c_{0}$=______ $mol/L$。'
 const visual_content={blocks:[
  {asset_id:a,slot:'content',kind:'table',caption:'数据表',after_line:1,table:{rows:[['酸度']]}},
  {asset_id:b,slot:'content',kind:'image',caption:'实验图',after_line:0},
  {asset_id:'c'.repeat(32),slot:'content',kind:'image',caption:'旧插图',after_line:90},
 ]}
 const ui=await mountVisual('OCRQuestionFields',{savedStem:stem,modelValue:{content:stem,question_type:'experiment',answer:'',visual_content},
  api:async()=>new Blob(['image'])},{realVisuals:true})
 try{
  const parts=()=>ui.all(n=>n.type==='figure'||n.props.class==='formula-text')
  const types=()=>parts().map(n=>n.type==='figure'?ui.text(ui.all(child=>child.type==='figcaption',n).at(-1)):n.props.innerHTML)
  const original=types()
  assert.equal(original[0],'(1) 观察颜色______。')
  assert.equal(original[1],'实验图')
  assert.equal(original[2],'(2) 根据图表完成计算。')
  assert.ok(ui.all(n=>n.type==='table',parts()[3]).length)
  assert.match(original[4],/katex.*______/s)
  assert.equal(original[5],'旧插图')
  ui.state.modelValue.content='教师新写了一行。\n'+stem
  await ui.flush()
  const edited=types()
  assert.equal(edited.length,4)
  assert.match(edited[0],/^教师新写了一行。\n/)
  assert.ok(parts().slice(1).every(n=>n.type==='figure'))
 }finally{ui.unmount()}
})

test('transient image errors leave table evidence readable and retry recovers the source image',async()=>{
 let failure=true
 const ui=await mountVisual('QuestionVisuals',{content:{blocks:[{asset_id:a,slot:'content',kind:'table',table:{rows:[['真实单元格']]}}]},api:async()=>{if(failure)throw Error('网络失败');return new Blob(['image'])}})
 try{
  assert.equal(ui.all(n=>n.type==='table').length,1)
  assert.equal(ui.all(n=>n.type==='img').length,0)
  assert.ok(ui.button('重试图片'))
  failure=false;await ui.button('重试图片').props.onClick();await ui.flush()
  assert.equal(ui.all(n=>n.type==='table').length,1)
  assert.equal(ui.all(n=>n.type==='img').length,1)
 }finally{ui.unmount()}
})

test('denied image access clears the related table evidence too',async()=>{
 const ui=await mountVisual('QuestionVisuals',{content:{blocks:[{asset_id:a,slot:'A',kind:'table',table:{rows:[['需授权表格']]}}]},api:async()=>{throw Object.assign(Error('无权读取'),{status:403})}})
 try{assert.equal(ui.all(n=>n.type==='table').length,0);assert.equal(ui.all(n=>n.type==='img').length,0);assert.ok(ui.button('重试图片'))}finally{ui.unmount()}
})
test('image tools edit a single selected region instead of expanding every coordinate form',async()=>{
 const region=(id,label,width)=>({id,question_label:label,slot:'content',kind:'image',confirmed:true,rect:{left:0,top:0,width,height:100}})
 const ui=await mountVisual('OCRRegionEditor',{page:{page_id:1,revision:1,content_document:{size:[1000,1000],regions:[region('one','1',100),region('two','2',200)],layouts:[]}},preview:'blob:source',questionLabel:'2',api:async()=>null})
 try{
  assert.equal(ui.all(n=>n.type==='input'&&n.props.type==='number').length,4)
  assert.ok(ui.all(n=>n.type==='input'&&n.props.value===200).length)
  const precision=ui.all(n=>n.type==='details'&&ui.text(n).includes('精确调整与更多操作'))[0]
  assert.ok(!precision.props.open)
  const crop=ui.all(n=>n.props.class==='region-crop')[0]
  assert.equal(crop.props.style.aspectRatio,'200/100')
  assert.match(crop.props.style.backgroundSize,/%/)
  ui.button('第1题').props.onClick();await ui.flush()
  assert.equal(ui.all(n=>n.type==='input'&&n.props.type==='number').length,4)
  assert.ok(ui.all(n=>n.type==='input'&&n.props.value===100).length)
 }finally{ui.unmount()}
})
test('draft formula preview follows editing and escapes HTML',async()=>{
 const ui=await mountVisual('OCRQuestionFields',{modelValue:{content:'题干',question_type:'choice',options:['$H_{2}O$','B','C','D'],answer:'',analysis:'',knowledge_points:[],difficulty:'medium'},api:async()=>null})
 assert.ok(ui.all(n=>n.props.innerHTML?.includes('katex')).length)
 ui.state.modelValue.options[0]='<img src=x onerror=alert(1)>'
 await ui.flush()
 assert.ok(ui.all(n=>n.props.innerHTML?.includes('&lt;img')).length)
 assert.equal(ui.all(n=>n.type==='img').length,0);ui.unmount()
})
test('private images release URLs on changes and unmount, failed read can recover',async()=>{
 let reject=false
 const ui=await mountVisual('QuestionVisuals',{content:{blocks:[{asset_id:a,slot:'content'}]},api:async()=>{if(reject)throw Object.assign(new Error('读取失败'),{status:404});return new Blob(['image'])}})
 assert.equal(ui.all(n=>n.type==='img').length,1)
 reject=true;ui.state.content={blocks:[{asset_id:b,slot:'B'}]};await ui.flush()
 assert.equal(ui.revoked.length,1);assert.equal(ui.all(n=>n.type==='img').length,0)
 assert.equal(ui.all(n=>n.props.role==='alert').length,1)
 reject=false;ui.state.content={blocks:[{asset_id:a,slot:'content'}]};await ui.flush()
 assert.equal(ui.all(n=>n.type==='img').length,1)
 ui.unmount();assert.equal(ui.revoked.length,2)
})
test('late image response cannot display previous question',async()=>{
 let resolve
 const ui=await mountVisual('QuestionVisuals',{content:{blocks:[{asset_id:a,slot:'content'}]},api:()=>new Promise(r=>resolve=r)})
 ui.state.content={blocks:[]};await ui.flush();resolve(new Blob(['old']));await ui.flush()
 assert.equal(ui.all(n=>n.type==='img').length,0);ui.unmount()
})
test('region editor maps scaled pointer coordinates, preserves conflict and explicitly rebases',async()=>{
 let calls=[],conflict=true
 const page={page_id:7,revision:2,content_document:{size:[1000,2000],regions:[],layouts:[]}}
 const ui=await mountVisual('OCRRegionEditor',{page,preview:'blob:source',api:async(path,init)=>{
  calls.push([path,init]);if(path.endsWith('/document'))return {...page,revision:3,text:'服务器文本'}
  if(conflict)throw Object.assign(new Error('内容已变化'),{status:409});return {pages:[]}
 }})
 ui.button('添加图片').props.onClick();await ui.flush()
 const img=ui.all(n=>n.type==='img')[0],target={getBoundingClientRect:()=>({left:0,top:0,width:200,height:400}),setPointerCapture:()=>{}}
 img.props.onPointerdown({currentTarget:target,clientX:10,clientY:20,preventDefault(){}})
 img.props.onPointerup({currentTarget:target,clientX:50,clientY:80})
 await ui.flush();await ui.button('保存图片关联').props.onClick();await ui.flush()
 const sent=JSON.parse(calls[0][1].body)
 assert.deepEqual(sent.regions[0].rect,{left:50,top:100,width:200,height:300})
 assert.equal(sent.revision,2)
 assert.ok(ui.button('读取服务器版本'))
 await ui.button('读取服务器版本').props.onClick();await ui.flush();conflict=false
 ui.button('已核对，保留本地选区').props.onClick();await ui.flush()
 assert.equal(JSON.parse(calls.at(-1)[1].body).revision,3)
 assert.ok(ui.events.some(e=>e[0]==='saved'))
 ui.button('添加图片').props.onClick();await ui.flush();ui.button('添加区域').props.onClick();await ui.flush()
 ui.button('取消区域修改').props.onClick();await ui.flush()
 assert.ok(ui.events.some(e=>e[0]==='cancelled'));ui.unmount()
})
