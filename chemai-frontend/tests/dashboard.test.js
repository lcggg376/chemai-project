import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountDashboard} from './dashboard-harness.js'
import {startWarningBadge} from '../src/warningBadge.js'
import {chartConfig} from '../src/dashboardCharts.js'
import {mountWorkbench} from './workbench-harness.js'
const metric={sample_count:1,score_rate:.5,accuracy:0,error_rate:1,error_count:1}
const panel=id=>({class_id:id,class_name:'班'+id,overview:{total_students:1,exam_count:2,attention_count:1,recent_exam_avg:50,source_mastery:metric},
 knowledge_points:[{knowledge_point:'知识点'+id,...metric}],barriers:{coverage:0,legacy_coverage:0,no_data:1,values:{}},
 focus_students:[],low_score_students:[{student_id:id,name:'学生'+id,low_score_exams:[]}],meta:{as_of:'2026-11-08T00:00:00Z',quality:{},trend_note:'未校准'}})

test('student dashboard deep link redirects to the student diagnosis route',async()=>{
 const ui=await mountWorkbench(async()=>({items:[],total:0}),'/dashboard','student')
 try{assert.equal(ui.location.pathname,'/diagnosis');assert.equal(ui.button('班级学情'),undefined);assert.equal(ui.button('学情预警'),undefined)}finally{ui.unmount()}
})
function apiBase(path){if(path==='/dashboard/classes')return {items:[{class_id:1,name:'班一'},{class_id:2,name:'班二'}]};if(path.includes('/heatmap'))return {items:[],knowledge_points:[],total:0};if(path.includes('/trend'))return {items:[]};return panel(path.includes('/2')?2:1)}

test('empty analytics groups unavailable analyses into compact rows and keeps trend refresh',async()=>{
 const empty={...panel(1),overview:{total_students:0,exam_count:0,attention_count:0,recent_exam_avg:null,source_mastery:{sample_count:0,score_rate:null,accuracy:null}},knowledge_points:[],low_score_students:[]}
 let trendReads=0
 const ui=await mountDashboard('AnalyticsWorkbench',{api:async path=>{
  if(path.endsWith('/trend')){trendReads++;return {items:[]}}
  return path.includes('/class/1?')?empty:apiBase(path)
 }})
 try{
  const summary=ui.all(e=>e.props.class==='analysis-status-summary')
  assert.equal(summary.length,1)
  assert.equal(ui.all(e=>e.type==='dt').length,4)
  assert.equal(ui.all(e=>String(e.props.class).includes('dashboard-analysis-grid')).length,0)
  assert.equal(ui.all(e=>String(e.props.class).includes('dashboard-attention')).length,0)
  assert.match(ui.text(summary[0]),/配置班级名单/)
  assert.match(ui.text(ui.root),/得分率 未覆盖/)
  assert.match(ui.text(ui.root),/学生 × 知识点得分率热力图/)
  await ui.button('刷新趋势').props.onClick();await ui.flush()
  assert.equal(trendReads,2)
  assert.equal(ui.all(e=>e.type==='dt').length,4)
 }finally{ui.unmount()}
})

test('available analyses keep charts and student actions while missing analyses stay compact',async()=>{
 const ui=await mountDashboard('AnalyticsWorkbench',{api:async path=>apiBase(path)})
 try{
  assert.equal(ui.all(e=>String(e.props.class).includes('dashboard-knowledge')).length,1)
  assert.equal(ui.all(e=>String(e.props.class).includes('dashboard-attention')).length,1)
  assert.deepEqual(ui.all(e=>e.type==='dt').map(ui.text),['考试趋势','四类障碍'])
  ui.button('学生1 · 需关注').props.onClick();await ui.flush()
  assert.match(ui.location.search,/student_id=1/)
 }finally{ui.unmount()}
})

test('dashboard shows real score rates and excludes a late previous class response',async()=>{
 let release
 const ui=await mountDashboard('AnalyticsWorkbench',{api:async path=>path.includes('/class/2?')?new Promise(r=>release=r):apiBase(path)})
 try{
  assert.match(ui.text(ui.root),/班级人数/);assert.match(ui.text(ui.root),/知识点1/);assert.match(ui.text(ui.root),/50.0%/)
  const select=ui.all(e=>e.type==='select')[0]
  select.props['onUpdate:modelValue'](2);await ui.flush()
  select.props['onUpdate:modelValue'](1);await ui.flush()
  release(panel(2));await ui.flush()
  assert.match(ui.text(ui.root),/知识点1/);assert.doesNotMatch(ui.text(ui.root),/知识点2/)
 }finally{ui.unmount()}
})

