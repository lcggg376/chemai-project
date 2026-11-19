<script setup>
import {ref,computed,onMounted,onBeforeUnmount,nextTick,watch} from 'vue'
import {renderChat} from './formula.js'
import {readStudentStream} from './studentStream.js'
const props=defineProps({api:Function})
const emit=defineEmits(['navigate'])
const root='/teacher/chat',items=ref([]),more=ref(null),conversation=ref(null),text=ref(''),error=ref(''),phase=ref(''),busy=ref(false),historyLoaded=ref(false),historyError=ref(''),feed=ref(null),composerInput=ref(null)
const states={queued:'正在准备回答',running:'正在回答',succeeded:'回答已完成',failed:'回答失败',cancelled:'回答已停止',interrupted:'回答已中断'}
const current=computed(()=>conversation.value?.latest),active=computed(()=>['queued','running'].includes(current.value?.state))
let alive=true,version=0,controller=null,key=crypto.randomUUID(),createKey=crypto.randomUUID(),retryKey=crypto.randomUUID()
const drafts=new Map()
watch(text,async()=>{
 if(!busy.value)key=crypto.randomUUID()
 await nextTick()
 const input=composerInput.value
 if(input){input.style.height='auto';input.style.height=Math.min(input.scrollHeight,120)+'px'}
})
async function histories(append=false){try{const data=await props.api(root+'/conversations'+(append&&more.value?'?cursor='+encodeURIComponent(more.value):''));if(!alive)return;items.value=append?[...items.value,...data.items]:data.items;more.value=data.next_cursor;historyLoaded.value=true;historyError.value=''}catch(e){if(alive)historyError.value=e.message}}
function location(id){const url='/teacher/chat'+(id?'?conversation='+id:'');window.history.replaceState({...window.history.state,tab:'chat'},'',url)}
async function open(id,updateURL=true){
 drafts.set(conversation.value?.conversation_id||0,text.value)
 const v=++version;controller?.abort();conversation.value=null;error.value='';phase.value='';text.value=drafts.get(Number(id)||0)||''
 if(updateURL){location(id);emit('navigate')}
 if(!id)return
 try{const data=await props.api(root+'/conversations/'+id);if(!alive||v!==version)return;conversation.value=data;await nextTick();if(alive&&v===version&&feed.value)feed.value.scrollTop=feed.value.scrollHeight;connect(conversation.value.latest,v)}catch(e){if(alive&&v===version)error.value=e.message}
}
async function earlier(){const own=conversation.value,v=version;if(!own?.before)return;try{const data=await props.api(root+'/conversations/'+own.conversation_id+'?before='+own.before);if(alive&&v===version){own.messages=[...data.messages,...own.messages];own.before=data.before}}catch(e){if(alive&&v===version)error.value=e.message}}
async function connect(run,v=version){
 if(!run||!['queued','running'].includes(run.state))return
 controller?.abort();const own=new AbortController();controller=own
 try{
  const stream=await props.api(root+'/runs/'+run.run_id+'/events?after='+run.cursor,{responseType:'stream',signal:own.signal})
  await readStudentStream(stream,(kind,data,seq)=>{
   if(!alive||v!==version||own.signal.aborted||seq<=run.cursor)return
   if(seq)run.cursor=seq
   if(kind==='phase')phase.value=data.message
   if(kind==='text_delta'){
    const nearBottom=!feed.value||feed.value.scrollHeight-feed.value.scrollTop-feed.value.clientHeight<100
    const message=conversation.value.messages.find(m=>m.message_id===run.answer_id)
    if(message)message.text+=data.text
    run.state='running'
    if(nearBottom)nextTick(()=>{if(feed.value)feed.value.scrollTop=feed.value.scrollHeight})
   }
   if(kind==='done'||kind==='error'){run.state=data.state;run.error=data.message;const stored=conversation.value.runs.find(r=>r.run_id===run.run_id);if(stored)Object.assign(stored,run);phase.value='';histories()}
  },own.signal)
  if(alive&&v===version&&!own.signal.aborted&&active.value)error.value='连接已断开，可重新连接继续读取回答'
 }catch(e){if(alive&&v===version&&!own.signal.aborted)error.value=e.message}
}
async function create(){const data=await props.api(root+'/conversations',{method:'POST',body:{request_key:createKey}});createKey=crypto.randomUUID();return data.conversation_id}
async function send(){
 if(busy.value||active.value||!text.value.trim())return
 busy.value=true;error.value='';const content=text.value,v=version
 try{
  let cid=conversation.value?.conversation_id
  if(!cid){cid=await create();if(!alive||v!==version)return;conversation.value={conversation_id:cid,title:'新对话',messages:[],runs:[],latest:null};location(cid)}
  await props.api(root+'/conversations/'+cid+'/messages',{method:'POST',body:{text:content,request_key:key}})
  if(!alive||v!==version)return
  text.value='';drafts.delete(cid);drafts.delete(0);key=crypto.randomUUID();await open(cid);histories()
 }catch(e){if(alive&&v===version)error.value=e.message}finally{if(alive)busy.value=false}
}
async function stop(){const run=current.value,v=version;if(!run)return;try{const data=await props.api(root+'/runs/'+run.run_id+'/cancel',{method:'POST'});if(alive&&v===version){controller?.abort();await open(conversation.value.conversation_id);phase.value=''}}catch(e){if(alive&&v===version)error.value=e.message}}
async function retry(){if(busy.value||active.value)return;busy.value=true;const v=version;try{await props.api(root+'/runs/'+current.value.run_id+'/retry',{method:'POST',body:{request_key:retryKey}});if(alive&&v===version){retryKey=crypto.randomUUID();await open(conversation.value.conversation_id)}}catch(e){if(alive&&v===version)error.value=e.message}finally{busy.value=false}}
function restore(){open(new URLSearchParams(locationSearch()).get('conversation'),false)}
function locationSearch(){return window.location.search}
onMounted(()=>{histories();restore();window.addEventListener('popstate',restore)})
onBeforeUnmount(()=>{alive=false;version++;controller?.abort();drafts.clear();window.removeEventListener('popstate',restore)})
</script>

