<script setup>
import {render} from './formula.js'
import {ref,watch,onMounted,onBeforeUnmount} from 'vue'
import {dialogFocus as vDialogFocus} from './dialogFocus.js'
import StudentInsightsDrawer from './StudentInsightsDrawer.vue'
import WarningEvidence from './WarningEvidence.vue'
const props=defineProps({api:Function})
const classes=ref([]),classId=ref(''),type=ref(''),level=ref(''),status=ref('pending'),page=ref(0)
const items=ref([]),total=ref(0),busy=ref(false),error=ref(''),summary=ref(null),summaryError=ref('')
const selected=ref(null),note=ref(''),saving=ref(false),processError=ref(''),notice=ref(''),detailBusy=ref(false)
const runs=ref([]),checking=ref(false),checkError=ref(''),student=ref(null)
const types={no_login:'连续未作答',score_drop:'考试成绩下滑',high_error_rate:'高错题率',consecutive_low_score:'连续两场低于60%'}
const levels={critical:'紧急',warning:'警告',info:'提示'},statuses={pending:'待处理',processed:'已处理',ignored:'已忽略'}
const runStates={queued:'排队中',running:'检查中',completed:'已完成',failed:'检查失败',cancelled:'已取消'}
const percent=v=>v==null?'不适用':(v*100).toFixed(1)+'%'
const time=v=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'尚未成功检查'
const key=()=>crypto.randomUUID().replaceAll('-','')
let version=0,detailVersion=0,checkVersion=0,alive=true,timer,requestKey=key(),processKey=key()
function canLeave(){return !note.value||window.confirm('处理备注尚未提交，确认放弃并离开？')}
function navigation(event){if(saving.value||!canLeave())event.preventDefault();else note.value=''}
function beforeUnload(event){if(note.value||saving.value){event.preventDefault();event.returnValue=''}}
function close(){if(saving.value||!canLeave())return;selected.value=null;note.value='';processError.value='';++detailVersion}
function studentDetail(obj){if(selected.value&&!canLeave())return;selected.value=null;note.value='';student.value={classId:obj.class_id,studentId:obj.student_id}}
function saveStudentLocation(){
  if(!alive)return
  const params=new URLSearchParams(location.search)
  if(student.value){params.set('student_class_id',student.value.classId);params.set('student_id',student.value.studentId)}
  else{params.delete('student_class_id');params.delete('student_id')}
  history.replaceState(history.state,'','/warnings'+(params.size?'?'+params:''))
}
watch(student,saveStudentLocation)
async function loadSummary(current=version){
  summaryError.value=''
  try{const result=await props.api(classId.value?`/warning/class/${classId.value}/summary`:'/warning/summary');if(alive&&current===version)summary.value=result}
  catch(e){if(alive&&current===version){summary.value=null;summaryError.value=e.message;if([403,404].includes(e.status)){items.value=[];selected.value=null;student.value=null}}}
}
async function load(){
  const current=++version;busy.value=true;error.value='';items.value=[];total.value=0
  const params=new URLSearchParams({status:status.value,offset:page.value*20,limit:20});if(classId.value)params.set('class_id',classId.value);if(type.value)params.set('type',type.value);if(level.value)params.set('level',level.value)
  try{const result=await props.api('/warning?'+params);if(!alive||current!==version)return;items.value=result.items;total.value=result.total}
  catch(e){if(alive&&current===version){error.value=e.message;if([403,404].includes(e.status)){selected.value=null;student.value=null;summary.value=null}}}
  finally{if(alive&&current===version)busy.value=false}
  await loadSummary(current)
}
async function open(obj){
  const current=++detailVersion;selected.value=null;detailBusy.value=true;note.value='';processError.value='';processKey=key()
  try{const result=await props.api('/warning/'+obj.warning_id);if(alive&&current===detailVersion)selected.value=result}
  catch(e){if(alive&&current===detailVersion){error.value=e.message;if([403,404].includes(e.status))await load()}}
  finally{if(alive&&current===detailVersion)detailBusy.value=false}
}
async function refreshSelected(){
  if(!selected.value)return
  try{selected.value=await props.api('/warning/'+selected.value.warning_id);processKey=key();processError.value='已读取最新版本，请核对后重新提交。'}
  catch(e){processError.value=e.message;if([403,404].includes(e.status)){selected.value=null;note.value='';await load()}}
}
async function process(action){
  if(saving.value||!selected.value)return
  saving.value=true;processError.value=''
  const ident=selected.value.warning_id
  try{await props.api(`/warning/${ident}/process`,{method:'PUT',body:JSON.stringify({action,note:note.value||null,expected_revision:selected.value.revision,request_key:processKey})});if(!alive)return;selected.value=null;note.value='';notice.value='预警已归档，可在对应历史状态中查看。';window.dispatchEvent(new Event('warning-updated'));await load()}
  catch(e){if(alive){processError.value=e.message;if([403,404].includes(e.status)){selected.value=null;note.value='';await load()}}}
  finally{saving.value=false}
}
async function poll(current=checkVersion){
  clearTimeout(timer)
  try{
    const results=await Promise.all(runs.value.map(r=>props.api('/warning/check/'+r.run_id)))
    if(!alive||current!==checkVersion)return
    runs.value=results;checkError.value=''
    if(results.some(r=>['queued','running'].includes(r.state)))timer=setTimeout(()=>poll(current),1500)
    else{checking.value=false;window.dispatchEvent(new Event('warning-updated'));await load()}
  }catch(e){if(alive&&current===checkVersion){checking.value=false;checkError.value=e.message;if([403,404].includes(e.status)){runs.value=[];items.value=[];summary.value=null;selected.value=null;student.value=null}}}
}
async function check(){
  if(checking.value)return
  checking.value=true;checkError.value='';notice.value=''
  const current=++checkVersion
  try{const result=await props.api('/warning/check',{method:'POST',body:JSON.stringify({class_id:classId.value?Number(classId.value):null,request_key:requestKey})});if(!alive||current!==checkVersion)return;runs.value=result.items;requestKey=key();if(!runs.value.length){checking.value=false;notice.value='请先配置任教班级，再执行检查。';return}await poll(current)}
  catch(e){if(alive&&current===checkVersion){checking.value=false;checkError.value=e.message}}
}
async function retryRun(run){
  checkError.value=''
  try{await props.api(`/warning/check/${run.run_id}/retry`,{method:'POST'});checking.value=true;await poll(++checkVersion)}catch(e){checkError.value=e.message}
}
watch([classId,type,level,status],()=>{page.value=0;load()})
watch(page,load)
onMounted(async()=>{window.addEventListener('practice-navigation',navigation);window.addEventListener('beforeunload',beforeUnload);try{classes.value=(await props.api('/dashboard/classes')).items;if(!alive)return;const params=new URLSearchParams(location.search),c=Number(params.get('student_class_id')),s=Number(params.get('student_id'));if(Number.isSafeInteger(c)&&c>0&&Number.isSafeInteger(s)&&s>0&&classes.value.some(x=>x.class_id===c))student.value={classId:c,studentId:s};else saveStudentLocation();await load()}catch(e){error.value=e.message}})
onBeforeUnmount(()=>{alive=false;++version;++detailVersion;++checkVersion;clearTimeout(timer);window.removeEventListener('practice-navigation',navigation);window.removeEventListener('beforeunload',beforeUnload)})
</script>
<template>
  <section class="warning-center">
    <div class="warning-toolbar"><label>班级<select v-model="classId" aria-label="班级"><option value="">全部任教班级</option><option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{c.name}}</option></select></label><label>处理状态<select v-model="status" aria-label="处理状态"><option v-for="(name,key) in statuses" :key="key" :value="key">{{name}}</option></select></label><label>预警类型<select v-model="type" aria-label="预警类型"><option value="">全部类型</option><option v-for="(name,key) in types" :key="key" :value="key">{{name}}</option></select></label><label>级别<select v-model="level" aria-label="级别"><option value="">全部级别</option><option v-for="(name,key) in levels" :key="key" :value="key">{{name}}</option></select></label><button class="primary" :disabled="checking" @click="check">{{checking?'正在检查…':'手动检查当前范围'}}</button><button class="secondary" :disabled="busy" @click="load">刷新列表</button></div>
    <p class="muted small">每天00:00 UTC（北京时间08:00）自动检查。无最低题量，仅待处理去重；处理后条件持续时，下一次独立检查可再次提醒。</p>
    <p v-if="summaryError" class="error" role="alert">汇总刷新失败：{{summaryError}} <button class="text-button" @click="loadSummary()">重试汇总</button></p><template v-if="summary"><p>待处理 {{summary.total}} 条 · 紧急 {{summary.critical_count}} 条 · 已归档 {{summary.archived_count}} 条</p><p v-for="c in summary.checks" :key="c.class_id" class="muted small">班级 {{classes.find(x=>x.class_id===c.class_id)?.name||c.class_id}} · 最近成功检查 {{time(c.last_success_at)}} · 最近任务 {{c.latest?runStates[c.latest.state]:'未检查'}}</p></template>
    <p v-if="notice" role="status">{{notice}}</p><p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="load">重试列表</button></p><p v-if="checkError" class="error" role="alert">{{checkError}} <button class="text-button" @click="runs.length?poll():check()">重试检查状态</button></p>
    <div v-for="run in runs" :key="run.run_id" class="check-status" role="status">检查 #{{run.run_id}} · {{runStates[run.state]}} · 学生{{run.progress}}／{{run.total_students}} · 新增{{run.counts.created||0}}／更新{{run.counts.updated||0}}／去重{{run.counts.deduplicated||0}}<button v-if="run.state==='failed'" class="text-button" @click="retryRun(run)">恢复此检查</button></div>
    <p v-if="busy||detailBusy" role="status">正在读取预警…</p><div v-if="!busy&&!error&&!items.length" class="empty"><span>⚗</span><h2>当前筛选范围没有预警记录</h2><p>可切换处理状态查看历史，或手动检查当前授权范围。</p></div>
    <div v-if="items.length" class="warning-list">
    <article v-for="obj in items" :key="obj.warning_id" class="warning-card"><div><header><h2>{{obj.name}} · {{obj.title}}</h2><span class="tag">{{levels[obj.level]}}</span><span class="tag">{{statuses[obj.status]}}</span></header><p v-if="!obj.condition_active" class="muted">当前依据已不满足，仍待教师核对处理；原始触发依据保留。</p><p v-if="obj.type==='high_error_rate'">错{{obj.current_evidence.error_count}}／共{{obj.current_evidence.sample_count}}题 · 错题率{{percent(obj.current_evidence.error_rate)}}</p><p v-if="obj.type==='score_drop'">相对下降{{percent(obj.current_evidence.drop_rate)}}</p><p v-if="obj.type==='no_login'">距最近作答约{{Math.floor(obj.current_evidence.elapsed_hours/24)}}天</p><p v-for="exam in obj.current_evidence.records||[]" :key="exam.key">{{exam.title}} · {{percent(exam.score_rate)}}（{{exam.earned}}／{{exam.possible}}分）</p><p class="muted small">首次发现 {{time(obj.first_detected_at)}} · 最近检查 {{time(obj.last_checked_at)}}</p><p v-if="obj.note">处理备注：{{obj.note}}</p></div><div class="warning-actions"><button class="secondary" @click="open(obj)">{{obj.status==='pending'?'查看与处理':'查看历史'}}</button><button class="text-button" @click="studentDetail(obj)">学生详细学情</button></div></article>
    </div>
    <div class="warning-pages"><button class="secondary" :disabled="page===0||busy" @click="page--">上一页预警</button><span>共{{total}}条</span><button class="secondary" :disabled="(page+1)*20>=total||busy" @click="page++">下一页预警</button></div>
    <div v-if="selected" class="warning-backdrop" @click.self="close" @keydown.esc.stop="close"><section v-dialog-focus class="warning-modal" role="dialog" aria-modal="true" aria-labelledby="warning-title"><div class="warning-modal-heading"><h2 id="warning-title">{{selected.name}} · {{selected.title}}</h2><button class="secondary" :disabled="saving" @click="close">关闭</button></div><p>{{levels[selected.level]}} · {{statuses[selected.status]}} · {{selected.condition_active?'当前仍满足规则':'当前依据已不满足，待核对'}}</p><details><summary>原始触发依据</summary><WarningEvidence :data="selected.original_evidence"/></details><details><summary>当前检测依据</summary><WarningEvidence :data="selected.current_evidence"/></details><h3>变更与处理历史</h3><ul><li v-for="(event,i) in selected.events" :key="i">{{time(event.time)}} · {{{created:'首次触发',evidence_updated:'依据更新',condition_cleared:'条件解除',processed:'已处理',ignored:'已忽略'}[event.kind]||event.kind}}<span v-if="event.actor"> · 处理账号 #{{event.actor}}</span><p v-if="event.detail.note"><span v-html="render(event.detail.note)"></span></p></li></ul><p v-if="selected.status!=='pending'">处理账号 #{{selected.processed_by}} · {{time(selected.processed_at)}}<br>备注：{{selected.note||'未填写'}}</p><template v-else><label>处理备注（可选）<textarea v-model="note" maxlength="1000" rows="3" :disabled="saving" placeholder="记录沟通或跟进情况"></textarea></label><p v-if="processError" class="error" role="alert">{{processError}} <button class="text-button" @click="refreshSelected">读取最新预警版本</button></p><div class="warning-actions"><button class="primary" :disabled="saving" @click="process('processed')">标记已处理</button><button class="secondary" :disabled="saving" @click="process('ignored')">忽略并留痕</button></div></template><button class="text-button" :disabled="saving" @click="studentDetail(selected)">查看学生详细学情</button></section></div>
    <StudentInsightsDrawer v-if="student" :key="student.classId+':'+student.studentId" :api="api" :class-id="student.classId" :student-id="student.studentId" @close="student=null"/>
  </section>
