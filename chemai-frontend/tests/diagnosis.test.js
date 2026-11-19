import {questionOptionsComponent} from './question-options-harness.js'
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'

async function mount(api,role='student'){
 const {descriptor}=parse(readFileSync(new URL('../src/DiagnosisWorkbench.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'diagnosis-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','const QuestionVisuals={props:["content"],setup:p=>()=>p.content?Vue.h("span",{"data-visual":JSON.stringify(p.content)}):null};const QuestionOptions=questionOptionsComponent(Vue,QuestionVisuals);return')
 const component=new Function('questionOptionsComponent','Vue','render','vDialogFocus',code)(questionOptionsComponent,{...Vue,vModelText:{beforeMount:(e,{value})=>e.props.value=value,beforeUpdate:(e,{value})=>e.props.value=value},vModelSelect:{}},s=>s,{})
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
const fixture=(id=1,state='completed')=>({record_id:id,student_id:1,display_name:'学生'+id,attempt_number:id,completed_at:'2026-11-07',job:{job_id:id,state,total_count:1,processed_count:1},knowledge_points:[{name:'化学平衡',mastery:0,total:1,correct:0,sample_small:true,level:'weak',trend:-1,previous_mastery:1}],profile:{concept:1},reason_counts:{concept:1,calculation:0,reading:0,forgetting:0},unknown_count:0,needs_review_count:1,overall_profile:null,profile_revision:0,suggestions:[{knowledge_point:'化学平衡',text:'比较催化剂作用前后'}],recommendations:[{question_id:9,content:'合法练习题干',why:'巩固薄弱知识点：化学平衡'}],answers:[],events:[]})
const record=id=>({record_id:id,student_id:1,name:'化学考试',display_name:'学生'+id,attempt_number:id,completed_at:'2026-11-07'})

test('student heatmap and recommendations have text equivalents and no teacher mutations',async()=>{
 const visual={blocks:[{asset_id:'f'.repeat(32),slot:'content'}]}
 const calls=[];const ui=await mount(async path=>{calls.push(path);if(path.includes('/records?'))return {items:[record(1)],total:1};const result=fixture();result.recommendations[0].visual_content=visual;return result})
 assert.ok(ui.all(e=>e.props['data-visual']===JSON.stringify(visual)).length)
 try{const t=ui.text(ui.root);assert.match(t,/知识掌握热力图/);assert.match(t,/样本少/);assert.match(t,/合法练习题干/);assert.equal(ui.button('教师复核'),undefined);assert.equal(ui.button('诊断设置'),undefined);assert.ok(calls.every(p=>!p.includes('/classes')&&!p.includes('/barrier')))}finally{ui.unmount()}
})

test('teacher catalog loads every cohort page and keeps class statistics after report loads',async()=>{
 const calls=[];const ui=await mount(async p=>{calls.push(p);if(p.includes('/classes'))return {items:[{class_id:1,name:'班级'}],total:1};if(p.includes('/exams?'))return {items:[{paper_id:1,name:'考试'}],total:1};if(p.includes('/records?'))return {items:[record(1)],total:1};if(p.includes('/barrier'))return {students:p.includes('offset=100')?[{student_id:101,display_name:'末页学生'}]:Array.from({length:100},(_,i)=>({student_id:i+1,display_name:'学生'+i})),total:101,class_total:101,unknown_or_mixed:101};return fixture()},'teacher')
 try{assert.match(ui.text(ui.root),/全班101人/);assert.ok(calls.some(p=>p.includes('offset=100')));assert.ok(ui.button('诊断设置'));assert.ok(ui.button('教师复核'))}finally{ui.unmount()}
})

test('late old report response cannot replace a newer selection',async()=>{
 let resolveOld;const ui=await mount(async p=>{if(p.includes('/records?'))return {items:[record(1),record(2)],total:2};if(p.includes('/records/1/'))return new Promise(r=>resolveOld=r);return fixture(2)})
 try{const select=ui.all(e=>e.type==='select')[0];select.props['onUpdate:modelValue'](2);await ui.flush();assert.match(ui.text(ui.root),/第2次作答/);resolveOld(fixture(1));await ui.flush();assert.match(ui.text(ui.root),/第2次作答/);assert.doesNotMatch(ui.text(ui.root),/第1次作答/)}finally{ui.unmount()}
})

test('polling stops after unmount and failed report stays an error',async()=>{
 const realSet=globalThis.setTimeout,realClear=globalThis.clearTimeout;let scheduled,cleared
 globalThis.setTimeout=(fn,ms)=>{scheduled={fn,ms};return 17};globalThis.clearTimeout=id=>{cleared=id}
 try{const ui=await mount(async p=>p.includes('/records?')?{items:[record(1)],total:1}:fixture(1,'running'));assert.equal(scheduled.ms,1500);ui.unmount();assert.equal(cleared,17)}finally{globalThis.setTimeout=realSet;globalThis.clearTimeout=realClear}
 const ui=await mount(async p=>{if(p.includes('/records?'))return {items:[record(1)],total:1};throw Error('网络暂不可用')})
 try{assert.match(ui.text(ui.root),/网络暂不可用/);assert.doesNotMatch(ui.text(ui.root),/本次没有低于60%/)}finally{ui.unmount()}
})

test('revision conflict retains teacher reason for explicit refresh and resubmit',async()=>{
 const ui=await mount(async p=>{if(p.includes('/classes'))return {items:[{class_id:1,name:'班级'}],total:1};if(p.includes('/exams?'))return {items:[{paper_id:1,name:'考试'}],total:1};if(p.includes('/records?'))return {items:[record(1)],total:1};if(p.includes('/barrier'))return {students:[],total:0};if(p.includes('/override'))throw Error('画像已更新');return fixture()},'teacher')
 try{ui.button('教师复核').props.onClick();await ui.flush();ui.all(e=>e.type==='textarea')[0].props['onUpdate:modelValue']('待保留的复核原因');await ui.all(e=>e.type==='form')[0].props.onSubmit({preventDefault(){}});await ui.flush();assert.match(ui.text(ui.root),/画像已更新/);ui.button('读取最新版本').props.onClick();await ui.flush();assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'待保留的复核原因')}
 finally{ui.unmount()}
})
