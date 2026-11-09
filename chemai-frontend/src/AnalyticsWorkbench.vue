<script setup>
import {ref,watch,onMounted,onBeforeUnmount} from 'vue'
import DashboardChart from './DashboardChart.vue'
import StudentInsightsDrawer from './StudentInsightsDrawer.vue'
const props=defineProps({api:Function})
const classes=ref([]),classId=ref(''),source=ref('exam'),panel=ref(null),busy=ref(false),error=ref('')
const heat=ref(null),heatError=ref(''),heatBusy=ref(false),heatPage=ref(0),knowledgePage=ref(0)
const trend=ref([]),trendError=ref(''),trendBusy=ref(false),studentId=ref(null)
const sources={exam:'正式考试',adaptive:'自适应练习',review:'间隔复习',reinforcement:'错题强化',legacy_practice:'历史练习'}
const qualityLabels={untagged:'缺少知识点标签的题目',stale_diagnosis:'待更新的过期诊断',invalid_or_future_exam:'暂不能纳入的考试记录',invalid_practice_score:'分数异常的练习记录'}
const reasons={concept:'概念',calculation:'计算',reading:'审题',forgetting:'遗忘'}
const percent=v=>v==null?'未覆盖':(v*100).toFixed(1)+'%'
let version=0,heatVersion=0,alive=true,initializing=true
function saveLocation(){const params=new URLSearchParams();if(classId.value)params.set('class_id',classId.value);params.set('source',source.value);if(studentId.value)params.set('student_id',studentId.value);history.replaceState(history.state,'','/dashboard?'+params)}
function openStudent(id){studentId.value=id;saveLocation()}
function closeStudent(){studentId.value=null;saveLocation()}
async function load(){
  const current=++version;++heatVersion;panel.value=null;heat.value=null;trend.value=[];error.value='';heatError.value='';trendError.value='';busy.value=true
  if(!classId.value){busy.value=false;return}
  saveLocation()
  try{const result=await props.api(`/dashboard/class/${classId.value}?source=${source.value}`);if(!alive||current!==version)return;panel.value=result;const requests=[];if(result.heatmap&&heatPage.value===0){heat.value=result.heatmap;heatBusy.value=false}else requests.push(loadHeat(current));if(Array.isArray(result.trend)){trend.value=result.trend;trendBusy.value=false}else requests.push(loadTrend(current));await Promise.all(requests)}
  catch(e){if(alive&&current===version){error.value=e.message;if([403,404].includes(e.status)){studentId.value=null;panel.value=null;heat.value=null;trend.value=[]}}}
  finally{if(alive&&current===version)busy.value=false}
}
async function loadHeat(current=version){
  const request=++heatVersion;heatBusy.value=true;heatError.value=''
  try{const result=await props.api(`/dashboard/class/${classId.value}/heatmap?source=${source.value}&offset=${heatPage.value*20}&limit=20`);if(alive&&current===version&&request===heatVersion)heat.value=result}
  catch(e){if(alive&&current===version&&request===heatVersion){heatError.value=e.message;if([403,404].includes(e.status)){panel.value=null;heat.value=null;trend.value=[];studentId.value=null;error.value=e.message}}}
  finally{if(alive&&current===version&&request===heatVersion)heatBusy.value=false}
}
async function loadTrend(current=version){
  trendBusy.value=true;trendError.value=''
  try{const result=await props.api(`/dashboard/class/${classId.value}/trend`);if(alive&&current===version)trend.value=result.items}
  catch(e){if(alive&&current===version){trendError.value=e.message;if([403,404].includes(e.status)){panel.value=null;heat.value=null;studentId.value=null;error.value=e.message}}}
  finally{if(alive&&current===version)trendBusy.value=false}
}
async function initialize(){
  busy.value=true;error.value=''
  try{const result=await props.api('/dashboard/classes');if(!alive)return;classes.value=result.items;const params=new URLSearchParams(location.search);const requested=params.get('class_id');if(requested&&!classes.value.some(c=>String(c.class_id)===requested)){error.value='所选班级已不可访问，请重新选择任教班级。';classId.value='';return}source.value=params.get('source') in sources?params.get('source'):'exam';classId.value=requested||classes.value[0]?.class_id||'';studentId.value=Number(params.get('student_id'))||null;initializing=false;await load()}
  catch(e){if(alive)error.value=e.message}
  finally{initializing=false;if(!classId.value||error.value)busy.value=false}
}
watch([classId,source],()=>{if(initializing)return;studentId.value=null;heatPage.value=0;knowledgePage.value=0;load()},{flush:'sync'})
watch(heatPage,()=>{if(!initializing)loadHeat()})
function refreshed(){if(classId.value)load()}
onMounted(()=>{initialize();window.addEventListener('warning-updated',refreshed)})
onBeforeUnmount(()=>{alive=false;++version;++heatVersion;window.removeEventListener('warning-updated',refreshed)})
</script>
<template>
  <section class="analytics-workbench">
    <div class="dashboard-filters"><label>任教班级<select v-model="classId" aria-label="任教班级"><option value="" disabled>请选择班级</option><option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{c.name}}</option></select></label><label>学习数据来源<select v-model="source" aria-label="学习数据来源"><option v-for="(name,key) in sources" :key="key" :value="key">{{name}}</option></select></label><button class="secondary" :disabled="busy" @click="classes.length?load():initialize()">刷新学情</button></div>
    <p class="muted small">当前班级名单、当前教师可见数据。考试与各类练习分开统计。</p>
    <p v-if="busy" role="status">正在汇总班级学情…</p><p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="classId?load():initialize()">重试</button></p>
    <div v-if="!busy&&!classes.length&&!error" class="empty"><span>⚗</span><h2>请先由学校配置化学任教班级</h2><p>配置完成后，刷新即可查看班级名单与正式学习结果。</p></div>
    <template v-if="panel">
      <div class="dashboard-kpis"><article><strong>{{panel.overview.total_students}}</strong><span>班级人数</span></article><article><strong>{{panel.overview.exam_count}}</strong><span>正式考试场次</span></article><article><strong>{{panel.overview.attention_count}}</strong><span>需关注学生（已去重）</span></article><article><strong>{{panel.overview.recent_exam_avg==null?'—':panel.overview.recent_exam_avg.toFixed(1)}}</strong><span>最近考试平均分／百分制</span></article></div>
      <p>{{sources[source]}}：正式{{panel.overview.source_mastery.sample_count}}题 · 得分率{{percent(panel.overview.source_mastery.score_rate)}} · 完全答对率{{percent(panel.overview.source_mastery.accuracy)}}</p>
      <section class="dashboard-section"><h2>连续两场低于60%的学生</h2><p class="muted small">比较最近两场不同考试；每场采用最新完成尝试，满60%不触发。成绩条件即时计算，不等待每日预警检查。</p><p v-if="!panel.low_score_students.length">当前没有符合条件的学生。</p><div class="low-students"><button v-for="s in panel.low_score_students" :key="s.student_id" class="low-student secondary" @click="openStudent(s.student_id)"><strong>{{s.name}} · 需关注</strong><span v-for="exam in s.low_score_exams" :key="exam.key">{{exam.title}} {{percent(exam.score_rate)}}</span></button></div></section>
      <div class="dashboard-charts"><section class="dashboard-section"><h2>知识点班级得分率</h2><DashboardChart title="知识点得分率" :labels="panel.knowledge_points.slice(0,8).map(k=>k.knowledge_point)" :values="panel.knowledge_points.slice(0,8).map(k=>k.score_rate*100)"/><p class="small muted">图中显示前8项；全部知识点及题量见下表。得分率包含部分得分。</p></section><section class="dashboard-section"><h2>四类障碍构成</h2><DashboardChart type="doughnut" title="四类障碍" :labels="Object.values(reasons)" :values="panel.barriers.coverage?Object.keys(reasons).map(r=>panel.barriers.values[r]*100):[]"/><p class="small muted">有效覆盖{{panel.barriers.coverage}}人 · 旧版画像{{panel.barriers.legacy_coverage}}人（未混算） · 无数据{{panel.barriers.no_data}}人</p></section></div>
      <section class="dashboard-section"><h2>最近5次考试平均分变化</h2><button class="text-button" :disabled="trendBusy" @click="loadTrend()">刷新趋势</button><p v-if="trendBusy" role="status">正在读取考试趋势…</p><p v-if="trendError" class="error" role="alert">{{trendError}} <button class="text-button" @click="loadTrend()">重试趋势</button></p><DashboardChart v-if="!trendError" type="line" title="班级考试平均分" :labels="trend.map(r=>r.name)" :values="trend.map(r=>r.percent_score)"/><p class="muted small">{{panel.meta.trend_note}}。仅显示真实已有考试，不补虚拟趋势。</p></section>
      <section class="dashboard-section"><h2>全部知识点</h2><details><summary>查看错题率Top8</summary><ol><li v-for="kp in panel.top_errors" :key="kp.knowledge_point">{{kp.knowledge_point}}：{{percent(kp.error_rate)}}（错{{kp.error_count}}／共{{kp.sample_count}}题）</li></ol></details><div class="dashboard-table"><table><thead><tr><th>知识点</th><th>班级得分率</th><th>完全答对率</th><th>错题率</th><th>错误／题量</th></tr></thead><tbody><tr v-for="kp in panel.knowledge_points.slice(knowledgePage*20,(knowledgePage+1)*20)" :key="kp.knowledge_point"><th>{{kp.knowledge_point}}</th><td>{{percent(kp.score_rate)}}</td><td>{{percent(kp.accuracy)}}</td><td>{{percent(kp.error_rate)}}</td><td>{{kp.error_count}}／{{kp.sample_count}}</td></tr></tbody></table></div><p v-if="!panel.knowledge_points.length" class="muted">请先积累此来源的正式作答，再查看知识点得分。</p><div class="dashboard-pages"><button class="secondary" :disabled="knowledgePage===0" @click="knowledgePage--">上一页知识点</button><span>共{{panel.knowledge_points.length}}项</span><button class="secondary" :disabled="(knowledgePage+1)*20>=panel.knowledge_points.length" @click="knowledgePage++">下一页知识点</button></div></section>
      <section class="dashboard-section"><h2>学生 × 知识点得分率热力图</h2><button class="text-button" :disabled="heatBusy" @click="loadHeat()">刷新热力图</button><p class="small muted">格内为得分率；未覆盖与0分分别展示。点击学生查看详细学情。</p><p v-if="heatBusy" role="status">正在读取热力图…</p><p v-if="heatError" class="error" role="alert">{{heatError}} <button class="text-button" @click="loadHeat()">重试热力图</button></p><div v-if="heat&&!heatError" class="dashboard-table"><table><thead><tr><th>学生</th><th v-for="kp in heat.knowledge_points" :key="kp">{{kp}}</th></tr></thead><tbody><tr v-for="s in heat.items" :key="s.student_id" :class="{'low-row':s.low_score}"><th><button class="text-button" @click="openStudent(s.student_id)">{{s.name}}</button><span v-if="s.low_score" class="tag">连续低分</span></th><td v-for="kp in heat.knowledge_points" :key="kp" :style="{background:s.cells[kp].score_rate==null?'transparent':`rgba(0,33,71,${.04+s.cells[kp].score_rate*.16})`}">{{percent(s.cells[kp].score_rate)}}</td></tr></tbody></table><p v-if="!heat.knowledge_points.length" class="muted">此来源尚无已覆盖知识点，可点击学生查看其他来源的学情。</p><div class="dashboard-pages"><button class="secondary" :disabled="heatPage===0||heatBusy" @click="heatPage--">上一页学生</button><span>共{{heat.total}}名学生</span><button class="secondary" :disabled="(heatPage+1)*20>=heat.total||heatBusy" @click="heatPage++">下一页学生</button></div></div></section>
      <section class="dashboard-section"><h2>重点关注学生</h2><p v-if="!panel.focus_students.length" class="muted">后续形成有效诊断或预警后，将在此列出关注依据。</p><div class="focus-students"><button class="secondary" v-for="s in panel.focus_students" :key="s.student_id" @click="openStudent(s.student_id)"><strong>{{s.name}}</strong><span>{{s.reasons.join('；')}}</span></button></div></section>
      <p class="small muted">生成时间 {{new Date(panel.meta.as_of).toLocaleString('zh-CN')}} · {{panel.meta.correctness}}</p><p v-if="Object.keys(panel.meta.quality).length" class="small muted">数据说明：<span v-for="(count,key) in panel.meta.quality" :key="key">{{qualityLabels[key]||'其他缺失证据'}} {{count}} 条；</span>；缺失或无效证据未被虚构补齐。</p>
    </template>
    <StudentInsightsDrawer v-if="studentId&&classId" :key="classId+':'+studentId" :api="api" :class-id="classId" :student-id="studentId" :source="source" @close="closeStudent"/>
  </section>
