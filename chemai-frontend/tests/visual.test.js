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
test('table review has one primary image and keeps text alternatives collapsed',async()=>{
 const ui=await mountVisual('OCRQuestionFields',{modelValue:{content:'表格题',question_type:'choice',options:['第一项','第二项','第三项','第四项'],answer:'A',analysis:'',knowledge_points:['化学式'],visual_content:{blocks:[{asset_id:a,slot:'content',kind:'table'}]}},api:async()=>null})
 try{
  const alternative=ui.all(n=>n.type==='details'&&ui.text(n).includes('图片看不清'))[0]
  assert.ok(alternative);assert.ok(!alternative.props.open)
  assert.equal(ui.all(n=>n.props.class==='reading-options').length,0)
 }finally{ui.unmount()}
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
