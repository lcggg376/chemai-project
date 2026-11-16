<script setup>
import {ref,watch,onBeforeUnmount} from 'vue'
import {render} from './formula.js'
const props=defineProps({content:Object,api:Function,slot:{type:String,default:''},diagnosisRecordId:Number,showTableText:{type:Boolean,default:true},showSlotLabel:{type:Boolean,default:true}})
const images=ref([]),error=ref(''),loading=ref(false)
let generation=0
function release(){for(const i of images.value)if(i.url)URL.revokeObjectURL(i.url);images.value=[]}
watch(()=>[props.content,props.slot,props.diagnosisRecordId],async()=>{
 const current=++generation;release();error.value=''
 const blocks=(props.content?.blocks||[]).filter(b=>!props.slot||b.slot===props.slot)
 if(!blocks.length){loading.value=false;return}
 loading.value=true
 for(const block of blocks){
  if(!/^[a-f0-9]{32}$/.test(block.asset_id)){error.value='插图引用无效';continue}
  try{
   const query=props.diagnosisRecordId?'?diagnosis_record_id='+props.diagnosisRecordId:''
   const blob=await props.api('/question-assets/'+block.asset_id+query,{responseType:'blob'})
   if(current!==generation)return
   images.value.push({...block,url:URL.createObjectURL(blob)})
  }catch(e){if(current!==generation)return;error.value=e.message||'插图加载失败';if([401,403,404].includes(e.status)){release();break}}
 }
 if(current===generation)loading.value=false
},{immediate:true,deep:true})
onBeforeUnmount(()=>{generation++;release()})
</script>
<template>
 <div v-if="content?.blocks?.length" class="question-visuals">
  <p v-if="loading" role="status">正在加载试题插图…</p>
  <p v-if="error" class="error" role="alert">{{error}}，请重新打开题目重试。</p>
  <figure v-for="(image,i) in images" :key="image.asset_id+':'+i">
   <figcaption v-if="image.slot!=='content'&&showSlotLabel">选项 {{image.slot}}</figcaption>
   <img :src="image.url" :alt="image.caption||'试题原图区域'" style="max-width:100%;height:auto">
   <figcaption v-if="image.caption">{{image.caption}}</figcaption>
   <details v-if="image.table&&showTableText"><summary>查看表格文字版</summary><div style="overflow-x:auto"><table><tbody><tr v-for="(row,r) in image.table.rows" :key="r"><td v-for="(cell,c) in row" :key="c" v-html="render(cell)"></td></tr></tbody></table></div></details>
  </figure>
 </div>
</template>
