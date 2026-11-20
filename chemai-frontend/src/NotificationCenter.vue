<script setup>
import {render} from './formula.js'
import {ref,onMounted,onBeforeUnmount,watch} from 'vue'
const props=defineProps({api:Function,role:String,children:{default:()=>[]},initialChild:String,initialMessage:Number,initialUnread:Boolean}),emit=defineEmits(['updated','navigate','detail','filter'])
const rows=ref([]),detail=ref(null),child=ref(props.initialChild||''),unread=ref(!!props.initialUnread),loading=ref(true),error=ref(''),busy=ref(false),cursor=ref(null),task=ref(null)
let alive=true,generation=0,detailVersion=0
const time=s=>new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
async function load(more=false){const v=++generation;loading.value=true;error.value='';if(!more){rows.value=[];cursor.value=null}
 try{const q=new URLSearchParams({limit:'20'});if(child.value)q.set('child_id',child.value);if(unread.value)q.set('unread','true');if(more&&cursor.value)q.set('cursor',cursor.value)
 const data=await props.api('/notifications?'+q);if(alive&&v===generation){rows.value=more?[...rows.value,...data.items]:data.items;cursor.value=data.next_cursor}}
 catch(e){if(alive&&v===generation)error.value=e.message}finally{if(alive&&v===generation)loading.value=false}}
async function open(id){const v=++detailVersion;error.value='';task.value=null;detail.value=null
 try{const data=await props.api('/notifications/'+id);if(alive&&v===detailVersion){detail.value=data;emit('detail',id)}}catch(e){if(alive&&v===detailVersion)error.value=e.message}}
