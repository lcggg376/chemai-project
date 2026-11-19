<script setup>
import {computed} from 'vue'
import {render} from './formula.js'
import QuestionVisuals from './QuestionVisuals.vue'
const props=defineProps({options:Array,content:Object,api:Function,diagnosisRecordId:Number})
const rows=computed(()=>{
 const values=(props.options||[]).map((option,index)=>({label:typeof option==='object'&&option?.label?String(option.label):String.fromCharCode(65+index),text:typeof option==='string'?option:option?.text||''}))
 // Some historical OCR choices have an image but no text field. Keep every
 // explicitly assigned choice; never infer an answer or merge its evidence.
 for(const block of props.content?.blocks||[]){
  if(/^[A-D]$/.test(block.slot)&&!values.some(option=>option.label===block.slot))values.push({label:block.slot,text:''})
 }
 return values.map(option=>{
  const visuals=(props.content?.blocks||[]).filter(block=>block.slot===option.label)
  return {...option,hasVisual:visuals.length>0,hasTable:visuals.some(block=>block.table?.rows?.length)}
 })
})
</script>
<template>
 <div v-if="rows.length" class="question-option-list reading-options" role="list" aria-label="题目选项">
  <div v-for="(option,index) in rows" :key="option.label+':'+index" class="question-option-row" :class="{'image-option':option.hasVisual&&!option.hasTable,'table-option':option.hasTable}" role="listitem" :data-option="option.label">
   <b class="question-option-label">{{option.label}}.</b>
   <div class="question-option-body"><div v-if="option.text" class="formula-text" v-html="render(option.text)"></div><QuestionVisuals :content="content" :api="api" :slot="option.label" :show-slot-label="false" :diagnosis-record-id="diagnosisRecordId"/></div>
  </div>
 </div>
</template>
<style scoped>
.question-option-list{display:flex;flex-wrap:wrap;align-items:flex-start;gap:12px 24px;margin:12px 0;min-width:0;width:100%}.question-option-row{display:flex;flex:0 1 auto;align-items:flex-start;gap:8px;min-width:0;max-width:100%}.question-option-row.image-option{flex-basis:180px;width:180px}.question-option-row.table-option{width:max-content}.question-option-label{flex:0 0 auto;font-weight:600;line-height:1.9}.question-option-body{flex:1;min-width:0;overflow-wrap:anywhere}.question-option-body>.formula-text{line-height:1.8}.question-option-body :deep(figure){margin:4px 0 8px}.question-option-body :deep(figure:last-child){margin-bottom:0}
</style>
