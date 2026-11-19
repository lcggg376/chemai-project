<script setup>
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {render} from './formula.js'
import {dialogFocus as vDialogFocus} from './dialogFocus.js'
import {readStudentStream} from './studentStream.js'
const props=defineProps({api:Function,studentId:Number,childName:String,initialConversation:Number}),emit=defineEmits(['close','conversation'])
const list=ref([]),id=ref(null),messages=ref([]),text=ref(''),run=ref(null),error=ref(''),busy=ref(false),phase=ref(''),loading=ref(true),more=ref(true),before=ref(null)
const shortcuts=['孩子最近学了什么？','哪些知识点需要加强？','我在家可以怎样帮助孩子？','孩子近期学习状态怎么样？','有什么需要我注意的吗？']
let alive=true,version=0,controller,sequence=0,requestKey=crypto.randomUUID(),requestPayload=null
const active=()=>['queued','running'].includes(run.value?.state)
async function history(append=false){const data=await props.api('/parent/children/'+props.studentId+'/conversations?limit=20&offset='+(append?list.value.length:0));if(alive){list.value=append?[...list.value,...data.items]:data.items;more.value=data.items.length===20}}
async function connect(){if(!run.value||!active())return;controller?.abort();controller=new AbortController();const signal=controller.signal,v=version,ident=run.value.run_id;error.value=''
 try{const stream=await props.api('/parent/runs/'+ident+'/events?after='+sequence,{signal,responseType:'stream'});await readStudentStream(stream,(kind,data,eventID)=>{if(!alive||v!==version||signal.aborted||run.value?.run_id!==ident)return;if(eventID)sequence=Math.max(sequence,eventID)
 if(kind==='text_delta'){let message=messages.value.find(m=>m.run_id===ident&&m.role==='assistant');if(!message){message={run_id:ident,role:'assistant',text:''};messages.value.push(message);message=messages.value.at(-1)}message.text+=data.text;run.value.state='running'}
 else if(kind==='phase')phase.value=data.message
 else if(kind==='done'){run.value=data;phase.value='';if(data.error)error.value=data.error}
 else if(kind==='error'){error.value=data.message;run.value={...run.value,state:'cancelled'}}},signal)
 if(alive&&v===version&&active()&&!signal.aborted)error.value='连接已断开，可重新连接；不会重复发送问题。'}
 catch(e){if(alive&&v===version&&!signal.aborted)error.value=e.message}}
async function load(ident){++version;controller?.abort();error.value='';messages.value=[];run.value=null;id.value=Number(ident)||null;sequence=0;loading.value=true
 const v=version;try{if(id.value){const data=await props.api('/parent/conversations/'+id.value);if(!alive||v!==version)return;messages.value=data.messages;before.value=data.next_before;run.value=data.run;if(data.run&&!['queued','running','succeeded'].includes(data.run.state))error.value=data.run.error||'本轮未完成，可显式重试';sequence=data.last_sequence||0;emit('conversation',id.value);if(active())connect()}else{before.value=null;emit('conversation',null)}}catch(e){if(alive&&v===version)error.value=e.message}finally{if(alive&&v===version)loading.value=false}}