</template>
<style scoped>
.analytics-workbench{min-width:0}.dashboard-filters{display:flex;align-items:end;gap:16px;flex-wrap:wrap}.dashboard-filters label{min-width:160px}.dashboard-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin:22px 0}.dashboard-kpis article{background:#fff;padding:20px;border:1px solid #e5e7eb;border-radius:12px;display:grid;gap:6px}.dashboard-kpis strong{font-size:32px;color:#002147}.dashboard-kpis span{font-size:12px;color:#6b7280}.dashboard-section{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:22px;margin:18px 0;min-width:0}.dashboard-section h2{font-size:18px;margin:0 0 16px}.dashboard-charts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.dashboard-charts .dashboard-section{margin:0}.dashboard-table{max-width:100%;overflow:auto}.dashboard-table table{width:100%;border-collapse:collapse}.dashboard-table th,.dashboard-table td{padding:10px;text-align:left;border-bottom:1px solid #e5e7eb;white-space:nowrap}.dashboard-pages{display:flex;justify-content:space-between;gap:8px;margin-top:16px;align-items:center;flex-wrap:wrap}.low-students,.focus-students{display:flex;flex-wrap:wrap;gap:12px}.low-student{border-left:4px solid #b43c28!important;background:#faf8f5!important}.low-student span,.focus-students span{display:block;font-size:12px;margin-top:6px}.low-row th{border-left:3px solid #b43c28}.focus-students button{max-width:100%;text-align:left}.focus-students span{white-space:normal}@media(max-width:1000px){.dashboard-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.dashboard-charts{grid-template-columns:minmax(0,1fr)}}@media(max-width:600px){.dashboard-section{padding:14px}.dashboard-filters label{min-width:0;flex:1}.dashboard-kpis{gap:8px}.dashboard-kpis article{padding:12px}.dashboard-kpis strong{font-size:26px}}
</style>
