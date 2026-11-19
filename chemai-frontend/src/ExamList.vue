<script setup>
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {render} from './formula.js'
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
const props=defineProps({api:{type:Function,required:true}})
defineEmits(['grade'])
const rows=ref([]),classes=ref([]),total=ref(0),page=ref(0),loading=ref(false),error=ref(''),detail=ref(null),detailLoading=ref(false)
const types={monthly:'月考',practice:'练习',homework:'作业'}
let alive=true,version=0,detailVersion=0
async function load(){
 const request=++version;loading.value=true;error.value=''
 try{const data=await props.api('/exams?offset='+page.value*20+'&limit=20');if(alive&&request===version){rows.value=data.items;total.value=data.total}}
 catch(e){if(alive&&request===version)error.value=e.message}
 finally{if(alive&&request===version)loading.value=false}
}
async function open(row){
 const request=++detailVersion;detail.value=null;detailLoading.value=true;error.value=''
 try{const data=await props.api('/exams/'+row.paper_id);if(alive&&request===detailVersion)detail.value=data}
 catch(e){if(alive&&request===detailVersion)error.value=e.message}
 finally{if(alive&&request===detailVersion)detailLoading.value=false}
}
function close(){detailVersion++;detail.value=null;detailLoading.value=false}
async function changePage(delta){page.value+=delta;close();await load()}
function className(id){const row=classes.value.find(c=>c.class_id===id);return row?.name||row?.class_name||'班级 #'+id}
onMounted(async()=>{load();try{const data=await props.api('/dashboard/classes');if(alive)classes.value=data.items||data}catch(e){if(alive)error.value=e.message}})
onBeforeUnmount(()=>{alive=false;version++;detailVersion++})
</script>

<template>
 <section class="exam-list">
  <div class="exam-toolbar"><p>共 {{total}} 场考试</p><button class="secondary" :disabled="loading" @click="load">刷新列表</button><button class="primary" @click="$emit('grade')">上传答题卡</button></div>
  <p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="load">重试</button></p>
  <p v-if="loading" class="exam-empty" role="status">正在加载考试…</p>
  <div v-else-if="!rows.length" class="exam-empty"><h2>还没有考试记录</h2><p>在答题卡批改中配置考试，完成后可在这里查看试卷。</p><button class="secondary" @click="$emit('grade')">前往答题卡批改</button></div>
  <div v-else class="exam-table-wrap"><table><thead><tr><th>考试名称</th><th>班级</th><th>类型</th><th><span class="muted">操作</span></th></tr></thead><tbody><tr v-for="row in rows" :key="row.paper_id"><td><b>{{row.name}}</b><small>#{{row.paper_id}}</small></td><td>{{className(row.class_id)}}</td><td>{{types[row.type]||row.type}}</td><td><button class="text-button" @click="open(row)">查看试卷</button></td></tr></tbody></table></div>
  <div v-if="total>20" class="pagination"><span>第 {{page+1}} / {{Math.ceil(total/20)}} 页</span><button class="secondary" :disabled="loading||page===0" @click="changePage(-1)">上一页</button><button class="secondary" :disabled="loading||(page+1)*20>=total" @click="changePage(1)">下一页</button></div>
  <section v-if="detail||detailLoading" class="exam-detail" aria-label="试卷详情"><div class="exam-toolbar"><h2>{{detail?.name||'正在加载试卷…'}}</h2><button class="text-button" @click="close">收起试卷</button></div><p v-if="detail&&!detail.items.length" class="muted">这场考试尚未配置题目，可在答题卡批改中继续配置。</p><article v-for="item in detail?.items||[]" :key="item.item_id"><p class="muted small">第 {{item.sort_order}} 题 · {{item.max_score}} 分</p><div class="formula-text" v-html="render(item.snapshot.content)"></div><QuestionVisuals :content="item.snapshot.visual_content" :api="api" slot="content"/><QuestionOptions :options="item.snapshot.options" :content="item.snapshot.visual_content" :api="api"/><details><summary>答案与解析</summary><div class="formula-text" v-html="render(item.snapshot.answer)"></div><div class="formula-text" v-html="render(item.snapshot.analysis)"></div></details></article></section>
 </section>
</template>

<style scoped>
.exam-list{min-width:0}.exam-toolbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:18px}.exam-toolbar>p,.exam-toolbar>h2{margin-right:auto}.exam-toolbar>p{color:#6b7280;font-size:13px}.exam-table-wrap{overflow:auto;background:#fff;border:1px solid #0021471c;border-radius:8px}table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}th{font-weight:500;color:#6b7280;background:#faf8f5}th,td{padding:16px 20px;border-bottom:1px solid #00214712}tbody tr:last-child td{border-bottom:0}td b{font-weight:500}td small{display:block;color:#6b7280;margin-top:5px}td:last-child,th:last-child{text-align:right;white-space:nowrap}.exam-empty{padding:64px 20px;text-align:center;border:1px solid #0021471c;border-radius:8px;background:#fff}.exam-empty p{color:#6b7280;margin:12px 0 20px;font-size:13px}.exam-detail{background:#fff;border:1px solid #0021471c;border-radius:8px;padding:20px;margin-top:20px;overflow-wrap:anywhere}.exam-detail article{border-top:1px solid #00214712;padding:20px 0}.exam-detail article>.formula-text{margin:10px 0}.exam-detail summary{cursor:pointer;color:#0d7377;margin:12px 0}.exam-detail details{font-size:13px}@media(max-width:600px){th,td{padding:12px}table{min-width:460px}.exam-toolbar{gap:8px}.exam-detail{padding:16px}}
</style>
