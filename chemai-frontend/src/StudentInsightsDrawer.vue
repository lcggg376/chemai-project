<script setup>
import {ref,watch,onBeforeUnmount} from 'vue'
import {dialogFocus as vDialogFocus} from './dialogFocus.js'
import DashboardChart from './DashboardChart.vue'
const props=defineProps({api:Function,classId:[Number,String],studentId:[Number,String],source:{default:'exam'}})
const emit=defineEmits(['close'])
const data=ref(null),error=ref(''),busy=ref(false),activities=ref([]),cursor=ref(null),activityError=ref(''),activityBusy=ref(false)
const sources={exam:'考试',adaptive:'自适应练习',review:'间隔复习',reinforcement:'错题强化',legacy_practice:'历史练习'}
const reasons={concept:'概念',calculation:'计算',reading:'审题',forgetting:'遗忘'}
const states={confirmed:'已正式确认',completed:'已完成',active:'进行中',awaiting_review:'待复核',ended_empty:'未完成',incomplete:'未完成',mastered:'已标记掌握'}
const percent=v=>v==null?'未覆盖':(v*100).toFixed(1)+'%'
const time=v=>v?new Date(v).toLocaleString('zh-CN',{hour12:false}):'尚未作答'
let version=0,activityVersion=0,alive=true
const path=()=>`/dashboard/class/${props.classId}/student/${props.studentId}`
async function load(){
  const current=++version;++activityVersion;activityBusy.value=false;data.value=null;activities.value=[];cursor.value=null;error.value='';activityError.value='';busy.value=true
  try{const result=await props.api(path()+'?source='+props.source);if(current!==version||!alive)return;data.value=result;await loadActivities(false,current)}
  catch(e){if(current===version&&alive)error.value=e.message}
  finally{if(current===version&&alive)busy.value=false}
}
async function loadActivities(more=false,current=version){
  if(activityBusy.value)return
  const request=++activityVersion
  activityBusy.value=true;activityError.value=''
  try{const result=await props.api(path()+'/activities'+(more&&cursor.value?'?cursor='+encodeURIComponent(cursor.value):''));if(current!==version||!alive)return;activities.value=more?[...activities.value,...result.items]:result.items;cursor.value=result.next_cursor}
  catch(e){if(current===version&&alive){activityError.value=e.message;if([403,404].includes(e.status)){data.value=null;activities.value=[];error.value=e.message}}}
  finally{if(request===activityVersion)activityBusy.value=false}
}
watch(()=>[props.classId,props.studentId,props.source],load,{immediate:true})
onBeforeUnmount(()=>{alive=false;++version})
</script>
<template>
  <div class="insights-backdrop" @click.self="emit('close')" @keydown.esc.stop="emit('close')"><section v-dialog-focus class="insights-drawer" role="dialog" aria-modal="true" aria-labelledby="insights-title">
    <header><div><h2 id="insights-title">{{data?.name||'学生详细学情'}}</h2><p v-if="data" class="muted">学号 {{data.student_number}} · 当前教师可见数据</p></div><button class="secondary" @click="emit('close')" aria-label="关闭学生详情">关闭</button></header>
    <p v-if="busy" role="status">正在读取学生学情…</p><p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="load">重试详情</button></p>
    <template v-if="data">
      <p v-if="data.low_score" class="low-score-note"><strong>连续两场低于60%，建议关注</strong><span v-for="exam in data.low_score_exams" :key="exam.key">{{exam.title}} {{percent(exam.score_rate)}} </span></p>
      <p>最近作答：{{time(data.last_answer_at)}} · 待复核 {{data.pending_count}} 题</p>
      <h3>各来源学习结果</h3><div class="insights-table"><table><thead><tr><th>来源</th><th>正式题量</th><th>完全答对率</th><th>得分率</th></tr></thead><tbody><tr v-for="(label,key) in sources" :key="key"><th>{{label}}</th><td>{{data.sources[key]?.sample_count||0}}</td><td>{{percent(data.sources[key]?.accuracy)}}</td><td>{{percent(data.sources[key]?.score_rate)}}</td></tr></tbody></table></div>
      <p class="muted small">满分计为完全答对；部分得分计入得分率。待复核与手动掌握不增加正式正确题量。</p>
      <h3>最近5场考试</h3><p v-if="data.trend.length<2" class="muted">考试不足两场，暂不能判断变化趋势。</p><DashboardChart type="line" title="学生考试成绩" :labels="data.trend.map(r=>r.name)" :values="data.trend.map(r=>r.percent_score)"/><p class="small muted">{{data.meta.trend_note}}</p>
      <h3>障碍诊断</h3><template v-if="data.diagnosis"><p class="small muted">{{data.diagnosis.origin==='teacher'?'本教师当前覆盖':'有效逐题诊断'}} · {{data.diagnosis.sample_count??'人工'}} 样本</p><p v-for="(label,key) in reasons" :key="key">{{label}}：{{percent(data.diagnosis.values[key])}}</p></template><p v-else class="muted">请先积累有效诊断证据，再查看障碍构成。</p>
      <div v-if="data.legacy_profile"><h4>旧版三维画像（来源不详，单独展示）</h4><p v-for="(v,key) in data.legacy_profile" :key="key">{{{concept:'概念',reading:'审题',expression:'表达'}[key]||key}}：{{percent(v)}}</p></div>
      <h3>{{sources[source]}}薄弱知识点</h3><p v-if="!data.knowledge_points.length" class="muted">请先完成此来源的正式作答，再查看知识点。</p><ul><li v-for="kp in [...data.knowledge_points].sort((a,b)=>b.error_rate-a.error_rate)" :key="kp.knowledge_point">{{kp.knowledge_point}}：错{{kp.error_count}}／共{{kp.sample_count}}题，错题率{{percent(kp.error_rate)}}，得分率{{percent(kp.score_rate)}}</li></ul>
      <h3>近期活动</h3><p v-if="activityError" class="error" role="alert">{{activityError}} <button class="text-button" @click="loadActivities(false)">重试活动</button></p><p v-if="!activities.length&&!activityError" class="muted">请先完成考试或练习，再查看学习活动。</p><ol class="activity-list"><li v-for="activity in activities" :key="activity.key"><time>{{time(activity.time)}}</time><strong>{{activity.title}}</strong><span>{{states[activity.state]||activity.state}} · 正式{{activity.sample_count}}题</span></li></ol><button v-if="cursor" class="secondary" :disabled="activityBusy" @click="loadActivities(true)">加载更多活动</button>
    </template>
  </section></div>
</template>
<style scoped>
.insights-backdrop{position:fixed;inset:0;background:#00214755;z-index:60;display:flex;justify-content:flex-end}.insights-drawer{background:#fff;width:min(600px,100%);padding:18px;overflow-y:auto;box-shadow:-8px 0 30px #00214722}.insights-drawer header{display:flex;align-items:flex-start;justify-content:space-between;gap:16px}.insights-drawer h3{margin-top:18px}.insights-table{overflow:auto}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:9px;border-bottom:1px solid #e5e7eb}.low-score-note{border-left:4px solid #b43c28;padding:12px;background:#faf8f5}.low-score-note span{display:block;margin-top:6px}.activity-list{padding-left:20px}.activity-list li{padding:10px 0}.activity-list time,.activity-list span{display:block;color:#6b7280;font-size:12px}
</style>
