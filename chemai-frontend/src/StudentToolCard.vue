<script setup>
import {render} from './formula.js'
defineProps({card:Object})
const emit=defineEmits(['navigate'])
function allowed(path){return /^\/student\/(practice(?:\/sessions\/[1-9][0-9]*)?|review|wrong(?:\/training\/[1-9][0-9]*)?)(?:\?[^#]*)?$/.test(path||'')}
function sourceURL(value){try{const u=new URL(value);return u.protocol==='https:'&&!u.username&&!u.password}catch{return false}}
</script>
<template><section class="student-card agent-tool" :aria-label="card.title||card.name">
 <strong>{{card.title||card.name}}</strong><small v-if="card.state==='started'"> · 正在查询…</small>
 <small v-else-if="card.state==='interrupted'"> · 未完成</small>
 <p v-if="card.guidance&&!card.result?.canonical_text">{{card.guidance}}</p>
 <p v-if="card.result?.tutoring_id" class="muted">第{{card.result.step}}步 · {{card.result.title}} · {{card.result.completed?'已完成自检':'等待你的思路'}}</p>
 <p v-if="card.result?.summary_id" class="muted">辅导总结 · {{card.result.truncated?'已标注节选范围':'来源可核对'}}</p>
 <small v-if="card.result?.summary_id">依据{{card.result.source_range?.ids?.length||0}}条已完成内容</small>
 <small v-if="card.result?.diagnoses">正式诊断记忆 {{card.result.diagnoses.length}} 条；当前活动计划：{{card.result.active_plan?.title||'暂无有权记录'}}</small>
 <p v-if="card.result?.informal" class="muted">学习反馈 · 不计入正式成绩</p>
 <p v-if="card.result?.teaching_simulation" class="muted">AI教学模拟 · 非真实测量；危险实验不建议家庭复现。</p>
 <p v-if="card.result?.error_location">需要再看：<span v-html="render(card.result.error_location)"></span></p>
 <p v-if="card.result?.next_hint"><span v-html="render(card.result.next_hint)"></span></p>
 <article v-for="(row,i) in card.result?.items||[]" :key="row.source||row.id||i" class="agent-result">
  <strong v-if="row.title||row.knowledge_point">{{row.title||row.knowledge_point}}</strong>
  <div v-if="row.question?.content||row.text" class="formula-text" v-html="render(row.question?.content||row.text)"></div>
  <p v-if="row.reason"><span v-html="render(row.reason)"></span></p>
  <p v-if="row.sample_count!==undefined">依据{{row.sample_count}}条正式记录 · 得分率{{row.score_rate==null?'暂无':Math.round(row.score_rate*100)+'%'}}</p>
  <small v-if="row.source">来源：{{row.source}} {{row.version||''}}</small>
  <button v-if="allowed(row.path)" class="secondary" @click="emit('navigate',row.path)">{{row.label||'前往学习页面'}}</button>
 </article>
 <p v-if="card.result?.items?.length===0" class="muted">暂无可用结果，可以补充条件后再问。</p>
 <ul v-if="card.result?.sources"><li v-for="source in card.result.sources.items" :key="source.url"><a v-if="sourceURL(source.url)" :href="source.url" target="_blank" rel="noopener noreferrer">{{source.title}}</a><p><span v-html="render(source.snippet)"></span></p></li></ul>
 <small v-if="card.result?.sources">检索于{{card.result.sources.retrieved_at}}</small>
 <p v-if="typeof card.result?.source==='string'" class="muted small">{{card.result.source}}</p>
 <p v-if="card.result?.updated_at" class="muted small">更新于{{card.result.updated_at}}</p>
</section></template>
<style scoped>.agent-result{padding:12px 0;border-top:1px solid #dbe6e5}.agent-result small{display:block}.agent-tool{overflow-wrap:anywhere}.agent-result button{margin-top:8px}</style>