<template>
<section class="teacher-chat">
 <Teleport defer to="#teacher-chat-sidebar">
 <div class="teacher-chat-sidebar-content">
  <button class="teacher-new-chat" :disabled="busy" @click="open(null)"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>新建对话</button>
  <div class="teacher-history-heading">最近对话</div>
  <div class="teacher-chat-history" aria-label="教师对话历史">
   <p v-if="historyError" role="alert">{{historyError}} <button @click="histories()">重试加载</button></p><p v-else-if="!historyLoaded">正在加载历史…</p><p v-else-if="!items.length">开始一个新对话，记录你的教学灵感。</p>
   <button v-for="item in items" :key="item.conversation_id" :aria-current="conversation?.conversation_id===item.conversation_id?'page':undefined" :title="item.title" :disabled="busy" @click="open(item.conversation_id)">{{item.title}}</button><button v-if="more" @click="histories(true)">更多对话</button>
  </div>
 </div>
 </Teleport>
 <div class="teacher-chat-main">
 <div class="teacher-chat-feed" ref="feed" aria-live="polite">
  <button v-if="conversation?.before" class="secondary" @click="earlier">更早消息</button>
  <div v-if="!conversation?.messages.length" class="teacher-chat-welcome"><h2>从一个问题开始。</h2><p>讨论化学、备课思路，或聊聊日常问题。</p></div>
  <article v-for="m in conversation?.messages||[]" :key="m.message_id" :class="['teacher-chat-message',m.role]">
   <small>{{m.role==='user'?'你':'AI助手 · 内容供参考'}}</small><div class="formula-text" v-html="renderChat(m.text)"></div>
   <p v-if="m.role==='assistant'&&['failed','cancelled','interrupted'].includes(conversation.runs.find(r=>r.answer_id===m.message_id)?.state)" class="muted small">{{states[conversation.runs.find(r=>r.answer_id===m.message_id)?.state]}}</p>
  </article>
 </div>
 <div class="teacher-chat-composer">
 <p role="status">{{active?(phase||states[current.state]):states[current?.state]}}</p>
 <p v-if="error||current?.error" class="error" role="alert">{{error||current.error}} <button v-if="active" class="secondary" @click="open(conversation.conversation_id)">重新连接</button><button v-else-if="['failed','interrupted'].includes(current?.state)" :disabled="busy" @click="retry">重试回答</button></p>
 <form @submit.prevent="send"><label><span class="composer-label">你的问题</span><textarea ref="composerInput" v-model="text" :disabled="busy" maxlength="4000" rows="1" placeholder="输入你的问题，一起聊聊化学与教学…" @keydown.ctrl.enter.prevent="send"></textarea></label><button v-if="active" type="button" class="secondary" @click="stop">停止回答</button><button v-else class="primary" :disabled="busy||!text.trim()">{{busy?'正在发送…':'发送'}}</button></form>
 <small class="composer-hint">{{text.length}} / 4000 · Ctrl+Enter 发送</small>
 </div>
 </div>
</section>
</template>

