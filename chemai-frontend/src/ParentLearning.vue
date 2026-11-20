<script setup>
import {render} from './formula.js'
import {ref,onMounted,onBeforeUnmount} from 'vue'
import DashboardChart from './DashboardChart.vue'
const props=defineProps({api:Function,studentId:Number,mode:String,week:String}),emit=defineEmits(['navigate','updated'])
const data=ref(null),weekly=ref(null),week=ref(props.week||''),weeks=ref([]),loading=ref(true),error=ref(''),busy=ref(false)
const labels={exam:'正式考试',adaptive:'自适应练习',review:'间隔复习',reinforcement:'错题强化',legacy_practice:'历史练习'}
const percent=n=>n==null?'暂无记录':(n*100).toFixed(1)+'%'
let alive=true,timer,generation=0,key=crypto.randomUUID()
async function loadWeekly(){const v=++generation;error.value='';try{const result=await props.api('/parent/children/'+props.studentId+'/weekly-reports/'+week.value);if(alive&&v===generation)weekly.value=result}catch(e){if(alive&&v===generation)error.value=e.message}}
async function load(){loading.value=true;error.value='';try{const root='/parent/children/'+props.studentId;const result=await props.api(root+'/overview');if(!alive)return;data.value=result
 if(props.mode==='report'){const list=await props.api(root+'/weekly-reports');if(!alive)return;weeks.value=list.items;week.value=props.week||list.default_week_start;await loadWeekly()}}
 catch(e){if(alive)error.value=e.message}finally{if(alive)loading.value=false}}