function close(){++detailVersion;detail.value=null;task.value=null;emit('detail',null)}
async function read(){if(busy.value||!detail.value)return;busy.value=true;const original=detail.value
 try{await props.api('/notifications/'+original.notification_id+'/read',{method:'POST',body:{expected_revision:original.revision}});if(alive){emit('updated');await load();if(detail.value?.notification_id===original.notification_id)await open(original.notification_id)}}
 catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
async function target(){const d=detail.value,t=d?.content?.target;if(!t)return
 if(props.role==='student'){if(t.type==='review')emit('navigate','/student/review');else if(t.type==='plan')emit('navigate','/student/report?view=plan&plan_id='+t.id);return}
 const base='/parent/report?child_id='+d.student_id
 if(t.type==='weekly')emit('navigate',base+'&week_start='+t.week_start)
 else if(t.type==='report')emit('navigate',base)
 else if(['assignment','plan'].includes(t.type)){const v=detailVersion;busy.value=true;try{const data=await props.api('/parent/children/'+d.student_id+'/'+(t.type==='plan'?'plans':'assignments')+'/'+t.id);if(alive&&v===detailVersion)task.value=data}catch(e){if(alive&&v===detailVersion)error.value=e.message}finally{if(alive)busy.value=false}}
}
watch([child,unread],()=>{close();emit('filter',{child:child.value,unread:unread.value});load()})
watch(()=>props.initialChild,value=>{child.value=value||''})
watch(()=>props.initialUnread,value=>{unread.value=!!value})
watch(()=>props.children.map(c=>c.student_id+':'+c.access_epoch).join(','),()=>{if(props.role==='parent'){close();if(child.value&&!props.children.some(c=>c.student_id===Number(child.value)))child.value='';load()}})
watch(()=>props.initialMessage,id=>{if(id&&id!==detail.value?.notification_id)open(id);else if(!id&&detail.value)close()})
onMounted(()=>{load();if(props.initialMessage)open(props.initialMessage)})
onBeforeUnmount(()=>{alive=false;++generation;++detailVersion})
</script>
<template><section class="notification-center"><div class="notification-toolbar"><label v-if="role==='parent'">消息范围<select v-model="child"><option value="">全部已授权子女</option><option v-for="c in children" :key="c.student_id" :value="String(c.student_id)">{{c.name}}</option></select></label><label class="notification-check"><input v-model="unread" type="checkbox">只看未读</label><button class="secondary" @click="load();emit('updated')">刷新</button></div>
<p class="muted small">站内消息 · 查看详情不会自动标记已读</p><p v-if="error" class="error" role="alert">{{error}} <button class="secondary" @click="load()">重试</button></p>
<article v-if="detail" class="notification-detail"><button class="text-button" @click="close">← 返回列表</button><p class="muted small">{{detail.child_name}} · {{time(detail.updated_at)}}</p><h2><span v-html="render(detail.content.title)"></span></h2><p class="notification-body"><span v-html="render(detail.content.body)"></span></p><p v-if="detail.kind==='exam_graded'&&detail.content.score!=null">{{detail.content.score}} / {{detail.content.max_score}} 分</p><p v-if="detail.kind==='warning'">{{detail.content.active?'可与孩子一起关注这项学习记录':detail.content.status==='pending'?'当前触发依据已解除':detail.content.status==='processed'?'教师已处理该事项':'该事项已忽略'}} <span v-if="detail.content.active">· {{detail.content.source}}</span></p><div class="notification-toolbar"><button class="primary" :disabled="busy||detail.read" @click="read">{{detail.read?'已读':'标记为已读'}}</button><button v-if="detail.content.target?.type!=='message'" class="secondary" :disabled="busy" @click="target">{{role==='student'&&detail.content.target?.type==='plan'?'查看学习计划':['assignment','plan'].includes(detail.content.target?.type)?'查看只读任务摘要':role==='student'?'前往复习中心':'查看学习报告'}}</button></div><div v-if="task" class="notification-task"><h3>{{task.title||'教师练习'}}</h3><p>状态：{{task.state==='active'?'进行中':task.state==='archived'?'已归档':task.state==='completed'?'已完成':'尚未完成'}} · 家长只读</p><p v-if="task.config">知识点：{{task.config.knowledge_points?.join('、')}} · {{task.config.target_count}}题</p><ul v-if="task.tasks"><li v-for="t in task.tasks" :key="t.day">第{{t.day}}天 · {{t.knowledge_point}} · {{t.count}}题</li></ul></div></article>
<template v-else><p v-if="loading&&!rows.length" role="status">正在读取消息…</p><div v-else-if="!rows.length&&!error" class="notification-empty"><h2>这里会收下重要的学习消息</h2><p>可以稍后回来查看{{unread?'，或取消未读筛选':''}}。</p></div><button v-for="n in rows" :key="n.notification_id" class="notification-row" @click="open(n.notification_id)"><span class="notification-dot" :class="{read:n.read}" aria-hidden="true"></span><span><small>{{n.child_name}} · {{n.read?'已读':'未读'}}</small><strong><span v-html="render(n.content.title)"></span></strong><time>{{time(n.updated_at)}}</time></span><span aria-hidden="true">›</span></button><button v-if="cursor" class="secondary" :disabled="loading" @click="load(true)">{{loading?'加载中…':'更多消息'}}</button></template></section></template>
<style scoped>.notification-toolbar{display:flex;align-items:end;gap:12px;flex-wrap:wrap}.notification-toolbar label{display:grid;gap:6px;min-width:0}.notification-toolbar .notification-check{align-self:center}.notification-toolbar .notification-check{display:flex;align-items:center;gap:8px}.notification-check input{width:auto;flex:none}.notification-row{display:flex;gap:12px;align-items:center;width:100%;padding:7px 4px;text-align:left;border:0;border-bottom:1px solid #e5e7eb;background:white;color:#1a1a2e}.notification-row>span:nth-child(2){flex:1;min-width:0}.notification-row strong,.notification-row time{display:block;overflow-wrap:anywhere}.notification-row strong{margin:2px 0;font-size:14px;white-space:normal}.notification-row time,.notification-row small{color:#6b7280;font-size:12px}.notification-dot{width:8px;height:8px;border-radius:50%;background:#002147;flex:none}.notification-dot.read{background:#e5e7eb}.notification-detail,.notification-empty{padding:14px 0}.notification-body{max-width:80ch}.notification-body{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.8}.notification-task{padding:12px;background:#faf8f5;margin-top:14px}.notification-center button{min-height:44px;border-radius:8px}.notification-toolbar label>select{margin-top:0}.notification-toolbar select{max-width:100%}.notification-detail h2{overflow-wrap:anywhere}
@media (min-width: 700px) {
 .notification-row > span:nth-child(2) { display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; column-gap: 12px; }
 .notification-row strong { grid-column: 1; }
 .notification-row time { grid-column: 2; grid-row: 1 / 3; }
}
</style>