test('trend failure is an explicit retry, while heatmap and overview remain',async()=>{
 const ui=await mountDashboard('AnalyticsWorkbench',{api:async path=>{if(path.endsWith('/trend'))throw Error('趋势网络失败');return apiBase(path)}})
 try{assert.match(ui.text(ui.root),/趋势网络失败/);assert(ui.button('重试趋势'));assert.match(ui.text(ui.root),/热力图/)}finally{ui.unmount()}
})

test('a class can change while the initial trend is still pending',async()=>{
 let release
 const ui=await mountDashboard('AnalyticsWorkbench',{api:async path=>path==='/dashboard/class/1/trend'?new Promise(r=>release=r):apiBase(path)})
 try{
  ui.all(e=>e.type==='select')[0].props['onUpdate:modelValue'](2);await ui.flush()
  assert.match(ui.text(ui.root),/知识点2/)
  release({items:[]});await ui.flush()
  assert.match(ui.text(ui.root),/知识点2/);assert.doesNotMatch(ui.text(ui.root),/知识点1/)
 }finally{ui.unmount()}
})

test('direct student and source selection are retained in the dashboard URL',async()=>{
 const ui=await mountDashboard('AnalyticsWorkbench',{api:async p=>apiBase(p)},{search:'?class_id=1&student_id=1&source=review'})
 try{assert.match(ui.location.search,/student_id=1/);assert.match(ui.location.search,/source=review/)}finally{ui.unmount()}
})

test('chart disposal ignores delayed construction after a newer render or unmount',async()=>{
 const pending=[],constructed=[],destroyed=[]
 const ui=await mountDashboard('DashboardChart',{labels:['旧'],values:[10],title:'趋势'},
 {factory:(canvas,config,current)=>new Promise(resolve=>pending.push(()=>{if(!current()){resolve(null);return}constructed.push(config.data.labels[0]);resolve({destroy(){destroyed.push(config.data.labels[0])}})}))})
 ui.state.labels=['新'];ui.state.values=[20];await ui.flush()
 pending[0]();pending[1]();await ui.flush()
 assert.deepEqual(constructed,['新'])
 ui.unmount();assert.deepEqual(destroyed,['新'])
 assert.equal(chartConfig('line',['A'],[50],'均分').options.scales.y.max,100)
})

test('badge uses 60-second reads, hides when not visible and ignores post-stop response',async()=>{
 const listeners={},doc={visibilityState:'visible',addEventListener:(n,f)=>listeners[n]=f,removeEventListener:n=>delete listeners[n]},win={addEventListener:(n,f)=>listeners[n]=f,removeEventListener:n=>delete listeners[n]}
 let tick,interval,resolve,count=0,last
 const badge=startWarningBadge({api:async p=>{assert.equal(p,'/warning/summary');count++;if(count===3)return new Promise(r=>resolve=r);if(count===2)throw Error('断网');return {total:2}},update:v=>last=v,isTeacher:()=>true,window:win,document:doc,setInterval:(f,n)=>{tick=f;interval=n;return 1},clearInterval:()=>{}})
 await Promise.resolve();assert.equal(last.count,2);assert.equal(interval,60000)
 await tick();assert.equal(last.count,null);assert(last.error)
 doc.visibilityState='hidden';await tick();assert.equal(count,2)
 doc.visibilityState='visible';const request=tick();badge.stop();resolve({total:99});await request
 assert.equal(last.count,null);assert.deepEqual(listeners,{})
})

test('failed warning processing keeps the note, refresh is explicit, and closing protects it',async()=>{
 const warning={warning_id:1,name:'学生',class_id:1,student_id:1,type:'high_error_rate',level:'warning',status:'pending',revision:0,condition_active:true,current_evidence:{error_count:1,sample_count:1,error_rate:1},original_evidence:{},events:[]}
 const ui=await mountDashboard('WarningCenter',{api:async(path,options)=>{if(path==='/dashboard/classes')return {items:[{class_id:1,name:'班级'}]};if(path==='/warning/summary')return {total:1,critical_count:0,archived_count:0,checks:[]};if(path==='/warning/1/process')throw Object.assign(Error('版本冲突'),{status:409});if(path==='/warning/1')return warning;return {items:[warning],total:1}}})
 try{
  ui.button('查看与处理').props.onClick();await ui.flush()
  ui.all(e=>e.type==='textarea')[0].props['onUpdate:modelValue']('保留沟通备注')
  await ui.button('标记已处理').props.onClick();await ui.flush()
  assert.match(ui.text(ui.root),/版本冲突/)
  assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'保留沟通备注')
  ui.win.confirm=()=>false;ui.button('关闭').props.onClick();await ui.flush()
  assert(ui.all(e=>e.type==='textarea').length)
  await ui.button('读取最新预警版本').props.onClick();await ui.flush()
  assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'保留沟通备注')
 }finally{ui.unmount()}
})
