<script setup>
import {ref,onMounted,onBeforeUnmount} from 'vue'
const props=defineProps({api:Function,profile:Object,due:Number}),emit=defineEmits(['navigate'])
const data=ref(null),error=ref('');let alive=true
async function load(){error.value='';try{const result=await props.api('/student/home');if(alive)data.value=result}catch(e){if(alive)error.value=e.message}}
onMounted(load);onBeforeUnmount(()=>alive=false)
const links=[['我的考试','每一次练习，都看得见','/student/exams'],['自适应练习','从薄弱点开始，逐步进阶','/student/practice'],['错题复习','把不熟悉，变成熟悉','/student/wrong'],['学情报告','看看最近的进步','/student/report'],['AI助教','一起理清化学思路','/student/chat'],['个人设置','账号与家长绑定','/student/settings']]
</script>
<template>
<section class="student-home"><p class="student-kicker">MY CHEMISTRY JOURNEY</p><h1>你好，{{profile?.display_name||'同学'}} <span aria-hidden="true">✦</span></h1><p class="muted">不着急，一次弄懂一个知识点。</p>
 <p v-if="error" class="student-error" role="alert">{{error}} <button @click="load">重新加载首页</button></p>
 <div class="student-grid" v-if="data"><div class="student-stat"><small>最近考试</small><strong>{{data.latest_exam?.score??'—'}}</strong><small>{{data.latest_exam?'满分 '+data.latest_exam.max_score:'还没有正式成绩'}}</small></div><button class="student-stat" @click="emit('navigate','/student/review')"><small>待复习</small><strong>{{due??data.review.due}}</strong><small>道题，温故知新</small></button><div class="student-stat"><small>累计学习</small><strong>{{data.learning_days}}</strong><small>天 · 连续{{data.streak}}天</small></div></div>
 <p v-else-if="!error" role="status">正在整理你的学习足迹…</p>
 <section class="student-card" v-if="data?.latest_exam" style="margin-top:22px"><small class="muted">最近一次正式考试</small><h2>{{data.latest_exam.name}}</h2><p>{{new Date(data.latest_exam.taken_at).toLocaleDateString('zh-CN')}} · 第{{data.latest_exam.attempt_number}}次</p><button class="secondary" @click="emit('navigate','/student/exams/'+data.latest_exam.record_id)">查看答题记录与解析 →</button></section>
 <p class="muted small" v-if="data?.pending_count">{{data.pending_count}}道题正在等待教师复核，正式统计确认后更新。</p>
 <h2 style="margin-top:32px">今天，从这里开始</h2><div class="student-links"><button class="student-link" v-for="[label,description,path] in links" :key="path" @click="emit('navigate',path)"><span><strong>{{label}}</strong><small style="display:block;margin-top:6px;color:#6b7280">{{description}}</small></span><span aria-hidden="true">↗</span></button></div>
</section>
</template>

<style scoped>

.student-home>.student-grid{margin-top:14px}
.student-home>.student-links{margin-top:12px}
@media(min-width:1000px){.student-home>.student-links{grid-template-columns:repeat(3,minmax(0,1fr))}}

</style>
