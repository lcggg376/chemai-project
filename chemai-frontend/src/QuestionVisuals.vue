<script setup>
import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {render} from './formula.js'
defineOptions({inheritAttrs:false})
const props=defineProps({content:Object,api:Function,slot:{type:String,default:''},diagnosisRecordId:Number,showTableText:{type:Boolean,default:true},showSlotLabel:{type:Boolean,default:true},stem:String,stemClass:{type:String,default:'formula-text'},inlineIllustrations:{type:Boolean,default:true}})
const images=ref([]),error=ref(''),loading=ref(false)
const blocks=computed(()=>(props.content?.blocks||[]).filter(b=>!props.slot||b.slot===props.slot))
const presentation=computed(()=>{
 const figures=images.value.map((image,index)=>({image,key:`figure:${image.asset_id}:${index}`}))
 if(!props.stem||props.slot!=='content'||!props.inlineIllustrations)return {inline:false,parts:figures}
 const lines=props.stem.split(/\r?\n/), positions=new Map(), trailing=[]
 for(const figure of figures){
  const line=figure.image.after_line
  if(!Number.isInteger(line)||line< -1||line>=lines.length){trailing.push(figure);continue}
  if(!positions.has(line))positions.set(line,[])
  positions.get(line).push(figure)
 }
 if(!positions.size)return {inline:false,parts:figures}
 const parts=[]
 let from=0
 for(const line of [...positions.keys()].sort((a,b)=>a-b)){
  if(from<=line)parts.push({text:lines.slice(from,line+1).join('\n'),key:`text:${from}`})
  parts.push(...positions.get(line))
  from=line+1
 }
 if(from<lines.length)parts.push({text:lines.slice(from).join('\n'),key:`text:${from}`})
 return {inline:true,parts:parts.concat(trailing)}
})
let generation=0
function release(){for(const i of images.value)if(i.url)URL.revokeObjectURL(i.url);images.value=[]}
function hasTable(image){return props.showTableText&&Array.isArray(image.table?.rows)&&image.table.rows.length>0}
async function load(){
 const current=++generation;release();error.value=''
 if(!blocks.value.length){loading.value=false;return}
 // Tables are saved question evidence, independent of the image request.
 // Keep them readable on a transient image failure; permission failures clear both.
 images.value=blocks.value.map(block=>({...block,url:null}))
 loading.value=true
 for(const block of images.value){
  if(!/^[a-f0-9]{32}$/.test(block.asset_id)){error.value='插图引用无效';continue}
  try{
   const query=props.diagnosisRecordId?'?diagnosis_record_id='+props.diagnosisRecordId:''
   const blob=await props.api('/question-assets/'+block.asset_id+query,{responseType:'blob'})
   if(current!==generation)return
   block.url=URL.createObjectURL(blob)
  }catch(e){if(current!==generation)return;error.value=e.message||'插图加载失败';if([401,403,404].includes(e.status)){release();break}}
 }
 if(current===generation)loading.value=false
}
watch(()=>[props.content,props.slot,props.diagnosisRecordId],load,{immediate:true,deep:true})
onBeforeUnmount(()=>{generation++;release()})
</script>
<template>
 <div v-if="stem!==undefined&&!presentation.inline" :class="stemClass" v-html="render(stem)"></div>
 <div v-if="blocks.length" class="question-visuals" :class="{'option-visuals':slot&&slot!=='content'}">
  <p v-if="loading" role="status">正在加载试题插图…</p>
  <p v-if="error" class="error" role="alert">{{error}} <button type="button" class="text-button" :disabled="loading" @click="load">重试图片</button></p>
  <template v-for="{image,text,key} in presentation.parts" :key="key">
   <div v-if="!image" :class="stemClass" v-html="render(text)"></div>
   <figure v-else>
    <figcaption v-if="image.slot!=='content'&&showSlotLabel">选项 {{image.slot}}</figcaption>
    <template v-if="hasTable(image)">
     <div class="visual-table-scroll" tabindex="0" role="region" :aria-label="image.slot==='content'?'题干表格，可横向滚动':'选项 '+image.slot+' 表格，可横向滚动'"><table><tbody><tr v-for="(row,r) in image.table.rows" :key="r"><td v-for="(cell,c) in row" :key="c" v-html="render(cell)"></td></tr></tbody></table></div>
     <details v-if="image.url" class="original-table"><summary>查看原表图片，核对识别结果</summary><a class="visual-image-link" :href="image.url" target="_blank" rel="noopener" aria-label="查看原表完整图片" title="点击查看原图"><img :src="image.url" :alt="image.caption||'原始表格区域'"></a></details>
    </template>
    <a v-else-if="image.url" class="visual-image-link" :href="image.url" target="_blank" rel="noopener" :aria-label="image.slot==='content'?'查看题干完整图片':'查看选项 '+image.slot+' 完整图片'" title="点击查看原图"><img :src="image.url" :alt="image.caption||'试题原图区域'"></a>
    <figcaption v-if="image.caption">{{image.caption}}</figcaption>
   </figure>
  </template>
 </div>
</template>
<style scoped>
.question-visuals{width:100%;min-width:0;max-width:100%}.question-visuals figure{margin:8px 0;min-width:0;max-width:100%}.question-visuals img{display:block;width:auto;max-width:100%;height:auto;max-height:320px;object-fit:contain;object-position:left}.visual-image-link{display:block;width:fit-content;max-width:100%;cursor:zoom-in}.visual-image-link:focus-visible{outline:2px solid #0d7377;outline-offset:3px}.question-visuals figcaption{font-size:12px;color:#6b7280;line-height:1.5;margin:4px 0}.visual-table-scroll{width:fit-content;max-width:100%;overflow-x:auto;border:1px solid #e5e7eb;border-radius:6px;overscroll-behavior-x:contain}.visual-table-scroll:focus-visible{outline:2px solid #0d7377;outline-offset:2px}.visual-table-scroll table{width:auto;min-width:0;border-collapse:collapse;font-size:13px;line-height:1.7}.visual-table-scroll td{min-width:72px;padding:6px 8px;vertical-align:top;border-right:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb;white-space:pre-wrap;overflow-wrap:anywhere}.visual-table-scroll td:last-child{border-right:0}.visual-table-scroll tr:last-child td{border-bottom:0}.visual-table-scroll tr:nth-child(even){background:#faf8f5}.original-table{margin-top:9px}.original-table summary{font-size:12px;color:#6b7280;cursor:pointer}.original-table img{margin-top:10px}.question-visuals>.error{font-size:12px}.question-visuals>.error button{font-size:12px}
.option-visuals img{max-height:180px}
</style>
