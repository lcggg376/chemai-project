<script setup>
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import {ref,computed,watch,onMounted,onUnmounted} from 'vue'
import {render} from './formula.js'
import {dialogFocus as vDialogFocus} from './dialogFocus.js'
const props=defineProps({api:{type:Function,required:true},user:{type:Object,required:true},studentPortal:Boolean})
const classes=ref([]),papers=ref([]),records=ref([]),classId=ref(''),paperId=ref(''),recordId=ref('')
const report=ref(null),busy=ref(false),loading=ref(false),error=ref(''),notice=ref(''),dialog=ref(''),reason=ref('concept'),comment=ref(''),settings=ref({})
const cohort=ref(null),search=ref(''),filter=ref(''),page=ref(0),historyRows=ref([])
const dialogOpener=ref(null)
const isTeacher=computed(()=>props.user.role==='teacher')
const labels={concept:'概念不理解',calculation:'计算错误',reading:'审题失误',forgetting:'知识遗忘'}
const levels={good:'掌握较好',developing:'发展中',weak:'需要巩固'}
const states={pending:'已排队',running:'正在自动分析',completed:'分析完成',partial:'部分调用失败，可重试',failed:'分析失败，可重试'}
const percent=v=>v==null?'未知':(v*100).toFixed(1)+'%'
let version=0,catalogVersion=0,timer,disposed=false
let cohortVersion=0
const current=computed(()=>records.value.find(r=>r.record_id===Number(recordId.value)))
const activeJob=computed(()=>report.value?.job)
const running=computed(()=>['pending','running'].includes(activeJob.value?.state))
const visibleStudents=computed(()=>{const rows=(cohort.value?.students||[]).filter(r=>r.display_name.includes(search.value)&&(!filter.value||r.dominant_reason===filter.value));return {total:rows.length,rows:rows.slice(page.value*20,(page.value+1)*20)}})
watch([search,filter],()=>page.value=0)
function clearPoll(){clearTimeout(timer);timer=null}
async function loadCohort(){
 const c=classId.value,p=paperId.value,id=++cohortVersion
 if(!isTeacher.value||!c||!p)return
 const students=[];let summary,offset=0
 while(true){const d=await props.api('/diagnosis/barrier/'+c+'/'+p+'?limit=100&offset='+offset);summary=d;students.push(...d.students);if(students.length>=d.total)break;offset+=100}
 if(!disposed&&id===cohortVersion&&c===classId.value&&p===paperId.value)cohort.value={...summary,students}
}
async function loadReport(){
 clearPoll();const id=++version,selected=recordId.value
 if(!selected){report.value=null;loading.value=false;return}
 loading.value=true;error.value=''
 try{const data=await props.api('/diagnosis/records/'+selected+'/report');if(disposed||id!==version||selected!==recordId.value)return;report.value=data
 if(['pending','running'].includes(data.job?.state))timer=setTimeout(loadReport,1500)
 else await loadCohort().catch(e=>{if(id===version&&!disposed)error.value='班级统计读取失败：'+e.message})
 }catch(e){if(id===version&&!disposed){error.value=e.message;report.value=null}}
 finally{if(id===version)loading.value=false}
}
async function loadRecords(){
 const selected=paperId.value,id=++catalogVersion;++version;++cohortVersion;clearPoll();recordId.value='';report.value=null;records.value=[];cohort.value=null;loading.value=false;error.value=''
 if(isTeacher.value&&(!classId.value||!selected))return
 try{const all=[];let offset=0;while(true){const d=await props.api('/diagnosis/records?limit=100&offset='+offset+(selected?'&paper_id='+selected:''));all.push(...d.items);if(all.length>=d.total)break;offset+=100}
 if(disposed||id!==catalogVersion)return;records.value=all;recordId.value=props.studentPortal&&all.some(r=>r.record_id===Number(new URLSearchParams(location.search).get('record_id')))?Number(new URLSearchParams(location.search).get('record_id')):all[0]?.record_id||''
 await loadCohort()
 }catch(e){if(id===catalogVersion&&!disposed)error.value=e.message}
}
async function loadPapers(){
 const selected=classId.value,id=++catalogVersion;++version;++cohortVersion;clearPoll();papers.value=[];paperId.value='';recordId.value='';records.value=[];report.value=null;cohort.value=null;loading.value=false;error.value=''
 if(!selected)return
 try{const all=[];let offset=0;while(true){const d=await props.api('/diagnosis/exams?class_id='+selected+'&limit=100&offset='+offset);all.push(...d.items);if(all.length>=d.total)break;offset+=100}
 if(id===catalogVersion&&!disposed){papers.value=all;paperId.value=all[0]?.paper_id||''}}
 catch(e){if(id===catalogVersion&&!disposed)error.value=e.message}
}
watch(classId,loadPapers)
watch(paperId,loadRecords)
watch(recordId,()=>{historyRows.value=[];if(props.studentPortal&&recordId.value){const q=new URLSearchParams(location.search);q.set('record_id',recordId.value);window.history.replaceState({...window.history.state},'',location.pathname+'?'+q);window.dispatchEvent(new Event('student-location'))}loadReport()})
async function act(fn){if(busy.value)return;busy.value=true;error.value='';notice.value='';try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}}
async function complete(){await act(async()=>{const id=recordId.value;await props.api('/diagnosis/records/'+id+'/complete',{method:'POST',body:'{}'});notice.value='考试已完成登记，系统将自动分析全部错题。';if(recordId.value===id)await loadReport()})}
async function retry(){await act(async()=>{await props.api('/diagnosis/jobs/'+activeJob.value.job_id+'/retry',{method:'POST',body:'{}'});await loadReport()})}
function rememberOpener(event){dialogOpener.value=event?.currentTarget||null}
function openOverride(event){rememberOpener(event);dialog.value='override'}
async function openSettings(event){rememberOpener(event);await act(async()=>{settings.value=await props.api('/diagnosis/config/'+props.user.profile_id);dialog.value='settings'})}
async function saveSettings(){await act(async()=>{await props.api('/diagnosis/config/'+props.user.profile_id,{method:'PUT',body:JSON.stringify(settings.value)});dialog.value='';notice.value='阈值已保存';await loadReport()})}
async function override(){await act(async()=>{await props.api('/diagnosis/override/'+report.value.student_id,{method:'PUT',body:JSON.stringify({reason_type:reason.value,reason:comment.value,expected_revision:report.value.profile_revision})});dialog.value='';comment.value='';await loadReport();notice.value='教师决定已保存，未修改原始成绩或模型置信度。'})}
async function refreshVersion(){const draft=comment.value;await loadReport();comment.value=draft;notice.value='已读取新版本，请核对后再提交。'}
async function showHistory(event){rememberOpener(event);await act(async()=>{const d=await props.api('/diagnosis/history/'+report.value.student_id+'?limit=20');historyRows.value=d.items;dialog.value='history'})}
onMounted(async()=>{if(isTeacher.value){try{let offset=0,all=[];while(true){const d=await props.api('/diagnosis/classes?limit=100&offset='+offset);all.push(...d.items);if(all.length>=d.total)break;offset+=100}if(!disposed){classes.value=all;classId.value=all[0]?.class_id||''}}catch(e){error.value=e.message}}else await loadRecords()})
onUnmounted(()=>{disposed=true;version++;catalogVersion++;cohortVersion++;clearPoll()})
</script>

