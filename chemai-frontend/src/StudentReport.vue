<script setup>
import {ref,onMounted,onBeforeUnmount,computed} from 'vue'
import StudentPlans from './StudentPlans.vue'
import DiagnosisWorkbench from './DiagnosisWorkbench.vue'
const props=defineProps({api:Function,user:Object,route:Object}),emit=defineEmits(['navigate'])
const range=ref(props.route.query.get('range')||'7d'),source=ref(props.route.query.get('source')||''),data=ref(null),error=ref(''),trend=ref(null),trendError=ref('');let alive=true
const names={exam:'正式考试',adaptive:'自适应练习',review:'间隔复习',reinforcement:'错题强化',legacy_practice:'历史练习'}
const percent=n=>n==null?'暂无数据':Math.round(n*1000)/10+'%'
async function load(){error.value='';try{const value=await props.api('/student/report?range='+range.value+(source.value?'&source='+source.value:''));if(alive)data.value=value}catch(e){if(alive)error.value=e.message}}
async function loadTrend(){trendError.value='';try{const value=await props.api('/student/trend');if(alive)trend.value=value.items}catch(e){if(alive)trendError.value=e.message}}
function filter(){emit('navigate','/student/report?range='+range.value+(source.value?'&source='+source.value:''),true)}
const points=computed(()=>trend.value?.map((r,i)=>`${40+i*80},${155-140*Number(r.score)/Number(r.max_score||1)}`).join(' ')||'')
onMounted(()=>{load();loadTrend()});onBeforeUnmount(()=>alive=false)
</script>
<template>
<section class="student-report"><p class="student-kicker">YOUR PROGRESS, YOUR PACE</p><h1>看见自己的进步</h1><p class="muted">只和过去的自己比较。所有统计基于正式确认的学习记录。</p>
 <div class="student-toolbar"><button class="secondary" @click="emit('navigate','/student/report')">学习概览</button><button class="secondary" @click="emit('navigate','/student/report?view=plan')">我的学习计划</button><button class="secondary" @click="emit('navigate','/student/report?view=diagnosis')">考试诊断详情</button></div>
 <StudentPlans v-if="route.query.get('view')==='plan'" :api="api" :route="route" @navigate="(...args)=>emit('navigate',...args)" />
 <DiagnosisWorkbench v-else-if="route.query.get('view')==='diagnosis'" :api="api" :user="user" student-portal />
 <template v-else><div class="student-toolbar"><label>统计范围<select v-model="range" @change="filter"><option value="7d">最近7天</option><option value="30d">最近30天</option><option value="all">全部记录</option></select></label><label>学习来源<select v-model="source" @change="filter"><option value="">分别展示全部来源</option><option v-for="(name,key) in names" :key="key" :value="key">{{name}}</option></select></label></div>
 <p v-if="error" role="alert" class="student-error">{{error}} <button @click="load">重试报告</button></p><p v-else-if="!data" role="status">正在整理你的学习情况…</p>
 <template v-if="data"><div class="student-grid"><div class="student-stat"><small>正式完成练习</small><strong>{{data.completed_sessions}}</strong><small>份，按会话去重</small></div><div class="student-stat"><small>连续学习</small><strong>{{data.streak}}</strong><small>天 · 北京时间</small></div><div class="student-stat"><small>待教师复核</small><strong>{{data.pending_count}}</strong><small>题，尚不计分</small></div></div>
 <section class="student-card" style="margin-top:22px"><h2>每一份学习，都值得认真对待</h2><p v-if="!data.completed_sessions&&!trend?.length">你的进步从下一次练习开始。尚无足够历史时，我们不会生成虚假的对比。</p><div v-for="(metric,key) in data.by_source" :key="key" v-show="!source||source===key" class="source-row"><strong>{{names[key]}}</strong><span>完全答对 {{percent(metric.accuracy)}} · 得分率 {{percent(metric.score_rate)}} · {{metric.sample_count}}题 · {{metric.pending_count||0}}题待复核</span><small v-if="data.comparisons[key].change!=null">较上期同来源 {{data.comparisons[key].change>=0?'+':''}}{{Math.round(data.comparisons[key].change*1000)/10}}个百分点；任务难度和题量可能不同。</small></div></section>
 <section class="student-card"><h2>知识掌握热力图</h2><p class="muted small">浅色到深色表示从待巩固到较熟练；点击知识点可进入练习。少量题目不代表完整掌握。</p><p v-if="!data.mastery.length">暂时没有正式知识点证据。</p><div class="mastery-grid"><button v-for="kp in data.mastery" :key="kp.knowledge_point" :class="['mastery-cell',kp.accuracy>=.7?'high':kp.accuracy>=.4?'medium':'low']" @click="emit('navigate','/student/practice?kp='+encodeURIComponent(kp.knowledge_point))"><strong>{{kp.knowledge_point}}</strong><span>{{percent(kp.accuracy)}} · {{kp.sample_count}}题</span><small>{{new Date(kp.updated_at).toLocaleDateString('zh-CN')}}</small></button></div></section>
 <section class="student-card"><h2>最近5场考试进步曲线</h2><p class="muted small">每场取本人最新完整尝试，按实际考试时间，百分制得分率。</p><p v-if="trendError" role="alert" class="student-error">{{trendError}} <button @click="loadTrend">重试考试曲线</button></p><p v-else-if="!trend" role="status">正在读取考试曲线…</p><p v-else-if="!trend.length">暂无正式考试记录，之后可在这里回顾变化。</p><template v-else><svg viewBox="0 0 400 180" role="img" aria-label="最近五场考试得分率曲线" style="width:100%;max-height:220px"><line x1="30" y1="155" x2="380" y2="155" stroke="#e5e7eb"/><line x1="30" y1="15" x2="380" y2="15" stroke="#e5e7eb"/><text x="0" y="22" font-size="10">100%</text><text x="0" y="158" font-size="10">0%</text><polyline :points="points" fill="none" stroke="#0d7377" stroke-width="3"/><circle v-for="(exam,i) in trend" :key="exam.record_id" :cx="40+i*80" :cy="155-140*Number(exam.score)/Number(exam.max_score||1)" r="4" fill="#002147"/></svg><ol><li v-for="exam in trend" :key="exam.record_id"><button class="text-button" @click="emit('navigate','/student/exams/'+exam.record_id)">{{exam.name}} · {{new Date(exam.taken_at).toLocaleDateString('zh-CN')}} · {{percent(Number(exam.score)/Number(exam.max_score||1))}}</button></li></ol></template></section></template></template>
</section>
</template>
<style scoped>.source-row{display:grid;gap:6px;border-bottom:1px solid #eee;padding:10px 0}.source-row span,.source-row small{font-size:13px;color:#6b7280}.mastery-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}.mastery-cell{display:grid;gap:6px;border:0;border-radius:12px;padding:12px;text-align:left}.mastery-cell span,.mastery-cell small{font-size:12px}.mastery-cell.low{background:#faf1e7;color:#754c24}.mastery-cell.medium{background:#e0f2f1;color:#0d7377}.mastery-cell.high{background:#0d7377;color:white}
.student-report .mastery-cell{border-radius:8px}
@media(min-width:1000px){
 .student-report{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
 .student-report>*{grid-column:1/-1}
 .student-report>p,.student-report>h1,.student-report>.student-toolbar,.student-report>.student-card{margin:0!important}
 .student-report>.student-kicker{margin-bottom:-6px!important}
 .student-report>.student-card{grid-column:auto}
 .student-report>.student-card:last-child{grid-column:1/-1}
}

</style>
