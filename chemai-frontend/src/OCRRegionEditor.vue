<script setup>
import {ref,computed,watch,onBeforeUnmount} from 'vue'
import {render,ocrBlockText} from './formula.js'
const props=defineProps({page:Object,preview:String,api:Function,disabled:Boolean,sourceDirty:Boolean,questionLabel:{type:String,default:''}})
const emit=defineEmits(['dirty','saved','cancelled','permission-check'])
const regions=ref([]),localDirty=ref(false),busy=ref(false),error=ref(''),candidate=ref(null),target=ref(''),slot=ref('content'),cropUrl=ref('')
const conflict=ref(false),serverSnapshot=ref(null)
const activeId=ref(''),drawing=ref(false),selection=ref(null)
const active=computed(()=>regions.value.find(r=>r.id===activeId.value))
const activeIndex=computed(()=>regions.value.findIndex(r=>r.id===activeId.value))
const size=computed(()=>props.page.content_document?.size||props.page.geometry?.size||[1,1])
let start=null,revision=0,generation=0
function release(){if(cropUrl.value)URL.revokeObjectURL(cropUrl.value);cropUrl.value=''}
watch(()=>[props.page.page_id,props.page.revision],()=>{
 if(localDirty.value)return
 generation++;cancelDrawing();release();revision=props.page.revision;candidate.value=null
 regions.value=JSON.parse(JSON.stringify(props.page.content_document?.regions||[]))
 if(!regions.value.some(r=>r.id===activeId.value))activeId.value=(regions.value.find(r=>r.question_label===props.questionLabel)||regions.value[0])?.id||''
 target.value=props.questionLabel||regions.value[0]?.question_label||''
},{immediate:true})
onBeforeUnmount(()=>{generation++;release()})
function dirty(){localDirty.value=true;emit('dirty')}
function point(event){const r=event.currentTarget.getBoundingClientRect();return [Math.max(0,Math.min(size.value[0],(event.clientX-r.left)/r.width*size.value[0])),Math.max(0,Math.min(size.value[1],(event.clientY-r.top)/r.height*size.value[1]))]}
function rectangle(origin,end){return {left:Math.min(origin[0],end[0]),top:Math.min(origin[1],end[1]),width:Math.abs(end[0]-origin[0]),height:Math.abs(end[1]-origin[1])}}
function begin(event){if(props.disabled||busy.value||!drawing.value||event.button>0)return;start=point(event);selection.value=rectangle(start,start);event.currentTarget.setPointerCapture?.(event.pointerId);event.preventDefault()}
function drag(event){if(start)selection.value=rectangle(start,point(event))}
function cancelDrawing(){start=null;selection.value=null}
function finish(event){if(!start)return;const end=point(event),origin=start;start=null
 const rect=rectangle(origin,end);selection.value=null
 if(rect.width<1||rect.height<1)return
 if(regions.value.length>=100){error.value='每页最多100个区域';return}
 const region={id:'region_'+crypto.randomUUID().replaceAll('-',''),rect,question_label:target.value,slot:slot.value,kind:'image',confirmed:false};regions.value.push(region);activeId.value=region.id;drawing.value=false;dirty()
}
function add(){if(regions.value.length>=100)return;const region={id:'region_'+crypto.randomUUID().replaceAll('-',''),rect:{left:0,top:0,width:Math.min(100,size.value[0]),height:Math.min(100,size.value[1])},question_label:target.value,slot:slot.value,kind:'image',confirmed:false};regions.value.push(region);activeId.value=region.id;drawing.value=false;dirty()}
function select(id){activeId.value=id;drawing.value=false;cancelDrawing();release()}
function removeActive(){regions.value.splice(activeIndex.value,1);activeId.value=regions.value[0]?.id||'';release();dirty()}
function thumbnail(region){const rect=region.rect;if(!props.preview||!rect.width||!rect.height)return {};const scale=Math.min(320/rect.width,220/rect.height,1);return {width:rect.width*scale+'px',aspectRatio:rect.width+'/'+rect.height,maxWidth:'100%',backgroundImage:'url('+props.preview+')',backgroundSize:size.value[0]/rect.width*100+'% '+size.value[1]/rect.height*100+'%',backgroundPosition:(size.value[0]===rect.width?0:rect.left/(size.value[0]-rect.width)*100)+'% '+(size.value[1]===rect.height?0:rect.top/(size.value[1]-rect.height)*100)+'%'}}
function move(i,delta){const j=i+delta;if(j<0||j>=regions.value.length)return;[regions.value[i],regions.value[j]]=[regions.value[j],regions.value[i]];dirty()}
async function act(fn){if(busy.value||props.disabled)return;busy.value=true;error.value='';try{await fn()}catch(e){error.value=e.message;if(e.status===409&&/内容已变化|版本冲突|版本已变化/.test(e.message))conflict.value=true;if([401,403,404].includes(e.status))emit('permission-check')}finally{busy.value=false}}
async function save(){await act(async()=>{if(props.sourceDirty)throw new Error('请先保存源文本修正');const result=await props.api('/ocr/pages/'+props.page.page_id+'/regions',{method:'PUT',body:JSON.stringify({revision,regions:regions.value})});localDirty.value=false;emit('saved',result,{regions:true})})}
async function rebuild(){await act(async()=>{candidate.value=await props.api('/ocr/pages/'+props.page.page_id+'/content-rebuild')})}
async function adopt(){await act(async()=>{if(props.sourceDirty||localDirty.value)throw new Error('请先保存或取消区域修改');const result=await props.api('/ocr/pages/'+props.page.page_id+'/content-adopt',{method:'POST',body:JSON.stringify({revision:candidate.value.revision})});candidate.value=null;emit('saved',result)})}
async function extract(){await act(async()=>{if(props.sourceDirty||localDirty.value)throw new Error('请先保存区域');const result=await props.api('/ocr/pages/'+props.page.page_id+'/extract',{method:'POST',body:JSON.stringify({revision:props.page.revision})});emit('saved',result)})}
async function previewRegion(region){await act(async()=>{if(props.sourceDirty||localDirty.value)throw new Error('请先保存区域再查看裁剪');const current=++generation;const blob=await props.api('/ocr/pages/'+props.page.page_id+'/regions/'+region.id+'/preview',{responseType:'blob'});if(current!==generation)return;release();cropUrl.value=URL.createObjectURL(blob)})}
function cancel(){cancelDrawing();localDirty.value=false;drawing.value=false;regions.value=JSON.parse(JSON.stringify(props.page.content_document?.regions||[]));if(!regions.value.some(r=>r.id===activeId.value))activeId.value=regions.value[0]?.id||'';revision=props.page.revision;release();emit('cancelled')}
async function compare(){await act(async()=>{serverSnapshot.value=await props.api('/ocr/pages/'+props.page.page_id+'/document')})}
function rebase(){const currentSize=serverSnapshot.value?.content_document?.size||serverSnapshot.value?.geometry?.size;if(!currentSize||currentSize.some((v,i)=>v!==size.value[i])){error.value='原页尺寸已变化，请重新框选';return}revision=serverSnapshot.value.revision;conflict.value=false;serverSnapshot.value=null;dirty();save()}
function cellText(layout,row,column){
 const doc=props.page.content_document,ids=layout.cells.find(c=>c.row===row&&c.column===column)?.block_ids||[]
 return ids.map(id=>{const block=doc.blocks.find(b=>b.id===id);return block?ocrBlockText(block,doc.formulas):''}).join('\n')
}
function adoptTable(table){if(regions.value.length>=100)return;const region={id:'region_'+crypto.randomUUID().replaceAll('-',''),rect:{...table.rect},question_label:target.value,slot:slot.value,kind:'table',confirmed:false,table:{rows:Array.from({length:table.rows},(_,r)=>Array.from({length:table.columns},(_,c)=>cellText(table,r,c)))}};regions.value.push(region);activeId.value=region.id;drawing.value=false;dirty()}
function shiftRow(region,index,delta){const target=index+delta;if(target<0||target>=region.table.rows.length)return;[region.table.rows[index],region.table.rows[target]]=[region.table.rows[target],region.table.rows[index]];dirty()}
</script>
<template>
 <section class="region-editor">
  <p class="muted">选择一张图片，检查是否完整、放对题号。只有缺图或位置不对时才需要修改。</p>
  <p v-if="error" class="error" role="alert">{{error}}</p><p v-if="busy" role="status">正在处理…</p>
  <div v-if="conflict" class="ocr-inset"><p>服务器版本已变化，本地选区已保留。</p><button type="button" class="secondary" :disabled="busy||disabled" @click="compare">读取服务器版本作比较</button><template v-if="serverSnapshot"><details><summary>查看服务器当前内容</summary><p><span v-html="render(serverSnapshot.text)"></span></p><p v-for="r in serverSnapshot.content_document?.regions||[]" :key="r.id">第{{r.question_label}}题 · {{r.slot}} · 左{{r.rect.left}}、上{{r.rect.top}}、宽{{r.rect.width}}、高{{r.rect.height}}</p></details><button type="button" class="secondary" :disabled="busy||disabled" @click="rebase">已核对，保留本地选区并使用当前版本保存</button></template></div>
  <fieldset :disabled="disabled||busy">
   <div class="region-toolbar"><strong>已关联 {{regions.length}} 张图片</strong><button type="button" class="secondary" @click="drawing=!drawing">{{drawing?'收起框选':'添加图片'}}</button></div>
   <div class="region-list" aria-label="已关联图片"><button v-for="r in regions" :key="r.id" type="button" class="region-item" :aria-pressed="activeId===r.id&&!drawing" @click="select(r.id)"><span>第{{r.question_label||'？'}}题 · {{r.slot==='content'?'题干':'选项 '+r.slot}}</span><small>{{r.confirmed?'已确认':'待确认'}}{{r.kind==='table'?' · 表格':''}}</small></button></div>
   <div v-if="drawing" class="region-drawing">
    <h4>从原页框选图片</h4><p class="muted small">先选题号和位置，再拖动框住完整图片。</p>
    <div class="region-fields"><label>新区域题号<input v-model="target" maxlength="50" placeholder="如：2"></label><label>关联位置<select v-model="slot"><option value="content">题干</option><option v-for="s in 'ABCD'" :key="s" :value="s">选项 {{s}}</option></select></label></div>
    <div v-if="preview" class="drawing-canvas"><img :src="preview" alt="在原页框选图片区域" draggable="false" @dragstart.prevent @pointerdown="begin" @pointermove="drag" @pointerup="finish" @pointercancel="cancelDrawing" @lostpointercapture="cancelDrawing"><svg :viewBox="'0 0 '+size[0]+' '+size[1]" aria-hidden="true"><rect v-for="r in regions" :key="r.id" :x="r.rect.left" :y="r.rect.top" :width="r.rect.width" :height="r.rect.height" fill="none" stroke="#002147" stroke-width="2"/><rect v-if="selection" class="selection-live" :x="selection.left" :y="selection.top" :width="selection.width" :height="selection.height" fill="#0d737733" stroke="#0d7377" stroke-width="2" vector-effect="non-scaling-stroke"/></svg><span v-if="selection" class="selection-badge" aria-hidden="true" :style="{left:Math.min(75,selection.left/size[0]*100)+'%',top:selection.top/size[1]*100+'%'}">{{Math.round(selection.width)}} × {{Math.round(selection.height)}} px</span></div><p v-if="selection" class="selection-size" role="status">当前选区：{{Math.round(selection.width)}} × {{Math.round(selection.height)}} 像素</p>
    <button type="button" class="text-button" @click="add">添加区域（键盘调整）</button>
    <details v-if="page.content_document?.layouts?.length"><summary>采用检测到的表格（需核对）</summary><div v-for="(table,i) in page.content_document.layouts" :key="i" class="table-suggestion"><p>表格 {{i+1}} · {{table.rows}}行{{table.columns}}列</p><div class="scroll-table"><table><tbody><tr v-for="row in table.rows" :key="row"><td v-for="column in table.columns" :key="column" v-html="render(cellText(table,row-1,column-1))"></td></tr></tbody></table></div><button type="button" class="secondary" @click="adoptTable(table)">采用此表格区域并核对行列</button></div></details>
   </div>
   <article v-else-if="active" class="region-active" @input="dirty" @change="dirty">
    <p class="selection-size">选区大小：{{Math.round(active.rect.width)}} × {{Math.round(active.rect.height)}} 像素</p><div class="region-crop" role="img" :aria-label="'第'+active.question_label+'题的图片区域预览'" :style="thumbnail(active)"></div>
    <div class="region-fields"><label>题号<input v-model="active.question_label" maxlength="50"></label><label>关联位置<select v-model="active.slot"><option value="content">题干</option><option v-for="s in 'ABCD'" :key="s" :value="s">选项 {{s}}</option></select></label></div>
    <label class="region-confirm"><input v-model="active.confirmed" type="checkbox">图片完整，题号和位置正确</label>
    <details class="region-precision"><summary>精确调整与更多操作</summary><div class="region-fields"><label>区域类型<select v-model="active.kind"><option value="image">图片 / 结构图</option><option value="table">表格原图</option></select></label><label v-for="(name,key) in {left:'左边界',top:'上边界',width:'宽度',height:'高度'}" :key="key">{{name}}<input v-model.number="active.rect[key]" type="number" :min="key==='left'||key==='top'?0:1" :max="key==='left'||key==='width'?size[0]:size[1]" step="1"></label></div><div class="region-actions"><button type="button" class="secondary" @click="previewRegion(active)">查看已保存裁剪</button><button type="button" class="secondary" :disabled="activeIndex===0" @click="move(activeIndex,-1)">上移</button><button type="button" class="secondary" :disabled="activeIndex===regions.length-1" @click="move(activeIndex,1)">下移</button><button type="button" class="text-button" @click="removeActive">删除关联</button></div></details>
    <details v-if="active.table"><summary>修改表格文字与行序（可选）</summary><p class="muted small">原表图片会保留。仅在文字版需要使用时修改以下内容。</p><div class="scroll-table"><table><tbody><tr v-for="(row,rowIndex) in active.table.rows" :key="rowIndex"><td v-for="(_,columnIndex) in row" :key="columnIndex"><label>第{{rowIndex+1}}行第{{columnIndex+1}}列<textarea v-model="row[columnIndex]" rows="3" maxlength="3000"></textarea></label></td><td><button type="button" :disabled="rowIndex===0" @click="shiftRow(active,rowIndex,-1)">此行上移</button><button type="button" :disabled="rowIndex===active.table.rows.length-1" @click="shiftRow(active,rowIndex,1)">此行下移</button></td></tr></tbody></table></div></details>
   </article>
   <p v-else-if="!drawing" class="muted">还没有关联图片。缺少结构图、图片选项或表格时，点击“添加图片”。</p>
   <div v-if="localDirty" class="region-actions"><button type="button" class="primary" @click="save">保存图片关联</button><button type="button" class="secondary" @click="cancel">取消区域修改</button></div>
   <details class="region-processing"><summary>重新处理（高级）</summary><p class="muted small">仅在识别内容有问题时使用。已入库题目不会被覆盖。</p><button type="button" class="secondary" @click="rebuild">从已有证据预览公式恢复</button><div v-if="candidate"><p>这是待采用结果，当前修正尚未改变。</p><pre><span v-html="render(candidate.text)"></span></pre><button type="button" class="secondary" @click="adopt">确认采用此版本</button></div><button type="button" class="secondary" @click="extract">按当前图文重新提取（调用AI）</button></details>
  </fieldset>
  <img v-if="cropUrl" :src="cropUrl" alt="已保存的原图区域裁剪" class="saved-crop">
 </section>
