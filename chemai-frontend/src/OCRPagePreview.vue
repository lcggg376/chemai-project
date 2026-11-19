<script setup>
import {computed,ref,watch} from 'vue'
const props=defineProps({src:String,document:Object,geometry:Object,pageId:Number})
const mode=ref('content'),zoom=ref(100)
const size=computed(()=>props.document?.size||props.geometry?.size||[1,1])
const bounds=computed(()=>{
 const [width,height]=size.value
 const rects=[...(props.document?.blocks||[]).map(b=>b.location),...(props.document?.regions||[]).map(r=>r.rect),...(props.document?.layouts||[]).map(t=>t.rect)]
  .filter(r=>r&&[r.left,r.top,r.width,r.height].every(Number.isFinite)&&r.width>0&&r.height>0&&r.left>=0&&r.top>=0&&r.left+r.width<=width&&r.top+r.height<=height)
 if(!rects.length)return null
 const padding=Math.max(width,height)*.025
 const left=Math.max(0,Math.min(...rects.map(r=>r.left))-padding),top=Math.max(0,Math.min(...rects.map(r=>r.top))-padding)
 const right=Math.min(width,Math.max(...rects.map(r=>r.left+r.width))+padding),bottom=Math.min(height,Math.max(...rects.map(r=>r.top+r.height))+padding)
 return {left,top,width:right-left,height:bottom-top}
})
const frame=computed(()=>mode.value==='content'&&bounds.value?bounds.value:{left:0,top:0,width:size.value[0],height:size.value[1]})
watch(()=>props.pageId,()=>{zoom.value=100;mode.value='content'})
function fit(next){mode.value=next;zoom.value=100}
</script>
<template>
 <div class="page-preview">
  <div class="preview-toolbar" aria-label="原页显示比例">
   <div class="preview-modes"><button type="button" :disabled="!bounds" :aria-pressed="mode==='content'&&!!bounds" @click="fit('content')">放大内容</button><button type="button" :aria-pressed="mode==='page'||!bounds" @click="fit('page')">完整原页</button></div>
   <div class="preview-zoom"><button type="button" aria-label="缩小原页" :disabled="zoom<=100" @click="zoom-=25">−</button><span>{{zoom}}%</span><button type="button" aria-label="放大原页" :disabled="zoom>=200" @click="zoom+=25">＋</button></div>
  </div>
  <div class="preview-viewport" tabindex="0" aria-label="原始页面预览，可滚动查看">
   <svg v-if="src&&size[0]>1" :key="pageId+':'+mode" :viewBox="[frame.left,frame.top,frame.width,frame.height].join(' ')" :width="frame.width" :height="frame.height" :style="{width:zoom+'%'}" role="img" :aria-label="mode==='content'&&bounds?'原始页面，内容放大':'完整原始页面'"><image :href="src" :width="size[0]" :height="size[1]"/></svg>
   <img v-else-if="src" :src="src" alt="完整原始页面" :style="{width:zoom+'%'}">
  </div>
 </div>
</template>
<style scoped>
.preview-toolbar,.preview-modes,.preview-zoom{display:flex;align-items:center;gap:6px}.preview-toolbar{justify-content:space-between;flex-wrap:wrap;gap:12px;margin:12px 0}.preview-toolbar button{border:1px solid #0021471c;background:#fff;padding:6px 10px;border-radius:5px;font-size:12px;color:#002147}.preview-toolbar button[aria-pressed=true]{background:#00214708;border-color:#002147}.preview-zoom span{min-width:40px;text-align:center;font-size:12px;color:#6b7280}.preview-viewport{overflow:auto;max-height:calc(100dvh - 210px);min-height:200px;border:1px solid #0021471c;background:#fff;border-radius:5px;overscroll-behavior:contain}.preview-viewport svg,.preview-viewport img{display:block;height:auto;max-width:none}.preview-viewport:focus-visible{outline:2px solid #0d7377;outline-offset:2px}@media(max-width:1000px){.preview-viewport{max-height:560px}}@media(max-width:600px){.preview-viewport{max-height:450px}}
</style>