async function generate(retry=false){if(busy.value)return;busy.value=true;error.value='';try{await props.api('/parent/children/'+props.studentId+'/weekly-reports/'+week.value+(retry?'/retry':'/generate'),{method:'POST',body:{request_key:key}});key=crypto.randomUUID();if(alive){await loadWeekly();emit('updated')}}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
function choose(){weekly.value=null;key=crypto.randomUUID();emit('navigate','/parent/report?child_id='+props.studentId+'&week_start='+week.value)}
onMounted(()=>{load();timer=setInterval(()=>{if(['queued','running'].includes(weekly.value?.state))loadWeekly()},3000)})
onBeforeUnmount(()=>{alive=false;++generation;clearInterval(timer)})
</script>
<template><section class="parent-learning" :class="{'parent-learning-report':mode==='report'}"><p v-if="loading" role="status">正在整理正式学习记录…</p><p v-if="error" role="alert" class="error">{{error}} <button class="secondary" @click="load">重试</button></p><template v-if="data&&!loading">
<template v-if="mode==='overview'"><h1>看看最近的学习</h1><div class="parent-stats"><article><small>最近正式考试</small><strong>{{data.latest_exam?data.latest_exam.score+' / '+data.latest_exam.max_score:'暂无成绩'}}</strong><span>{{data.latest_exam?.name||'完整考试确认后会显示在这里'}}</span></article><article><small>本周平台活跃时长</small><strong>{{data.active_minutes==null?'暂无记录':data.active_minutes+' 分钟'}}</strong><span>只计前台有交互时段，非全部学习时长</span></article><article><small>本周练习题量</small><strong>{{data.practice_count}} <em>题</em></strong><span>正式练习、复习与强化，考试单列</span></article><article><small>连续学习天数</small><strong>{{data.streak}} <em>天</em></strong><span>累计 {{data.total_learning_days}} 天 · {{data.total_practice_count}} 题</span></article></div>
<article class="parent-card"><h2>接下来可以多练练</h2><p v-if="!data.weak_points.length">{{data.mastery.length?'当前正式样本均为满分作答，可以继续巩固已有知识。':'请先积累正式学习记录，再一起看需要巩固的知识。'}}</p><div v-for="kp in data.weak_points" :key="kp.knowledge_point" class="parent-kp"><span>{{kp.knowledge_point}}</span><b>{{percent(kp.score_rate)}}</b><progress :value="kp.score_rate||0" max="1" :aria-label="kp.knowledge_point+'正式得分率'"></progress><small>{{kp.sample_count}}题正式样本 · 得分率</small></div><button class="secondary" @click="emit('navigate','/parent/report?child_id='+studentId)">查看学习报告</button></article>
<article class="parent-card"><h2>本周学习动态</h2><ol class="parent-timeline"><li v-for="day in data.timeline" :key="day.day"><time>{{day.day.slice(5)}}</time><span v-if="day.has_record"><template v-for="(m,k) in day.by_source" :key="k"><span v-if="m.sample_count">{{labels[k]}} {{m.sample_count}}题　</span></template></span><span v-else class="muted">暂无平台学习记录</span></li></ol></article></template>
<template v-else><p class="parent-eyebrow">看见证据，理解变化</p><h1>学习报告</h1><article class="parent-card"><h2>完整周学习总结</h2><form class="parent-week" @submit.prevent="choose"><label>周一日期<input v-model="week" type="date" required :list="'weeks-'+studentId"></label><datalist :id="'weeks-'+studentId"><option v-for="w in weeks" :key="w.week_start" :value="w.week_start" /></datalist><button class="secondary">查看这一周</button></form><p class="muted small">北京时间每周一 08:00 生成上一完整周；当前周仅在概览显示进度。</p>
<template v-if="weekly"><p v-if="weekly.stale" class="parent-note">正式依据已变化，旧版本仅供参考，系统正在更新。</p><p v-if="['queued','running'].includes(weekly.state)" role="status">{{weekly.state==='queued'?'已排队，正在等待生成':'正在生成 AI 解读…'}} 统计内容仍可查看。</p><template v-if="weekly.published||weekly.candidate"><div class="parent-week-facts"><p v-for="(m,k) in (weekly.published||weekly.candidate).facts.by_source" :key="k">{{labels[k]}}：{{m.sample_count}}题 · 满分正确率 {{percent(m.accuracy)}} · 得分率 {{percent(m.score_rate)}}</p></div><template v-if="weekly.published?.interpretation"><h3>AI 家长版解读</h3><p><span v-html="render(weekly.published.interpretation.summary)"></span></p><p><span v-html="render(weekly.published.interpretation.detail)"></span></p><p>{{weekly.published.interpretation.advice}}</p><p v-if="weekly.published.facts.no_data" class="muted small">这只表示平台暂无正式记录，可以和孩子聊聊近期学习。</p></template><p v-else-if="['failed','interrupted','superseded'].includes(weekly.state)" role="status">{{weekly.candidate?.error||weekly.published?.error||'解读暂不可用，正式统计仍可阅读。'}}</p><small class="muted">版本 {{(weekly.published||weekly.candidate).revision}} · 统计截止 {{new Date((weekly.published||weekly.candidate).facts.snapshot_as_of).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}}</small></template><p v-else>这一周还未生成周报，点击下方按钮生成完整周总结。</p><button v-if="!['queued','running'].includes(weekly.state)" class="parent-ai" :disabled="busy" @click="generate(weekly.state!=='not_generated')">{{busy?'提交中…':weekly.state==='not_generated'?'生成周报与 AI 解读':['failed','interrupted','superseded'].includes(weekly.state)?'重试 AI 解读':'重新生成 AI 解读'}}</button></template></article>
<article class="parent-card"><h2>当前知识掌握</h2><p class="muted small">基于正式作答的得分率，{{data.comparison_notice}}。</p><p v-if="!data.mastery.length">请先积累正式作答，再查看知识表现。</p><div v-for="kp in data.mastery" :key="kp.knowledge_point" class="parent-kp"><span>{{kp.knowledge_point}}</span><b>{{percent(kp.score_rate)}}</b><progress :value="kp.score_rate||0" max="1" :aria-label="kp.knowledge_point+'得分率'"></progress><small>{{kp.sample_count}}题 · 正式样本</small></div></article><article class="parent-card"><h2>最近五场考试</h2><DashboardChart type="line" :labels="data.trend.map(t=>t.name)" :values="data.trend.map(t=>(t.score_rate||0)*100)" title="考试得分率" /></article></template>
<article class="parent-card"><h2>{{mode==='report'?'学习特点与家庭支持':'按来源了解本周表现'}}</h2><template v-if="mode==='report'"><p v-if="!data.traits.length">现有诊断证据尚不足，可以先从一次轻松的学习交流开始。</p><p v-for="t in data.traits" :key="t.name">{{t.name}}方面可以一起留意（诊断依据占比 {{percent(t.weight)}}）。</p><p>可以问问孩子最近最想弄懂的一个问题，再一起安排一次短练习。建议与实际效果需要结合后续记录判断。</p></template><template v-else><p v-for="(m,k) in data.by_source" :key="k">{{labels[k]}} · {{m.sample_count}}题 · 满分正确率 {{percent(m.accuracy)}}<small v-if="m.pending_count"> · {{m.pending_count}}题待确认，不计入统计</small></p></template></article></template></section></template>

<style scoped>

.parent-learning>.parent-card{overflow-wrap:anywhere}
@media(min-width:1000px){
 .parent-learning{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 14px;align-items:start}
 .parent-learning>p,.parent-learning>h1,.parent-learning>.parent-stats{grid-column:1/-1;margin:0}
 .parent-learning>.parent-eyebrow{margin-bottom:-6px}
 .parent-learning>.parent-card{margin:0}
 .parent-learning>.parent-card:last-child,.parent-learning-report>.parent-card:first-of-type{grid-column:1/-1}
 .parent-learning-report>.parent-card:first-of-type>p{max-width:90ch}
}

</style>