<template>
 <div class="diagnosis-workbench">
  <p class="muted">从考试结果找到下一步。掌握度来自已判分作答，错因分析保留证据与置信度。</p>
  <div class="diagnosis-tools">
   <label v-if="isTeacher">班级<select v-model="classId" :disabled="busy"><option value="">请选择班级</option><option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{c.name}}</option></select></label>
   <label v-if="isTeacher">考试<select v-model="paperId" :disabled="busy"><option value="">暂无考试</option><option v-for="p in papers" :key="p.paper_id" :value="p.paper_id">{{p.name}}</option></select></label>
   <label>学生 / 作答记录<select v-model="recordId" :disabled="busy"><option value="">暂无作答记录</option><option v-for="r in records" :key="r.record_id" :value="r.record_id">{{r.display_name}} · {{r.name}} · 第{{r.attempt_number}}次</option></select></label>
   <button class="secondary" :disabled="!recordId||busy||loading" @click="loadReport">刷新报告</button>
   <button v-if="isTeacher" class="secondary" :disabled="busy" @click="openSettings">诊断设置</button>
  </div>
  <p v-if="error" role="alert" class="error">{{error}} <button v-if="dialog==='override'" class="text-button" @click="refreshVersion">读取最新版本，保留原因</button></p>
  <p v-if="notice" role="status" class="bank-success">{{notice}}</p>
  <section v-if="current&&!current.completed_at&&!report?.completed_at" class="diagnosis-card">
   <h2>考试记录尚未完成</h2><p>完成登记只适用于服务器已保存完整判分的记录，不会提交或更改分数。</p><button class="primary" :disabled="busy" @click="complete">完成考试并自动分析</button>
  </section>
  <div v-if="!recordId&&!loading" class="empty"><template v-if="isTeacher&&(!classId||!paperId)"><h2>请先选择班级和考试</h2><p>选择后查看对应学生的诊断报告。</p></template><template v-else><h2>暂无可诊断的作答记录</h2><p>请先完成考试及判分；此页面不会生成演示成绩。</p></template></div>
  <p v-if="loading" role="status">正在读取报告…</p>
  <template v-if="report">
   <a class="secondary" :href="(isTeacher?'/practice/manage?student_id='+report.student_id+'&':(studentPortal?'/student/practice?':'/practice?'))+'kp='+encodeURIComponent((report.knowledge_points||[]).filter(k=>k.mastery<0.6).map(k=>k.name).slice(0,3).join('，'))">{{isTeacher?'布置针对性练习':'从薄弱知识点开始练习'}} →</a>
   <section class="diagnosis-card diagnosis-status">
    <div><span class="eyebrow">{{report.display_name}} · 第{{report.attempt_number}}次作答</span><h2>{{states[activeJob?.state]||'尚未生成新版诊断'}}</h2><p v-if="activeJob">已处理 {{activeJob.processed_count}} / {{activeJob.total_count}} 道错题</p><p v-if="running">系统会自动分批处理，无需逐批点击。</p></div>
    <div><button v-if="!activeJob" class="primary" :disabled="busy" @click="complete">完成登记并自动分析</button><button v-if="['failed','partial'].includes(activeJob?.state)" class="primary" :disabled="busy" @click="retry">重试失败诊断</button><button class="secondary" :disabled="busy" @click="showHistory">诊断历史</button></div>
   </section>
   <p v-if="report.stale" class="error">作答来源已变化，旧诊断不再代表当前结果。请重新完成登记。</p>
   <button v-if="report.stale" class="secondary" :disabled="busy" @click="complete">登记更新后的作答</button>
   <section class="diagnosis-card">
    <div class="diagnosis-heading"><h2>知识掌握热力图</h2><span class="muted">正确数 / 实际判分数 · 未考察不等于0分</span></div>
    <div class="mastery-legend"><span>较好 ≥80%</span><span>发展中 60%–80%</span><span>薄弱 &lt;60%</span><span>标有「样本少」的知识点，暂不作稳定掌握结论</span></div>
    <div class="mastery-grid"><article v-for="p in report.knowledge_points" :key="p.name" :class="['mastery-cell',p.level]"><strong>{{p.name}}</strong><b>{{percent(p.mastery)}}</b><span>{{levels[p.level]}} · {{p.correct}} / {{p.total}}题 <small v-if="p.sample_small">· 样本少</small></span><small v-if="p.previous_mastery!=null">较前序记录 {{p.trend>=0?'+':''}}{{(p.trend*100).toFixed(1)}} 个百分点</small><small v-if="p.persistent_reason">连续{{labels[p.persistent_reason]}}达到关注阈值</small><small v-if="p.mastery_streak_met">近期连续答对达到设置阈值</small></article></div>
    <p v-if="!report.knowledge_points.length" class="empty">没有可统计的知识点标签</p>
   </section>
   <div class="diagnosis-columns">
    <section class="diagnosis-card"><h2>本次考试错因分布</h2><div v-for="(label,key) in labels" :key="key" class="reason-row"><span>{{label}}</span><div class="reason-track"><i :style="{width:((report.profile?.[key]||0)*100)+'%'}"></i></div><b>{{report.reason_counts[key]}}题</b></div><p class="muted">未知 / 证据不足 {{report.unknown_count}} 题；建议复核 {{report.needs_review_count}} 题。占比并非模型置信度。</p></section>
    <section class="diagnosis-card"><h2>累计画像 <small>{{report.profile_origin==='teacher'?'教师决定':'分类计数'}}</small></h2><p v-if="!report.overall_profile">暂无四类累计画像。已有三维历史数据保持原样。</p><p v-for="(v,k) in report.overall_profile||{}" :key="k">{{labels[k]}}：{{percent(v)}}</p><button v-if="isTeacher" class="secondary" :disabled="busy" @click="openOverride">教师复核 / 覆盖</button></section>
   </div>
   <section class="diagnosis-card"><h2>下一步学习建议</h2><p v-for="s in report.suggestions" :key="s.knowledge_point"><strong>{{s.knowledge_point}}：</strong><span v-html="render(s.text)"></span></p><p v-if="!report.suggestions.length">本次没有低于60%的知识点；可继续通过不同题目验证掌握。</p><h3>推荐练习</h3><article v-for="q in report.recommendations" :key="q.question_id" class="recommended-question"><span class="knowledge-tag">{{q.why}}</span><div class="formula-text" v-html="render(q.content)"></div><QuestionVisuals :diagnosis-record-id="report.record_id" :content="q.visual_content" :api="api" slot="content"/><QuestionOptions :diagnosis-record-id="report.record_id" :options="q.options" :content="q.visual_content" :api="api"/></article><p v-if="!report.recommendations.length" class="muted">当前题库暂无匹配练习，不生成虚构题目。</p></section>
   <section class="diagnosis-card"><h2>逐题诊断依据</h2><details v-for="a in report.answers" :key="a.answer_id"><summary>题目 #{{a.answer_id}} · {{a.is_correct?'答对':labels[a.diagnosis?.reason_type]||'错因待确认'}} <span v-if="a.diagnosis?.needs_review">· 建议复核</span></summary><div class="formula-text" v-html="render(a.question.content)"></div><QuestionVisuals :diagnosis-record-id="report.record_id" :content="a.question.visual_content" :api="api" slot="content"/><QuestionOptions :diagnosis-record-id="report.record_id" :options="a.question.options" :content="a.question.visual_content" :api="api"/><p>学生作答：<span v-html="render(a.student_answer)"></span></p><p>标准答案：<span v-html="render(a.question.answer)"></span></p><template v-if="a.diagnosis"><p>来源：{{a.diagnosis.source}} · 置信度：{{percent(a.diagnosis.confidence)}} <span v-if="a.diagnosis.conflict">· 规则与模型冲突</span></p><p class="formula-text" v-html="render(a.diagnosis.reasoning)"></p><p class="formula-text" v-html="render(a.diagnosis.suggestion)"></p><p v-for="hit in a.diagnosis.rule?.matches||[]" :key="hit.id">规则 {{hit.id}}：<span v-html="render(hit.reasoning)"></span></p><p v-for="n in a.diagnosis.review_notes||[]" :key="n" class="error">{{n}}</p><p v-if="a.diagnosis.error_code" class="muted">模型状态：{{a.diagnosis.error_code}}，已按实际可用证据处理。</p><p v-if="a.diagnosis.audit" class="muted">化学审核：{{a.diagnosis.audit.overall}}；规则覆盖有限，建议仍需教师核对。</p></template><p v-else-if="!a.is_correct">暂无新版四类诊断，旧三维标签未被强行转换。</p></details></section>
   <section v-if="isTeacher&&cohort" class="diagnosis-card"><h2>班级本次考试</h2><p>全班{{cohort.class_total}}人；未知或并列{{cohort.unknown_or_mixed}}人。筛选列表不改变全班统计。</p><div class="diagnosis-tools"><label>搜索学生<input v-model="search" placeholder="学生化名"></label><label>错因筛选<select v-model="filter"><option value="">全部</option><option v-for="(v,k) in labels" :key="k" :value="k">{{v}}</option></select></label></div><button v-for="s in visibleStudents.rows" :key="s.student_id" class="secondary student-chip" @click="recordId=records.find(r=>r.student_id===s.student_id)?.record_id||''">{{s.display_name}} · {{labels[s.dominant_reason]||'未知/并列'}}</button><div class="pagination"><button class="secondary" :disabled="!page" @click="page--">上一页</button><span>{{page+1}} / {{Math.max(1,Math.ceil(visibleStudents.total/20))}}</span><button class="secondary" :disabled="(page+1)*20>=visibleStudents.total" @click="page++">下一页</button></div></section>
  </template>
  <div v-if="dialog" class="modal-backdrop" @keydown.esc="!busy&&(dialog='')" @click.self="!busy&&(dialog='')"><section v-dialog-focus="dialogOpener" class="modal diagnosis-modal" role="dialog" aria-modal="true" aria-labelledby="diagnosis-modal-title"><h2 id="diagnosis-modal-title">{{dialog==='settings'?'诊断阈值':dialog==='history'?'诊断历史':'教师整体画像覆盖'}}</h2>
   <form v-if="dialog==='settings'" @submit.prevent="saveSettings"><label v-for="(v,k) in settings" :key="k">{{labels[k]||'连续正确'}}阈值<input v-model.number="settings[k]" type="number" min="1" max="20" required :disabled="busy"></label><p>阈值只影响持续性提示，不重写诊断置信度。</p><button class="primary" :disabled="busy">保存设置</button></form>
   <form v-else-if="dialog==='override'" @submit.prevent="override"><p>这是教师对累计画像的决定，所选类型占比为100%；不更改成绩、逐题证据或模型置信度。</p><label>教师判定<select v-model="reason" :disabled="busy"><option v-for="(v,k) in labels" :key="k" :value="k">{{v}}</option></select></label><label>覆盖原因<textarea v-model="comment" required maxlength="2000" :disabled="busy"></textarea></label><button class="primary" :disabled="busy">确认覆盖</button><button type="button" class="secondary" :disabled="busy" @click="refreshVersion">读取最新版本</button></form>
   <div v-else><article v-for="r in historyRows" :key="r.record_id"><h3>{{r.name}} · 第{{r.attempt_number}}次</h3><p v-for="p in r.knowledge_points" :key="p.name">{{p.name}} {{percent(p.mastery)}}（{{p.total}}题）</p><p v-if="isTeacher" v-for="e in r.events.filter(e=>e.kind==='profile_override')" :key="e.event_id">教师覆盖原因：{{e.detail.reason}}</p></article><p v-if="!historyRows.length">暂无历史</p></div>
   <p v-if="error" class="error" role="alert">{{error}}</p><button class="secondary" :disabled="busy" @click="dialog=''">关闭</button>
  </section></div>
 </div>