async function send(value){const body=typeof value==='string'?value:text.value;if(!body.trim()||busy.value||active())return;busy.value=true;error.value=''
 try{if(!id.value){const c=await props.api('/parent/children/'+props.studentId+'/conversations',{method:'POST',body:{title:body.slice(0,50)}});if(!alive)return;id.value=c.conversation_id;emit('conversation',id.value)}
 const signature=id.value+':'+body;if(signature!==requestPayload){requestKey=crypto.randomUUID();requestPayload=signature}
 const result=await props.api('/parent/conversations/'+id.value+'/messages',{method:'POST',body:{text:body,request_key:requestKey}});if(!alive)return;requestKey=crypto.randomUUID();requestPayload=null;text.value='';run.value=result;messages.value.push({role:'user',text:body,run_id:result.run_id});sequence=0;history();connect()}
 catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
async function older(){if(!id.value||!before.value||busy.value)return;const v=version;busy.value=true;try{const data=await props.api('/parent/conversations/'+id.value+'?before='+before.value);if(alive&&v===version){messages.value=[...data.messages,...messages.value];before.value=data.next_before}}catch(e){if(alive&&v===version)error.value=e.message}finally{if(alive)busy.value=false}}
async function cancel(){if(!run.value)return;controller?.abort();try{const result=await props.api('/parent/runs/'+run.value.run_id+'/cancel',{method:'POST'});if(alive){run.value=result;phase.value='';error.value=result.state==='cancelled'?'本轮已取消，已显示的部分内容保留。':result.error||''}}catch(e){if(alive)error.value=e.message}}
async function remove(){if(!id.value||!window.confirm('删除这段家长对话？'))return;try{await props.api('/parent/conversations/'+id.value,{method:'DELETE'});if(alive){await load(null);await history();emit('conversation',null)}}catch(e){if(alive)error.value=e.message}}
function retry(){const previous=[...messages.value].reverse().find(m=>m.role==='user');if(previous)send(previous.text)}
onMounted(async()=>{try{await history();if(alive)await load(props.initialConversation)}catch(e){if(alive){loading.value=false;error.value=e.message}}})
onBeforeUnmount(()=>{alive=false;++version;controller?.abort()})
</script>
<template><section v-dialog-focus class="parent-chat" role="dialog" aria-modal="true" aria-labelledby="parent-chat-title" @keydown.esc="emit('close')"><header><div><p class="parent-eyebrow">家长助教 · 只读学习摘要</p><h2 id="parent-chat-title">一起了解 {{childName}}</h2></div><button class="secondary" aria-label="关闭家长助教" @click="emit('close')">关闭</button></header><div class="parent-chat-tools"><label>我的对话<select :value="id||''" aria-label="选择家长对话" @change="load($event.target.value)"><option value="">新对话</option><option v-for="c in list" :key="c.conversation_id" :value="c.conversation_id">{{c.title}}</option></select></label><button class="secondary" @click="load(null);emit('conversation',null)">新建</button><button v-if="id" class="text-button" @click="remove">删除</button><button v-if="more" class="text-button" @click="history(true)">更多历史</button></div><p class="muted small">会话仅本人可见，不读取孩子私聊或答题详情。建议需要结合实际情况判断。</p>
<div class="parent-chat-log" aria-live="polite"><button v-if="before" class="secondary" :disabled="busy" @click="older">更早消息</button><p v-if="loading" role="status">正在读取对话…</p><template v-else><p v-if="!messages.length">从一个小问题开始，了解孩子最近的学习。</p><article v-for="(m,i) in messages" :key="m.message_id||i" :class="['parent-bubble',m.role]"><small>{{m.role==='user'?'我':'家长助教'}}</small><div class="formula-text" v-html="render(m.text||'正在准备回复…')"></div></article></template><p v-if="active()" role="status">{{phase||'正在等待回复…'}}</p></div><p v-if="error" class="error" role="alert">{{error}} <button v-if="active()" class="secondary" @click="load(id)">重新连接</button><button v-else-if="run&&['failed','interrupted'].includes(run.state)" class="secondary" @click="retry">重试上个问题</button></p><div v-if="!messages.length" class="parent-shortcuts"><button v-for="q in shortcuts" :key="q" :disabled="busy||active()" @click="send(q)">{{q}}</button></div><form @submit.prevent="send()"><label>想了解什么？<textarea v-model="text" maxlength="2000" rows="2" required placeholder="例如：在家可以怎样配合？"></textarea></label><button v-if="active()" type="button" class="secondary" @click="cancel">停止回复</button><button v-else class="parent-ai" :disabled="busy||!text.trim()">{{busy?'发送中…':'发送'}}</button></form></section></template>
<style scoped>
.parent-chat{width:min(100%,760px);max-height:90dvh;background:#fff;border-radius:12px;display:flex;flex-direction:column;padding:24px;gap:12px;overflow:auto;box-shadow:0 10px 40px #00214722}
.parent-chat header{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-shrink:0}
.parent-chat h2,.parent-chat p{margin:0}
.parent-chat-tools{display:flex;gap:8px;flex-wrap:wrap;align-items:end;flex-shrink:0}
.parent-chat-tools label{flex:1;min-width:160px}
.parent-chat label{display:grid;gap:6px;font-size:12px}
.parent-chat select,.parent-chat textarea{width:100%;min-width:0}
.parent-chat-log{flex:1;min-height:160px;max-height:52dvh;overflow:auto;overscroll-behavior:contain;padding:8px 2px}
.parent-bubble{width:fit-content;max-width:92%;min-width:0;border:1px solid #e5e7eb;border-radius:12px;padding:12px 16px;margin:0 0 16px;line-height:1.8;white-space:pre-wrap;overflow-wrap:anywhere}
.parent-bubble.assistant{background:#e0f2f1;color:#1a1a2e;border-color:transparent}
.parent-bubble.user{max-width:82%;margin-left:auto}
.parent-bubble small{display:block;font-size:11px;color:#6b7280;margin-bottom:5px}
.parent-bubble :deep(.katex-display){max-width:100%;overflow-x:auto;overflow-y:hidden;padding:2px 0}
.parent-chat form{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px;align-items:end;background:#faf8f5;border:1px solid #e5e7eb;border-radius:12px;padding:12px;flex-shrink:0}
.parent-chat form:focus-within{border-color:#00214770}
.parent-chat form textarea{border:0;box-shadow:none;background:transparent;resize:vertical;min-height:52px;max-height:140px;padding:4px 0;line-height:1.6}
.parent-shortcuts{display:flex;gap:8px;flex-wrap:wrap}
.parent-shortcuts button{background:#fff;border:1px solid #dbe6e5;border-radius:24px;color:#0d7377;font-size:13px;padding:8px 12px}
.parent-chat button{min-height:44px}
@media(max-width:600px){.parent-chat{padding:16px;max-height:95dvh}.parent-chat h2{font-size:18px}.parent-chat form{gap:8px}.parent-chat form button{padding-inline:12px}.parent-bubble{max-width:96%;padding:12px}.parent-bubble.user{max-width:88%}}
</style>
