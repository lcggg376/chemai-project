<script setup>
import {ref,onMounted,onBeforeUnmount,computed} from 'vue'
const props=defineProps({api:Function,profile:Object,due:Number,unread:Number}),emit=defineEmits(['logout','navigate'])
const stats=ref(null),statsError=ref('')
const current=ref(''),password=ref(''),confirmation=ref(''),error=ref(''),notice=ref(''),busy=ref(false),bindings=ref([]),invitation=ref(null),now=ref(Date.now())
const bindingsLoading=ref(true),bindingsError=ref('')
let bindingsGeneration=0
let alive=true,timer
const dirty=computed(()=>!!(current.value||password.value||confirmation.value))
const remaining=computed(()=>invitation.value?Math.max(0,Math.ceil((new Date(invitation.value.expires_at).getTime()-now.value)/1000)):0)
async function load(){
 const version=++bindingsGeneration
 bindingsLoading.value=true;bindingsError.value=''
 try{const data=await props.api('/student/family/bindings');if(alive&&version===bindingsGeneration)bindings.value=data.items}
 catch(e){if(alive&&version===bindingsGeneration)bindingsError.value=e.message}
 finally{if(alive&&version===bindingsGeneration)bindingsLoading.value=false}
}
async function loadStats(){statsError.value='';try{const data=await props.api('/student/home');if(alive)stats.value=data}catch(e){if(alive)statsError.value=e.message}}
async function act(fn){if(busy.value)return;busy.value=true;error.value='';notice.value='';try{await fn()}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
async function changePassword(){await act(async()=>{if(password.value!==confirmation.value)throw Error('两次新密码不一致');await props.api('/student/me/password',{method:'POST',body:{current_password:current.value,new_password:password.value,confirmation:confirmation.value}});current.value=password.value=confirmation.value='';emit('logout','密码已更新，请使用新密码重新登录')})}
async function invite(){await act(async()=>{const data=await props.api('/student/family/invitations',{method:'POST'});if(alive)invitation.value=data})}
async function unbind(binding){if(!window.confirm('解除后该家长账号将不能再查看你的学习摘要。确认？'))return;await act(async()=>{await props.api('/student/family/bindings/'+binding.binding_id,{method:'DELETE'});notice.value='已解除授权，历史记录保留';await load()})}
function guard(e){if(dirty.value&&!window.confirm('密码尚未提交，放弃填写并离开？'))e.preventDefault()}
function unload(e){if(dirty.value){e.preventDefault();e.returnValue=''}}
async function copy(){try{await navigator.clipboard.writeText(invitation.value.code);notice.value='已复制，仅分享给你信任的家长'}catch{notice.value='可选中邀请码手动复制'}}
onMounted(()=>{load();loadStats();timer=setInterval(()=>now.value=Date.now(),1000);window.addEventListener('practice-navigation',guard);window.addEventListener('beforeunload',unload)})
onBeforeUnmount(()=>{alive=false;clearInterval(timer);invitation.value=null;window.removeEventListener('practice-navigation',guard);window.removeEventListener('beforeunload',unload)})
</script>
<template><section class="student-settings"><p class="student-kicker">MY SPACE</p><h1>我的学习空间</h1><section class="student-card"><h2>{{profile?.display_name}}</h2><p>{{profile?.class_name}} · {{profile?.username}}</p><div class="student-links"><button class="student-link" @click="emit('navigate','/student/messages')">消息中心 {{unread?'（'+unread+'条未读）':''}} →</button><button class="student-link" @click="emit('navigate','/student/exams')">我的考试 →</button><button class="student-link" @click="emit('navigate','/student/report')">学情报告 →</button><button class="student-link" @click="emit('navigate','/student/review?from=me')">到期复习 {{due==null?'':due}} →</button><button class="student-link" @click="emit('navigate','/student/report?view=plan')">学习计划 →</button></div></section>
<section class="student-card"><h2>我的学习足迹</h2><p v-if="statsError" role="alert">{{statsError}} <button @click="loadStats">重试学习统计</button></p><p v-else-if="!stats" role="status">正在读取学习统计…</p><p v-else>累计学习{{stats.learning_days}}天 · 连续{{stats.streak}}天 · 正式完成{{stats.completed_sessions}}份练习</p><small class="muted">按北京时间正式练习完成日去重；聊天、草稿和待复核不计入。</small></section><p v-if="error" role="alert" class="student-error">{{error}}</p><p v-if="notice" role="status" class="student-card">{{notice}}</p>
<section class="student-card"><h2>修改密码</h2><p class="muted small">12–128个字符。修改成功后，所有已登录设备都需要重新登录。</p><form @submit.prevent="changePassword"><label>当前密码<input v-model="current" type="password" autocomplete="current-password" required maxlength="128"></label><label>新密码<input v-model="password" type="password" autocomplete="new-password" required minlength="12" maxlength="128"></label><label>确认新密码<input v-model="confirmation" type="password" autocomplete="new-password" required minlength="12" maxlength="128"></label><button class="primary" :disabled="busy">修改密码并重新登录</button></form><p class="muted small">忘记当前密码？请联系学校重置。</p></section>
<section class="student-card"><h2>家长绑定</h2><p class="muted small">由你决定谁能查看学习摘要。此操作是账号授权，不代表已核验法定监护身份；不开放你的助教聊天和账号设置。</p><button class="primary" :disabled="busy" @click="invite">{{invitation?'重新生成，旧码失效':'生成一次性邀请码'}}</button><div v-if="invitation" style="margin-top:16px"><template v-if="remaining"><label>一次性邀请码<input :value="invitation.code" readonly style="letter-spacing:8px;font-size:24px" aria-label="一次性邀请码"></label><p>剩余{{remaining}}秒，刷新不再显示此明文。</p><button class="secondary" @click="copy">复制邀请码</button></template><p v-else>邀请码已过期，请重新生成。</p></div><p><a href="/parent/login" target="_blank" rel="noopener">家长登录 / 邀请码注册入口 ↗</a></p><p v-if="bindingsLoading" role="status">正在加载授权关系…</p><div v-else-if="bindingsError" role="alert"><p>{{bindingsError}}</p><button class="secondary" @click="load">重试加载授权关系</button></div><template v-else><p v-if="!bindings.length" class="muted">尚未绑定家长账号。</p><div v-for="binding in bindings" :key="binding.binding_id" class="student-toolbar"><span>{{binding.name}} {{binding.contact||''}} · {{binding.status==='active'?'已授权':'已解除或待确认'}}</span><button v-if="binding.status==='active'" class="secondary" :disabled="busy" @click="unbind(binding)">解除授权</button></div></template></section>
<section v-if="profile?.legacy_plan" class="student-card"><h2>历史学习计划</h2><p class="muted small">{{profile.legacy_plan_source}}，只读保留，不替换当前个人计划。</p><h3>{{profile.legacy_plan.title}}</h3><ul><li v-for="task in profile.legacy_plan.daily_tasks" :key="task.day">第{{task.day}}天 · {{task.topic}} · {{task.exercise_count}}题</li></ul></section>
<button class="secondary" @click="emit('logout')">退出当前账号</button></section></template>
<style scoped>form,label{display:grid;gap:6px}label>input{margin-top:0}form{gap:12px}
.student-settings>.student-card{overflow-wrap:anywhere}
.student-settings>button{justify-self:start}
.student-settings form>.primary{justify-self:start}
@media(min-width:1000px){
 .student-settings{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
 .student-settings>p,.student-settings>h1,.student-settings>button{grid-column:1/-1;margin:0}
 .student-settings>.student-kicker{margin-bottom:-6px}
 .student-settings>.student-card{margin:0}
}

</style>
