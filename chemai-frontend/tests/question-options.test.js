import test from 'node:test'
import assert from 'node:assert/strict'
import {mountVisual} from './visual-harness.js'
import {mountPractice} from './practice-harness.js'
const asset=letter=>letter.repeat(32)
const choiceRows=(ui,parent)=>ui.all(n=>n.props['data-option'],parent)
const content={blocks:[{asset_id:asset('a'),slot:'content',kind:'image'},
 {asset_id:asset('b'),slot:'B',kind:'image',caption:'B 的实验图'},
 {asset_id:asset('c'),slot:'B',kind:'image',caption:'B 的第二张图'},
 {asset_id:asset('d'),slot:'D',kind:'table',table:{rows:[['D 的独立数据'],['$H_2O$']]}}]}

test('each horizontally arranged choice keeps its own text, every image and table, with no stem evidence mixed in',async()=>{
 const calls=[],before=JSON.stringify(content)
 const ui=await mountVisual('QuestionOptions',{options:['纯文字 A','实验 B','纯文字 C','表格 D'],content,api:async path=>{calls.push(path);return new Blob(['image'])}},{realVisuals:true})
 try{
  const rows=choiceRows(ui)
  assert.deepEqual(rows.map(n=>n.props['data-option']),['A','B','C','D'])
  assert.equal(ui.all(n=>n.props.innerHTML==='实验 B',rows[1]).length,1)
  assert.equal(ui.all(n=>n.type==='img',rows[1]).length,2,'multiple images belonging to one option remain independent')
  assert.equal(ui.all(n=>n.type==='table',rows[3]).length,1)
  assert.equal(ui.all(n=>n.type==='td'&&n.props.innerHTML?.includes('katex'),rows[3]).length,1)
  assert.equal(ui.all(n=>n.type==='img',rows[0]).length,0)
  assert.equal(ui.all(n=>n.type==='table',rows[2]).length,0)
  assert.deepEqual(calls.sort(),['b','c','d'].map(x=>'/question-assets/'+asset(x)))
  assert.equal(ui.all(n=>n.type==='a'&&n.props.target==='_blank'&&n.props.href?.startsWith('blob:')).length,3)
  assert.equal(JSON.stringify(content),before)
 }finally{ui.unmount()}
})

test('object options retain their labels and image-only historical options are not dropped',async()=>{
 const calls=[]
 const ui=await mountVisual('QuestionOptions',{options:[{label:'B',text:'<script>bad()</script>'},{label:'A',text:'A项'}],content:{blocks:[{asset_id:asset('d'),slot:'D',kind:'image'}]},diagnosisRecordId:42,api:async path=>{calls.push(path);return new Blob(['image'])}},{realVisuals:true})
 try{
  assert.deepEqual(choiceRows(ui).map(n=>n.props['data-option']),['B','A','D'])
  assert.equal(ui.all(n=>n.props.innerHTML?.includes('&lt;script&gt;')).length,1)
  assert.equal(ui.all(n=>n.type==='img',choiceRows(ui)[2]).length,1)
  assert.equal(ui.all(n=>n.type==='input'||n.type==='select').length,0,'read-only choices have no answer state or interactive selection')
  assert.deepEqual(calls,['/question-assets/'+asset('d')+'?diagnosis_record_id=42'])
 }finally{ui.unmount()}
})

test('four table choices retain every independent cell and long text when the option row wraps',async()=>{
 const labels=['A','B','C','D'],longText='需要完整保留的实验条件。'.repeat(12)
 const ui=await mountVisual('QuestionOptions',{options:[longText,'乙方案','丙方案','丁方案'],content:{blocks:labels.map((label,index)=>({asset_id:asset('abcd'[index]),slot:label,kind:'table',table:{rows:[['方案'+label,'条件'],['数值'+index,'$H_2O$']]}}))},api:async()=>new Blob(['image'])},{realVisuals:true})
 try{
  const rows=choiceRows(ui)
  assert.equal(rows.length,4)
  for(const [index,row] of rows.entries()){
   assert.equal(ui.all(n=>n.type==='table',row).length,1)
   assert.equal(ui.all(n=>n.type==='td',row).length,4)
   assert.equal(ui.all(n=>n.props.innerHTML==='方案'+labels[index],row).length,1)
   assert.equal(ui.all(n=>n.type==='a'&&n.props.target==='_blank',row).length,1)
  }
  assert.equal(ui.all(n=>n.props.innerHTML===longText,rows[0]).length,1)
 }finally{ui.unmount()}
})