</template>
<style scoped>
.warning-toolbar{display:flex;flex-wrap:wrap;gap:12px;align-items:end}.warning-toolbar label{min-width:0;flex:0 1 180px}.warning-toolbar select{min-width:0;width:100%}
.warning-center { max-width: 80rem; }
.warning-list { margin: 12px 0; background: white; border: 1px solid #dde3e7; border-radius: 8px; }
.warning-card { display: flex; align-items: center; justify-content: space-between; gap: 8px 16px; padding: 10px 14px; }
.warning-card + .warning-card { border-top: 1px solid #e5eaed; }
.warning-card > div:first-child { min-width: 0; overflow-wrap: anywhere; }
.warning-card header { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 8px; }
.warning-card h2 { font-size: 15px; margin: 0; }
.warning-card p { margin: 3px 0 0; }
.warning-actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}.warning-card>.warning-actions{flex-shrink:0;align-self:center}.warning-pages{display:flex;justify-content:flex-end;gap:8px;align-items:center}.check-status{padding:10px;border-left:3px solid #002147;background:#faf8f5;margin:8px 0}.warning-backdrop{position:fixed;inset:0;background:#00214755;z-index:50;display:flex;align-items:center;justify-content:center;padding:16px}.warning-modal{background:#fff;padding:24px;border-radius:12px;width:min(640px,100%);max-height:90vh;overflow:auto}.warning-modal-heading{display:flex;justify-content:space-between;align-items:start;gap:12px}.warning-modal pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;background:#faf8f5;padding:12px}.warning-modal textarea{width:100%;resize:vertical}.warning-modal details{margin:14px 0}.warning-modal summary{cursor:pointer}@media(max-width:800px){.warning-card{flex-direction:column;align-items:flex-start;padding:10px 12px}.warning-card>.warning-actions{align-self:start}.warning-toolbar label{min-width:0;flex:1 1 120px}.warning-toolbar button{white-space:normal}.warning-modal{padding:16px}.warning-pages{flex-wrap:wrap}}
</style>
