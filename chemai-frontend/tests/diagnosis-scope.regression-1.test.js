import {questionOptionsComponent,questionVisualsStub} from './question-options-harness.js'
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'

async function mount(api,role='student'){
 const {descriptor}=parse(readFileSync(new URL('../src/DiagnosisWorkbench.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'diagnosis-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','const QuestionOptions=questionOptionsComponent(Vue,QuestionVisuals);return')
 const component=new Function('questionOptionsComponent','QuestionVisuals','Vue','render','vDialogFocus',code)(questionOptionsComponent,questionVisualsStub(Vue),{...Vue,vModelText:{beforeMount:(e,{value})=>e.props.value=value,beforeUpdate:(e,{value})=>e.props.value=value},vModelSelect:{}},s=>s,{})
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const root=node('root'),app=renderer.createApp(component,{api,user:{role,profile_id:1}})
 app.mount(root)
 const flush=async()=>{for(let i=0;i<50;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))]
 const text=e=>e.text+(e.props.innerHTML||'')+e.children.map(text).join('')
 const button=s=>all(e=>e.type==='button'&&text(e).includes(s))[0]
 return {root,all,text,button,flush,unmount:()=>app.unmount()}
}

// Regression: ISSUE-D002 — clearing teacher scope reloaded unfiltered records.
// Found by /qa on 2026-11-08
// Report: .gstack/qa-reports/qa-report-localhost-diagnosis-2026-11-08-r2.md
const reportData={record_id:1,student_id:1,display_name:'学生甲',attempt_number:1,completed_at:'2026-11-08',job:{job_id:1,state:'completed',total_count:1,processed_count:1},knowledge_points:[],profile:null,reason_counts:{concept:0,calculation:0,reading:0,forgetting:0},unknown_count:1,needs_review_count:0,overall_profile:null,profile_revision:0,suggestions:[],recommendations:[],answers:[],events:[]}
function apiFixture(report=async()=>reportData){
 const calls=[]
 const api=async p=>{
  calls.push(p)
  if(p.includes('/classes'))return {items:[{class_id:1,name:'有考试班级'},{class_id:2,name:'无考试班级'}],total:2}
  if(p.includes('/exams?'))return p.includes('class_id=2')?{items:[],total:0}:{items:[{paper_id:1,name:'周测'}],total:1}
  if(p.includes('/records?'))return {items:[{record_id:1,student_id:1,name:'周测',display_name:'学生甲',attempt_number:1,completed_at:'2026-11-08'}],total:1}
  if(p.includes('/barrier/'))return {students:[],total:0,class_total:1,unknown_or_mixed:1}
  return report()
 }
 return {api,calls}
}
for(const [label,index] of [['班级',0],['考试',1]]){
 test(`clearing ${label} removes the report and does not load all teacher records`,async()=>{
  const f=apiFixture(),ui=await mount(f.api,'teacher')
  try{
   assert.match(ui.text(ui.root),/第1次作答/)
   const before=f.calls.filter(p=>p.includes('/records?')).length
   ui.all(e=>e.type==='select')[index].props['onUpdate:modelValue']('');await ui.flush()
   assert.match(ui.text(ui.root),/请先选择班级和考试/)
   assert.doesNotMatch(ui.text(ui.root),/知识掌握热力图|正在读取报告/)
   assert.equal(ui.button('刷新报告').props.disabled,true)
   assert.equal(f.calls.filter(p=>p.includes('/records?')).length,before)
   ui.all(e=>e.type==='select')[index].props['onUpdate:modelValue'](1);await ui.flush()
   assert.match(ui.text(ui.root),/第1次作答/)
  }finally{ui.unmount()}
 })
}
test('a class with no exams cannot display the previous class report',async()=>{
 const f=apiFixture(),ui=await mount(f.api,'teacher')
 try{ui.all(e=>e.type==='select')[0].props['onUpdate:modelValue'](2);await ui.flush();assert.match(ui.text(ui.root),/请先选择班级和考试/);assert.doesNotMatch(ui.text(ui.root),/知识掌握热力图/);assert.equal(ui.button('刷新报告').props.disabled,true)}finally{ui.unmount()}
})
test('clearing scope stops loading and rejects a late report response',async()=>{
 let resolveOld;const f=apiFixture(()=>new Promise(r=>resolveOld=r)),ui=await mount(f.api,'teacher')
 try{assert.match(ui.text(ui.root),/正在读取报告/);ui.all(e=>e.type==='select')[0].props['onUpdate:modelValue']('');await ui.flush();assert.doesNotMatch(ui.text(ui.root),/正在读取报告/);resolveOld(reportData);await ui.flush();assert.match(ui.text(ui.root),/请先选择班级和考试/);assert.doesNotMatch(ui.text(ui.root),/知识掌握热力图/)}finally{ui.unmount()}
})
test('students continue to load their own records without teacher scope selectors',async()=>{
 const f=apiFixture(),ui=await mount(f.api,'student')
 try{assert.match(ui.text(ui.root),/第1次作答/);assert.equal(ui.all(e=>e.type==='select').length,1);assert.equal(f.calls.filter(p=>p.includes('/records?')).length,1);assert.ok(!f.calls.some(p=>p.includes('/classes')))}finally{ui.unmount()}
})
