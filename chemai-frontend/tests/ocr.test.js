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
test('dirty OCR corrections survive a refused navigation and stop polling on teardown',async()=>{
 const data=makeBatch();data.active=true
 const ui=await mountOCR(async p=>p==='/ocr/batches/1'?data:base(p),{search:'?batch=1'})
 try{const textarea=ui.all(e=>e.type==='textarea')[0];textarea.props['onUpdate:modelValue']('人工修正');textarea.props.onInput();await ui.flush();ui.win.confirm=()=>false;let prevented=false;ui.listeners['practice-navigation']({preventDefault(){prevented=true}});assert(prevented);assert.equal(textarea.props.value,'人工修正');assert([...ui.timers.values()].every(t=>t.ms===5000))}finally{ui.unmount();assert.equal(ui.timers.size,0)}
})
test('AI suggestion never enables formal publication until teacher confirms',async()=>{
 const calls=[];const ui=await mountOCR(async(p,o)=>{calls.push([p,o]);return base(p)},{search:'?batch=1&sheet=1'})
 try{ui.button('2 · 试卷').props.onClick();await ui.flush();assert.equal(ui.button('教师确认，录入').props.disabled,true);assert.match(ui.text(ui.root),/AI建议：3/);assert(!calls.some(([p])=>p.endsWith('/publish')))}finally{ui.unmount()}
})
test('authorization loss clears OCR source and editable student content',async()=>{
 let denied=false;const ui=await mountOCR(async p=>{if(denied&&p==='/ocr/batches/1')throw Object.assign(Error('无权访问'),{status:404});return base(p)},{search:'?batch=1'})
 try{denied=true;await ui.button('批次 #1').props.onClick();await ui.flush();assert.doesNotMatch(ui.text(ui.root),/原始识别/);assert.doesNotMatch(ui.location.search,/batch=1/)}finally{ui.unmount()}
})
test('OCR revision conflict compares server content before explicitly rebasing local text',async()=>{
 let conflict=false,body
 const server=makeBatch()
 const ui=await mountOCR(async(p,o)=>{if(o?.method==='PATCH'){body=JSON.parse(o.body);if(!conflict){conflict=true;server.pages[0].revision=2;server.pages[0].text='另一教师端的新修正';throw Object.assign(Error('版本已变化'),{status:409})}return server}return p==='/ocr/batches/1'?structuredClone(server):base(p)},{search:'?batch=1'})
 try{const textarea=ui.all(e=>e.type==='textarea')[0];textarea.props['onUpdate:modelValue']('保留的本地修正');textarea.props.onInput();await ui.button('保存文本修正').props.onClick();await ui.flush();assert.match(ui.text(ui.root),/本地输入已保留/);await ui.button('读取服务器当前版本').props.onClick();await ui.flush();assert.match(ui.text(ui.root),/下方为服务器当前内容/);ui.button('已核对服务器内容').props.onClick();await ui.flush();await ui.button('保存文本修正').props.onClick();assert.equal(body.revision,2);assert.equal(body.text,'保留的本地修正')}finally{ui.unmount()}
})