</template>

<style scoped>
.diagnosis-tools{display:flex;align-items:end;gap:10px;flex-wrap:wrap;margin:12px 0}.diagnosis-tools label{min-width:0;flex:0 1 260px}.diagnosis-tools select{width:100%;min-width:0}.diagnosis-card{background:white;border:1px solid #e1e6eb;border-radius:8px;padding:16px;margin:14px 0;min-width:0}.diagnosis-card h2{margin-bottom:10px}.diagnosis-card h3{margin:16px 0 10px}.diagnosis-status,.diagnosis-heading{display:flex;justify-content:space-between;gap:16px;align-items:center;flex-wrap:wrap}.diagnosis-status button{margin:4px}
.mastery-legend { display: flex; flex-wrap: wrap; gap: 3px 14px; font-size: 12px; margin: 4px 0 10px; color: #5e6e7b; }
.mastery-grid { display: grid; grid-template-columns: repeat(auto-fill,minmax(min(100%, 15rem),1fr)); gap: 6px; }
.mastery-cell { min-width: 0; overflow-wrap: anywhere; padding: 9px 11px; border-radius: 4px; display: grid; grid-template-columns: minmax(0,1fr) auto; align-content: start; gap: 2px 8px; }
.mastery-cell b { align-self: start; font-size: 15px; font-variant-numeric: tabular-nums; }
.mastery-cell > :is(span,small) { grid-column: 1 / -1; font-size: 12px; }
.mastery-cell small { font-size: 12px; }
.good{background:#edf6ef;border-color:#48816d}.weak{background:#fcf0eb;border-color:#ba7352}.developing{background:#f9f3e6;border-color:#b59651}.diagnosis-columns{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:14px;align-items:start}.diagnosis-columns .diagnosis-card{margin:0}.reason-row{display:flex;gap:10px;align-items:center;margin:12px 0}.reason-row>span{width:75px;font-size:12px}.reason-track{flex:1;height:9px;background:#eef1f5;border-radius:8px}.reason-track i{display:block;height:100%;background:#397b82;border-radius:8px}.diagnosis-card details{padding:12px 0;border-bottom:1px solid #eee}.diagnosis-card summary{cursor:pointer;font-weight:600}.diagnosis-card p{margin:10px 0}.recommended-question{padding:14px 0;border-bottom:1px solid #eee}.recommended-question .formula-text{margin-top:10px}.student-chip{margin:5px}.diagnosis-modal{max-height:88vh;overflow:auto;width:min(640px,calc(100vw - 28px))}.diagnosis-modal label{margin:16px 0}.diagnosis-modal button{margin:6px}.formula-text{overflow-wrap:anywhere;white-space:pre-wrap}@media(max-width:760px){.diagnosis-columns{grid-template-columns:1fr}.diagnosis-card{padding:14px}.diagnosis-tools label{min-width:100%;}.diagnosis-modal{padding:18px}}
</style>
