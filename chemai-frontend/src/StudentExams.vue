<script setup>
import QuestionVisuals from './QuestionVisuals.vue'
import {ref,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {render} from './formula.js'
const props=defineProps({api:Function,route:Object}),emit=defineEmits(['navigate'])
const data=ref(null),error=ref('');let alive=true
const page=Number(props.route.query.get('page')||1)
async function load(){error.value='';try{const value=await props.api(props.route.id?'/student/exams/'+props.route.id:'/student/exams?offset='+((page-1)*10)+'&limit=10');if(alive){data.value=value;if(!props.route.id&&props.route.query.get('record_id'))await nextTick(()=>document.getElementById('student-exam-'+props.route.query.get('record_id'))?.scrollIntoView({block:'center'}))}}catch(e){if(alive)error.value=e.message}}
onMounted(load);onBeforeUnmount(()=>alive=false)
function openExam(exam){window.history.replaceState({...window.history.state},'','/student/exams?page='+page+'&record_id='+exam.record_id);emit('navigate','/student/exams/'+exam.record_id+'?page='+page)}
const optionText=x=>typeof x==='string'?x:x.text
</script>
<template>
<section><p class="student-kicker">LOOK BACK, MOVE FORWARD</p><h1>{{route.id?data?.name||'答题详情':'每一次努力，都有迹可循'}}</h1>
 <p v-if="error" role="alert" class="student-error">{{error}} <button @click="load">重试考试记录</button></p><p v-else-if="!data" role="status">正在读取你的考试记录…</p>
 <template v-else-if="route.id"><section class="student-card"><p>{{new Date(data.taken_at).toLocaleString('zh-CN')}} · 第{{data.attempt_number}}次</p><h2>{{data.state==='confirmed'?data.score+' / '+data.max_score+' 分':'正在处理，正式答案尚未开放'}}</h2><p class="muted small">依据考试冻结版本展示，后续题库修改不影响本次记录。</p></section>
 <article v-for="(item,index) in data.items" :key="item.item_id" class="student-card"><div class="student-toolbar"><h2>第{{index+1}}题</h2><span class="tag">{{item.score}} / {{item.max_score}} 分 · {{item.correct?'完全答对':'继续巩固'}}</span></div><div class="formula-text" v-html="render(item.question.content)"></div><QuestionVisuals :content="item.question.visual_content" :api="api"/><p v-for="(option,i) in item.question.options||[]" :key="i">{{'ABCD'[i]}}. <span v-html="render(optionText(option))"></span></p><p><strong>你的答案：</strong><span v-html="render(item.answer)"></span></p><p><strong>标准答案：</strong><span v-html="render(item.question.answer)"></span></p><details><summary>查看解析</summary><div class="formula-text" v-html="render(item.question.analysis||'本题暂未提供解析')"></div></details><p class="muted small">{{item.question.knowledge_points?.join(' · ')}}</p></article>
 <button class="secondary" @click="emit('navigate','/student/exams?page='+page+'&record_id='+route.id)">返回考试列表</button></template>
 <template v-else><p v-if="!data.items.length" class="student-card">还没有考试记录。老师确认考试成绩后，这里就会出现你的学习足迹。</p><button v-for="exam in data.items" :key="exam.record_id" :id="'student-exam-'+exam.record_id" :style="Number(route.query.get('record_id'))===exam.record_id?{borderColor:'#0d7377'}:undefined" class="student-link" style="width:100%;margin-bottom:12px" @click="openExam(exam)"><span><strong>{{exam.name}}</strong><small style="display:block;margin-top:7px">{{new Date(exam.taken_at).toLocaleDateString('zh-CN')}} · 第{{exam.attempt_number}}次</small></span><span>{{exam.state==='confirmed'?exam.score+' / '+exam.max_score:'待正式确认'}} →</span></button><div class="student-toolbar"><button class="secondary" :disabled="page===1" @click="emit('navigate','/student/exams?page='+(page-1))">上一页</button><span>第{{page}}页 · 共{{data.total}}次考试</span><button class="secondary" :disabled="page*10>=data.total" @click="emit('navigate','/student/exams?page='+(page+1))">下一页</button></div></template>
</section>
</template>