test('bank list and details put options beside their own evidence instead of collecting all pictures before the choices',async()=>{
 const question={question_id:9,content:'题库题干',question_type:'choice',difficulty:'medium',audit_status:'passed',knowledge_points:['实验'],answer:'B',analysis:'教师可见解析',options:['A项','B项','C项','D项'],visual_content:content}
 const ui=await mountVisual('BankManager',{api:async path=>path.startsWith('/question-assets/')?new Blob(['image']):path.startsWith('/workbench/questions')?{items:[question],total:1}:{items:[],total:0}},{realVisuals:true})
 try{
  assert.equal(choiceRows(ui).length,4)
  assert.equal(ui.all(n=>n.type==='img',choiceRows(ui)[1]).length,2)
  assert.equal(ui.all(n=>n.type==='table',choiceRows(ui)[3]).length,1)
  ui.button('查看详情').props.onClick();await ui.flush()
  const modal=ui.all(n=>n.props.role==='dialog')[0]
  assert.equal(choiceRows(ui,modal).length,4)
  assert.equal(ui.all(n=>n.type==='img',choiceRows(ui,modal)[1]).length,2)
  assert.equal(ui.all(n=>n.type==='table',choiceRows(ui,modal)[3]).length,1)
 }finally{ui.unmount()}
})

test('practice keeps the original radio controls and answer remains hidden before submission',async()=>{
 const options=['A','B','C','D'].map(label=>({label,text:label+'项'}))
 const ui=await mountPractice(async path=>{
  if(path==='/practice/contexts')return {teachers:[],students:[]}
  if(path.includes('/mastery'))return {knowledge_points:[]}
  if(path.endsWith('/7'))return {session_id:7,revision:1,state:'active',config:{knowledge_points:['实验']},target_count:1,jobs:[],items:[{item_id:1,position:1,question:{content:'选择题',question_type:'choice',options,answer:'不得提前显示的标准答案',visual_content:content},response:{answer:''},reason:{},state:'draft',submitted:false}]}
  return {items:[],total:0}
 })
 try{
  const radios=ui.all(n=>n.type==='input'&&n.props.type==='radio')
  assert.deepEqual(radios.map(n=>n.props.value),['A','B','C','D'])
  assert.ok(radios.every(n=>n.props.name==='practice-answer'))
  for(const [index,radio] of radios.entries()){
   const visuals=ui.all(n=>n.props['data-visual'],radio.parent)
   assert.equal(visuals.length,1)
   assert.equal(visuals[0].props.slot,options[index].label)
  }
  assert.doesNotMatch(ui.text(ui.root),/不得提前显示的标准答案|标准答案：/)
  radios[1].props['onUpdate:modelValue']('B');radios[1].props.onChange();await ui.flush()
  assert.equal(ui.button('提交本题').props.disabled,false)
 }finally{ui.unmount()}
})

test('OCR inferred knowledge points are editable with a concise automatic-completion label',async()=>{
 const ui=await mountVisual('OCRQuestionFields',{fieldOrigins:{knowledge_points:'inferred'},modelValue:{content:'题干',question_type:'choice',options:['A','B','C','D'],answer:'',analysis:'',knowledge_points:['自动知识点']},api:async()=>null})
 try{
  assert.ok(ui.all(n=>ui.text(n)==='自动补全').length)
  assert.ok(ui.all(n=>n.props.placeholder?.includes('化学式')).length)
  ui.state.fieldOrigins={knowledge_points:'extracted'};await ui.flush()
  assert.equal(ui.all(n=>ui.text(n)==='自动补全').length,0)
 }finally{ui.unmount()}
})