</template>
<style scoped>
.region-editor{min-width:0}.region-editor fieldset{min-width:0;border:0;padding:0;margin:0}.region-item{min-width:0;overflow-wrap:anywhere}.region-toolbar,.region-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap;justify-content:space-between}.region-list{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:16px 0}.region-item{display:flex;flex-direction:column;gap:4px;text-align:left;background:#fff;border:1px solid #e0e4e7;padding:12px;border-radius:8px;color:#002147}.region-item[aria-pressed=true]{border-color:#002147;outline:1px solid #002147}.region-item small{color:#6b7280}.region-active,.region-drawing{padding:16px 0;border-top:1px solid #e0e4e7}.region-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.region-fields label{display:flex;flex-direction:column;gap:7px;margin:12px 0}.region-fields input,.region-fields select{width:100%;box-sizing:border-box;min-width:0}.region-confirm{display:flex;gap:8px;align-items:flex-start;margin:12px 0}.region-confirm input{width:auto;margin-top:4px}.region-crop{background-repeat:no-repeat;margin:0 auto 12px;box-shadow:0 0 0 1px #e0e4e7}.drawing-canvas{position:relative;max-width:440px;margin:16px auto}.selection-badge{position:absolute;pointer-events:none;white-space:nowrap;background:#0d7377;color:#fff;padding:3px 6px;border-radius:3px;font-size:12px;font-variant-numeric:tabular-nums}.selection-size{font-size:13px;color:#0d7377;text-align:center;font-variant-numeric:tabular-nums}.drawing-canvas img{user-select:none;display:block;width:100%;height:auto;touch-action:none;cursor:crosshair}.drawing-canvas svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}.region-editor details{margin:16px 0}.region-editor summary{cursor:pointer;color:#6b7280}.region-actions{justify-content:flex-start;margin-top:16px}.scroll-table{overflow-x:auto}.scroll-table td{min-width:140px;vertical-align:top}.scroll-table textarea{width:100%;box-sizing:border-box}.table-suggestion{margin:16px 0}.region-processing{border-top:1px solid #e0e4e7;padding-top:16px}.region-processing button{margin:8px 8px 0 0}.region-processing pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:300px;overflow:auto}.saved-crop{max-width:100%;height:auto}@media(max-width:600px){.region-fields{grid-template-columns:1fr}.region-toolbar{align-items:flex-start}}
</style>