<style scoped>
.teacher-chat{height:100%;min-height:0;display:flex}
.teacher-chat-main{width:100%;min-width:0;display:flex;flex-direction:column;min-height:0}
.teacher-chat-feed{flex:1;min-height:0;overflow:auto;overscroll-behavior:contain;padding:20px 32px 24px;scrollbar-gutter:stable}
.teacher-chat-message{width:fit-content;max-width:min(88%,960px);min-width:0;padding:14px 18px;margin:0 0 20px;border-radius:12px;background:#e0f2f1;overflow-wrap:anywhere}
.teacher-chat-message.user{max-width:min(76%,680px);background:white;border:1px solid #0021471c;margin-left:auto}
.teacher-chat-message small{display:block;font-size:11px;color:#567076;margin-bottom:6px}
.teacher-chat-message .formula-text{white-space:normal;min-width:0;line-height:1.8}
.teacher-chat-message>.small{margin-top:8px}
.teacher-chat-welcome{max-width:760px;margin:0 auto;padding:clamp(40px,14vh,150px) 0 40px;color:#002147}
.teacher-chat-welcome h2{font-size:30px;margin-bottom:12px}
.teacher-chat-welcome p{color:#6b7280}
.teacher-chat-composer{flex-shrink:0;padding:0 32px 12px;overflow-y:auto;scrollbar-gutter:stable}
.teacher-chat-composer>p{min-height:18px;margin:0 0 6px;font-size:12px;color:#6b7280}
.teacher-chat-composer>p.error{color:#b43c28;padding:10px 12px}
.teacher-chat-composer>form{display:flex;align-items:flex-end;gap:14px;background:white;border:1px solid #00214725;border-radius:12px;padding:10px 12px 10px 16px;box-shadow:0 4px 20px #00214706}
.teacher-chat-composer>form:focus-within{border-color:#00214770}
.teacher-chat-composer textarea{border:0;box-shadow:none;padding:6px 0;resize:none;min-height:36px;max-height:120px;line-height:24px;font-size:14px;margin:0;overflow-y:auto;display:block}
.teacher-chat-composer label{flex:1;min-width:0;font-size:12px;color:#6b7280}
.teacher-chat-composer form>button{flex-shrink:0;padding:9px 18px;min-height:36px}
.composer-label{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
.composer-hint{display:block;font-size:11px;color:#6b7280;margin-top:6px}
.teacher-chat-message :deep(table){display:block;max-width:100%;overflow-x:auto;border-collapse:collapse;margin:12px 0}
.teacher-chat-message :deep(td),.teacher-chat-message :deep(th){border:1px solid #b9cccf;padding:6px 10px}
.teacher-chat-message :deep(pre){max-width:100%;white-space:pre-wrap;overflow-wrap:anywhere}
.teacher-chat-message :deep(.katex-display){max-width:100%;overflow-x:auto;overflow-y:hidden;padding:2px 0}
.teacher-chat-message :deep(p+p){margin-top:.8em}
.teacher-chat-message :deep(ul),.teacher-chat-message :deep(ol){padding-left:22px}
.teacher-chat-sidebar-content{display:flex;flex-direction:column;min-height:0;height:100%;color:#ffffffb3}.teacher-new-chat{display:flex;align-items:center;gap:10px;flex-shrink:0;background:#ffffff0c;border:1px solid #ffffff26;color:#fff;border-radius:8px;width:100%;padding:10px 12px;text-align:left;font-size:13px}.teacher-new-chat:hover{background:#ffffff18}.teacher-history-heading{font-size:11px;margin:18px 12px 8px;color:#ffffff70}.teacher-chat-history{overflow:auto;min-height:0;scrollbar-width:thin;scrollbar-color:#ffffff30 transparent}.teacher-chat-history>button{display:block;width:100%;text-align:left;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;padding:10px 12px;border-radius:8px;background:transparent;color:#ffffffb3;font-size:12px;margin:2px 0}.teacher-chat-history>button:hover{background:#ffffff0c;color:white}.teacher-chat-history>button[aria-current]{background:#ffffff12;color:white}.teacher-chat-history>p{font-size:12px;padding:10px 12px}.teacher-chat-history>p button{background:none;color:white;text-decoration:underline}
@media(max-width:767px){.teacher-chat-feed{padding:16px;scrollbar-gutter:auto}.teacher-chat-message{max-width:95%;padding:12px 14px;margin-bottom:16px}.teacher-chat-message.user{max-width:88%;margin-left:auto}.teacher-chat-composer{padding:0 16px 12px;scrollbar-gutter:auto}.teacher-chat-composer>form{gap:8px;padding:8px 10px 8px 12px}.teacher-chat-composer form>button{padding:8px 12px}.teacher-chat-welcome{padding-top:8vh}.teacher-chat-welcome h2{font-size:26px}}
</style>
