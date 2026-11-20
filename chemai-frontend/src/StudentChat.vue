<script setup>
import {ref,onMounted,onBeforeUnmount,watch,nextTick} from 'vue'
import {dialogFocus as vDialogFocus} from './dialogFocus.js'
import {renderChat as render} from './formula.js'
import {readStudentStream} from './studentStream.js'
import StudentToolCard from './StudentToolCard.vue'
const props=defineProps({api:Function,route:Object,learningContext:Object,embedded:Boolean}),emit=defineEmits(['navigate','close'])
const history=ref([]),conversation=ref(null),text=ref(''),busy=ref(false),error=ref(''),phase=ref(''),cards=ref([]),active=ref(null),drawer=ref(false),caps=ref(null),historyTotal=ref(0)
const attachment=ref(null),attachmentText=ref(''),attachmentConfirmed=ref(false),preview=ref(''),feed=ref(null),drawerElement=ref(null)
const cursors=new Map()
function setRunState(id,state){const run=conversation.value?.runs?.find(r=>r.run_id===id);if(run)run.state=state}
function emptyMessage(message){const state=conversation.value?.runs?.find(r=>r.run_id===message.run_id)?.state;return state==='cancelled'?'回答已停止。':state&& !['pending','running'].includes(state)?'回答未完成。':'正在思考…'}
function toolCard(kind,data){const key=data.run_id+':'+data.tool_call_id;const old=data.tool_call_id?cards.value.find(c=>c.key===key):null;const card={kind,...data,key,state:data.state||(kind==='tool_call'?'started':'completed')};if(old)Object.assign(old,card);else cards.value.push(card)}
let alive=true,version=0,controller=null,poll=null,key=crypto.randomUUID(),opening=0,drawerTrigger
const shortcuts=['离子方程式怎么写？','如何计算物质的量？','氧化还原怎么分析？','解释化学平衡','用实验现象帮助我理解']
watch(text,()=>key=crypto.randomUUID())
async function histories(more=false){const result=await props.api('/student/conversations?offset='+(more?history.value.length:0)+'&limit=20');if(alive){history.value=more?[...history.value,...result.items]:result.items;historyTotal.value=result.total}}
function locationState(id){if(props.embedded)return;const path='/student/chat'+(id?'?conversation='+id:'');historyReplace(path)}
function historyReplace(path){window.history.replaceState({student:true},'',path);window.dispatchEvent(new Event('student-location'))}
async function open(id){const v=++opening;++version;controller?.abort();active.value=null;error.value='';cards.value=[];try{const data=await props.api('/student/conversations/'+id);if(!alive||v!==opening)return;conversation.value=data;locationState(id);drawer.value=false;for(const [rid,cursor] of Object.entries(data.event_cursors||{}))cursors.set(Number(rid),cursor);for(const e of data.display_events||[])cards.value.push(e);for(const c of data.tool_invocations||[])toolCard(c.state==='started'?'tool_call':'tool_result',c);const latest=data.runs.at(-1);if(latest)connect(latest,cursors.get(latest.run_id)||0)}catch(e){if(alive&&v===opening)error.value=e.message}}
async function create(){if(text.value&&!window.confirm('保留当前输入并新建对话？'))return;try{const row=await props.api('/student/conversations',{method:'POST',body:{title:'新的化学问题'}});await histories();await open(row.conversation_id)}catch(e){error.value=e.message}}
async function summarize(){
 if(busy.value||active.value||!conversation.value)return
 busy.value=true;error.value=''
 try{
  const id=conversation.value.conversation_id
  await props.api('/student/conversations/'+id+'/messages',{method:'POST',body:{text:'请总结本次辅导对话',request_key:crypto.randomUUID(),tool_intent:'summarize_session'}})
  if(alive)await open(id)
 }catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}
}
async function connect(run,after=cursors.get(run.run_id)||0){
 const v=++version;controller?.abort();const ownController=new AbortController();controller=ownController
 let terminal=!['pending','running'].includes(run.state),cursor=after,accumulated=after?conversation.value?.messages.find(m=>m.role==='assistant'&&m.run_id===run.run_id)?.text||'':''
 active.value=['pending','running'].includes(run.state)?run.run_id:null
 try{
  const stream=await props.api('/student/chat-runs/'+run.run_id+'/events?after='+after,{responseType:'stream',signal:ownController.signal})
  await readStudentStream(stream,(kind,data)=>{
   if(!alive||v!==version||data.event_id&&data.event_id<=cursor)return
   if(data.event_id){cursor=data.event_id;cursors.set(run.run_id,cursor)}
   if(kind==='phase')phase.value=data.message
   if(kind==='text_delta'){accumulated+=data.text;const message=conversation.value?.messages.find(m=>m.role==='assistant'&&m.run_id===run.run_id);if(message)message.text=accumulated}
   if(kind==='tool_call'||kind==='tool_result')toolCard(kind,data)
   if(kind==='navigate')cards.value.push({kind,...data})
   if(kind==='error'){for(const c of cards.value)if(c.run_id===run.run_id&&c.state==='started')c.state='interrupted';setRunState(run.run_id,data.state||'failed');terminal=true;error.value=data.message;active.value=null;phase.value='回答未完成，可明确重试原问题'}
   if(kind==='done'){for(const c of cards.value)if(c.run_id===run.run_id&&c.state==='started')c.state='interrupted';setRunState(run.run_id,data.state||'succeeded');terminal=true;active.value=null;phase.value=data.state==='cancelled'?'回答已停止':'本轮已完成'}
   nextTick(()=>{if(feed.value)feed.value.scrollTop=feed.value.scrollHeight})
  },ownController.signal)
  if(!terminal&&!ownController.signal.aborted)throw Error('连接在完成前结束')
 }catch(e){if(alive&&v===version&&!ownController.signal.aborted){error.value='连接中断，可重新连接当前回答';phase.value='未完成';active.value=run.run_id}}
}
async function send(){if(busy.value||active.value||!text.value.trim())return;busy.value=true;error.value='';try{if(!conversation.value){const row=await props.api('/student/conversations',{method:'POST',body:{title:text.value.slice(0,60)}});conversation.value={...row,messages:[],runs:[]};locationState(row.conversation_id)}const body={text:text.value,request_key:key,...(props.learningContext?{learning_context:props.learningContext}:{}),...(attachment.value?{attachment_id:attachment.value.attachment_id}:{})};const run=await props.api('/student/conversations/'+conversation.value.conversation_id+'/messages',{method:'POST',body});if(!alive)return;text.value='';removeAttachment();const row=await props.api('/student/conversations/'+conversation.value.conversation_id);if(!alive)return;conversation.value=row;for(const [rid,cursor] of Object.entries(row.event_cursors||{}))cursors.set(Number(rid),cursor);for(const c of row.tool_invocations||[])toolCard(c.state==='started'?'tool_call':'tool_result',c);await histories();connect(row.runs.find(r=>r.run_id===run.run_id)||run,cursors.get(run.run_id)||0)}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
async function stop(){if(!active.value)return;try{await props.api('/student/chat-runs/'+active.value+'/cancel',{method:'POST'});for(const c of cards.value)if(c.run_id===active.value&&c.state==='started')c.state='interrupted';setRunState(active.value,'cancelled');active.value=null;controller?.abort();phase.value='回答已停止，已有文字保留为未完成'}catch(e){error.value=e.message}}
function retry(){const last=[...(conversation.value?.messages||[])].reverse().find(m=>m.role==='user');if(last){text.value=last.text;error.value='请核对问题后点击发送，明确启动新一次回答';active.value=null}}
async function upload(event){const file=event.target.files[0];if(!file)return;error.value='';if(file.size>5*1024*1024||!['image/jpeg','image/png'].includes(file.type)){error.value='请选择不超过5MiB的JPEG/PNG照片';return}try{const body=new FormData();body.append('file',file);attachment.value=await props.api('/student/attachments',{method:'POST',body});attachmentConfirmed.value=false;attachmentText.value='';if(preview.value)URL.revokeObjectURL(preview.value);const blob=await props.api('/student/attachments/'+attachment.value.attachment_id+'/preview',{responseType:'blob'});if(!alive)return;preview.value=URL.createObjectURL(blob);await refreshAttachment();clearInterval(poll);poll=setInterval(refreshAttachment,1500)}catch(e){if(alive)error.value=e.message}}
async function refreshAttachment(){if(!attachment.value)return;try{const row=await props.api('/student/attachments/'+attachment.value.attachment_id);if(!alive)return;attachment.value=row;if(row.state!=='pending'){clearInterval(poll);attachmentText.value=row.text;if(row.error)error.value=row.error+'；也可人工填写照片文字并确认'}}catch(e){if(alive)error.value=e.message}}
async function confirmAttachment(){try{attachment.value=await props.api('/student/attachments/'+attachment.value.attachment_id,{method:'PATCH',body:{text:attachmentText.value,confirmed:true,expected_revision:attachment.value.revision}});attachmentConfirmed.value=true}catch(e){error.value=e.message}}
function removeAttachment(){clearInterval(poll);attachment.value=null;attachmentText.value='';attachmentConfirmed.value=false;if(preview.value)URL.revokeObjectURL(preview.value);preview.value=''}
async function rename(row){const title=window.prompt('为对话取一个标题',row.title);if(!title?.trim())return;try{await props.api('/student/conversations/'+row.conversation_id,{method:'PATCH',body:{title:title.trim()}});await histories()}catch(e){error.value=e.message}}
async function remove(row){if(!window.confirm('删除此对话？它将从历史列表移除。'))return;try{await props.api('/student/conversations/'+row.conversation_id,{method:'DELETE'});if(conversation.value?.conversation_id===row.conversation_id){++version;controller?.abort();conversation.value=null;active.value=null;cards.value=[];locationState(null)}await histories()}catch(e){error.value=e.message}}
function guard(e){if((text.value.trim()||attachment.value&&!attachmentConfirmed.value)&&!window.confirm('消息尚未发送，放弃本地输入并离开？'))e.preventDefault()}
function unload(e){if(text.value.trim()||attachment.value&&!attachmentConfirmed.value){e.preventDefault();e.returnValue=''}}
function showDrawer(event){drawerTrigger=event.currentTarget;drawer.value=true;nextTick(()=>drawerElement.value?.querySelector('button')?.focus())}
function closeDrawer(){drawer.value=false;nextTick(()=>drawerTrigger?.focus())}
watch(()=>props.embedded?null:props.route.query.get('conversation'),id=>{if(id&&Number(id)!==conversation.value?.conversation_id)open(Number(id))})
onMounted(async()=>{window.addEventListener('practice-navigation',guard);window.addEventListener('beforeunload',unload);try{await histories();caps.value=await props.api('/student/capabilities');const id=props.embedded?null:props.route.query.get('conversation');if(id)await open(Number(id))}catch(e){if(alive)error.value=e.message}})
onBeforeUnmount(()=>{alive=false;++version;++opening;controller?.abort();clearInterval(poll);if(preview.value)URL.revokeObjectURL(preview.value);window.removeEventListener('practice-navigation',guard);window.removeEventListener('beforeunload',unload)})
</script>
<template><section class="student-chat"><div class="student-toolbar"><button v-if="embedded" class="secondary" @click="emit('close')">返回答题</button><button class="secondary" @click="showDrawer">对话历史</button><button class="primary" @click="create">新建对话</button><button v-if="conversation?.messages.length" class="secondary" :disabled="busy||!!active" @click="summarize">总结本次辅导</button><span class="muted small">先想一想，再一起弄懂。</span></div><p v-if="caps&&!caps.llm" class="student-card">AI服务尚未配置，仍可使用练习和复习；当前不会生成模拟回复。</p><p v-if="error" role="alert" class="student-error">{{error}} <button v-if="active" @click="connect({run_id:active,state:'running'})">重新连接</button><button @click="retry">核对原问题并重试</button></p>
<div class="chat-feed" ref="feed" aria-live="polite"><div v-if="!conversation?.messages.length" class="chat-welcome"><p class="student-kicker">YOUR CHEMISTRY COMPANION</p><h2>遇到不懂的地方？<br>我们一步一步来。</h2><p>描述你的思路，我会用提示帮助你自己找到答案。</p><div class="chat-shortcuts"><button v-for="item in shortcuts" :key="item" @click="text=item">{{item}}</button></div></div><article v-for="message in conversation?.messages||[]" :key="message.message_id" :class="['chat-bubble',message.role]"><small>{{message.role==='user'?'你':'AI助教 · 供学习参考'}}</small><div v-if="message.text" class="formula-text" v-html="render(message.text)"></div><p v-else>{{emptyMessage(message)}}</p></article><template v-for="(card,i) in cards" :key="card.key||i"><StudentToolCard v-if="card.tool_call_id" :card="card" @navigate="emit('navigate',$event)" /><section v-else :key="i" class="student-card"><template v-if="card.kind==='navigate'"><p>你可以继续前往学习页面。</p><button class="secondary" @click="emit('navigate',card.path)">{{card.label}} →</button></template><template v-else><strong>{{card.title}}</strong><p>{{card.guidance}}</p><ul v-if="card.sources"><li v-for="source in card.sources.items" :key="source.url"><a :href="source.url" target="_blank" rel="noopener noreferrer">{{source.title}}</a><p><span v-html="render(source.snippet)"></span></p></li></ul><small v-if="card.sources">检索于{{card.sources.retrieved_at}}</small></template></section></template></div>
<p class="muted small" role="status">{{phase}}</p><section v-if="attachment" class="student-card"><h3>核对照片文字</h3><img v-if="preview" :src="preview" alt="你上传的题目照片" style="max-width:100%;max-height:250px;object-fit:contain"><p v-if="attachment.state==='pending'">正在识别，未识别不代表答错。</p><label>照片文字<textarea v-model="attachmentText" :disabled="attachment.state==='pending'" @input="attachmentConfirmed=false"></textarea></label><button class="secondary" :disabled="attachment.state==='pending'||!attachmentText.trim()" @click="confirmAttachment">{{attachmentConfirmed?'文字已确认':'我已核对，确认文字'}}</button><button class="secondary" @click="removeAttachment">移除本次附件</button></section>
<form class="chat-input" @submit.prevent="send"><label class="chat-file">照片<input type="file" accept="image/jpeg,image/png" aria-label="上传题目照片" @change="upload"></label><label class="chat-text">你的问题<textarea v-model="text" maxlength="8000" placeholder="例如：我知道n=m/M，但不确定怎么代入…" rows="2" @keydown.ctrl.enter.prevent="send"></textarea></label><button v-if="active" type="button" class="secondary" @click="stop">停止回答</button><button v-else class="primary" :disabled="busy||!text.trim()||attachment&&!attachmentConfirmed">{{busy?'发送中…':'发送'}}</button></form><p class="muted small">照片仅本人可见；识别文字需先核对。助教不会代替教师批改，输入支持化学式。</p>
<div v-if="drawer" class="chat-mask" @click.self="closeDrawer" @keydown.esc="closeDrawer"><aside v-dialog-focus="drawerTrigger" ref="drawerElement" role="dialog" aria-modal="true" aria-label="对话历史" tabindex="-1"><button class="secondary" @click="closeDrawer">关闭历史</button><h2>学习中的问题</h2><p v-if="!history.length">还没有历史对话。</p><article v-for="row in history" :key="row.conversation_id"><button class="student-link" @click="open(row.conversation_id)">{{row.title}}</button><button class="text-button" @click="rename(row)">重命名</button><button class="text-button" @click="remove(row)">删除对话</button></article><button v-if="history.length<historyTotal" class="secondary" @click="histories(true)">加载更多对话</button></aside></div>
</section></template>
<style scoped>
.student-chat{min-width:0}
.chat-feed{max-height:62dvh;min-height:260px;overflow:auto;overscroll-behavior:contain;padding:12px 4px 20px}
.chat-welcome{max-width:800px;margin:0 auto;padding:14px 0}
.chat-welcome h2{font-size:var(--page-title-size);line-height:1.4}
.chat-shortcuts{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}
.chat-shortcuts button{border:1px solid #dbe6e5;background:#fff;border-radius:24px;padding:9px 14px;color:#0d7377}
.chat-bubble{width:fit-content;max-width:min(92%,900px);min-width:0;border-radius:12px;padding:14px 18px;margin:0 0 18px;overflow-wrap:anywhere}
.chat-bubble.user{max-width:min(82%,600px);background:#fff;border:1px solid #e5e7eb;margin-left:auto}
.chat-bubble.assistant{background:#e0f2f1}
.chat-bubble small{display:block;font-size:11px;color:#526c6d;margin-bottom:6px}
.chat-bubble .formula-text{white-space:normal;line-height:1.8}
.chat-bubble :deep(table){display:block;max-width:100%;overflow:auto;border-collapse:collapse;margin:12px 0}
.chat-bubble :deep(td),.chat-bubble :deep(th){border:1px solid #b9cccf;padding:6px 10px}
.chat-bubble :deep(pre){max-width:100%;white-space:pre-wrap;overflow-wrap:anywhere}
.chat-bubble :deep(.katex-display){max-width:100%;overflow-x:auto;overflow-y:hidden;padding:2px 0}
.chat-bubble :deep(p+p){margin-top:.8em}
.chat-bubble :deep(ul),.chat-bubble :deep(ol){padding-left:22px}
.chat-input{display:flex;align-items:flex-end;gap:10px;width:100%;max-width:800px;margin:0 auto;background:#fff;padding:12px 14px;border:1px solid #e5e7eb;border-radius:12px}
.chat-input:focus-within{border-color:#00214770}
.chat-text{flex:1;min-width:0;font-size:12px}
.chat-text textarea{resize:vertical;max-height:160px;min-height:52px;border:0;box-shadow:none;padding:6px 0}
.chat-file{font-size:12px;max-width:80px;position:relative;min-height:44px;display:grid;place-items:center;border:1px solid #dbe6e5;border-radius:8px;padding:10px}
.chat-file input{position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%}
.chat-file:focus-within{outline:3px solid #0d7377}
.chat-input+p{max-width:800px;margin:8px auto 0;line-height:1.6}
.chat-mask{position:fixed;inset:0;background:#00214755;z-index:60}
.chat-mask aside{width:min(340px,90vw);height:100%;background:#faf8f5;overflow:auto;padding:20px}
.chat-mask article{margin:16px 0}
.chat-mask .student-link{width:100%}
@media(max-width:430px){.chat-input{gap:6px;padding:10px}.chat-file{max-width:56px}.chat-file input{max-width:56px}.chat-input button{padding:10px}.chat-bubble{max-width:96%;padding:12px 14px}.chat-bubble.user{max-width:90%}.chat-feed{padding-inline:0}.chat-input+p{font-size:11px}}
</style>
