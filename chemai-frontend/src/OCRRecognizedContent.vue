<script setup>
import {computed,ref,watch} from 'vue'
import {render} from './formula.js'
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import {buildOCRPageReview} from './ocrReview.js'
const props=defineProps({page:Object,sheets:Array,api:Function})
const review=computed(()=>buildOCRPageReview(props.page,props.sheets))
const selected=ref(0)
watch(()=>props.page?.page_id,()=>selected.value=0)
const question=computed(()=>review.value.questions[selected.value]||review.value.questions[0])
const pdfChecks=computed(()=>{
 const doc=props.page?.content_document
 const blocks=new Map((doc?.blocks||[]).map(block=>[block.id,block]))
 return (doc?.pdf_text_checks||[]).map(check=>({...check,source:blocks.get(check.block_id)?.source}))
})
const conflicts=computed(()=>pdfChecks.value.filter(check=>check.status==='needs_review').length)
</script>
<template>
 <div class="recognized-content">
  <details v-if="pdfChecks.length" class="question-reference pdf-text-checks" :open="conflicts>0">
   <summary>PDF 原文校核 · {{pdfChecks.length}} 处<span v-if="conflicts">，{{conflicts}} 处待核对</span></summary>
   <p v-for="check in pdfChecks" :key="check.block_id">
    <b>{{check.status==='adopted'?'已采用 PDF 原文':'两种来源有差异，请对照原页'}}</b>
    <span>OCR 文字　{{check.source}}</span>
    <span>PDF 原文　{{check.native_text}}</span>
    <small class="muted">原页位置 · 距左 {{Math.round(check.location.left)}}，距顶部 {{Math.round(check.location.top)}} 像素</small>
   </p>
  </details>
  <section v-if="review.linkedAnswers.length" class="recognized-answers">
   <h3>学生作答与批改依据</h3>
   <article v-for="item in review.linkedAnswers" :key="item.id" class="answer-row">
    <div class="answer-heading"><b>第{{item.label}}题 · {{item.studentName}}</b><span>{{item.confirmed?'已确认':'待核对'}}</span></div>
    <div class="answer-pair"><div><small>学生作答</small><div class="formula-text" v-html="render(item.studentAnswer||(item.blankConfirmed?'教师已确认空白':'未识别到作答，需核对原页'))"></div></div><div><small>试卷标准答案</small><div class="formula-text" v-html="render(item.question.standardAnswer||'尚未配置')"></div></div></div>
    <p v-if="item.sourceScope==='sheet'" class="muted small">此作答属于当前学生页组，具体来源页尚未确定。</p>
    <details class="question-reference"><summary>查看题干与选项</summary><div class="formula-text" v-html="render(item.question.content)"></div><QuestionVisuals :content="item.question.visual_content" :api="api" slot="content"/><QuestionOptions :options="item.question.options" :content="item.question.visual_content" :api="api"/><p v-if="!item.question.options.length&&item.question.optionsText" class="formula-text" v-html="render(item.question.optionsText)"></p></details>
   </article>
  </section>
  <section v-if="review.unverifiedAnswers.length&&!review.linkedAnswers.length" class="recognized-answers">
   <h3>识别到的学生作答 <small>待核对</small></h3><p class="muted small">请对照原页确认，再关联学生与试卷进行批改。</p>
   <div v-for="item in review.unverifiedAnswers" :key="item.id" class="unverified-answer"><b>第{{item.label}}题</b><span class="formula-text" v-html="render(item.studentAnswer||'未提取到内容，不能直接判为空白')"></span></div>
  </section>
  <section v-if="question" class="recognized-questions">
   <div class="recognized-heading"><h3>识别到的试卷题目</h3><span class="muted small">{{review.questions.length}}题 · 待核对</span></div>
   <div class="recognized-picker" aria-label="查看识别题目"><button v-for="(item,i) in review.questions" :key="item.id" type="button" :aria-pressed="selected===i" @click="selected=i">第{{item.label}}题</button></div>
   <div class="question-part"><small>题干</small><div class="formula-text" v-html="render(question.content||'未提取到题干')"></div><QuestionVisuals :content="question.visual_content" :api="api" slot="content"/></div>
   <div v-if="question.options.length||question.optionsText" class="question-part"><small>选项</small><QuestionOptions :options="question.options" :content="question.visual_content" :api="api"/><p v-if="!question.options.length" class="formula-text" v-html="render(question.optionsText)"></p></div>
   <div class="question-part reference-answer"><small>原卷标准答案 · 待核对</small><div class="formula-text" v-html="render(question.standardAnswer||'原识别结果未提供')"></div></div>
   <details v-if="question.analysis" class="question-reference"><summary>识别到的解析</summary><div class="formula-text" v-html="render(question.analysis)"></div></details>
  </section>
 </div>
</template>
<style scoped>
.pdf-text-checks p{margin:10px 0;overflow-wrap:anywhere}.pdf-text-checks p b,.pdf-text-checks p span,.pdf-text-checks p small{display:block}
.recognized-content{font-size:14px;line-height:1.8;min-width:0}.recognized-content h3{font-size:15px;margin:0}.recognized-heading,.answer-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}.recognized-picker{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 18px}.recognized-picker button{padding:6px 12px;background:#fff;border:1px solid #0021471c;border-radius:5px;color:#002147;font-size:13px}.recognized-picker button[aria-pressed=true]{background:#002147;color:#fff}.question-part{margin:16px 0}.question-part>small,.answer-pair small{display:block;color:#6b7280;font-size:12px;margin-bottom:5px}.recognized-option{display:flex;gap:10px;margin:10px 0;align-items:baseline}.recognized-option>div{min-width:0}.recognized-option b{font-weight:500;color:#0d7377}.formula-text{white-space:pre-wrap;overflow-wrap:anywhere}.reference-answer{padding:12px 14px;background:#faf8f5;border-radius:6px}.question-reference{border-top:1px solid #00214712;padding-top:10px;margin-top:12px}.question-reference summary{cursor:pointer;color:#6b7280;font-size:12px;margin-bottom:8px}.answer-row{padding:14px 0;border-bottom:1px solid #00214712}.answer-heading span,.recognized-answers h3 small{font-size:12px;color:#6b7280;font-weight:400}.answer-pair{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:12px}.unverified-answer{display:grid;grid-template-columns:70px minmax(0,1fr);gap:12px;padding:10px 0;border-bottom:1px solid #00214712}.recognized-answers+.recognized-questions{margin-top:20px;padding-top:16px;border-top:1px solid #0021471c}@media(max-width:600px){.answer-pair{grid-template-columns:1fr}}
</style>
