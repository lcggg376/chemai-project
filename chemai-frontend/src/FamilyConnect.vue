<script setup>
import {ref,onMounted,onBeforeUnmount,watch} from 'vue'
const props=defineProps({api:Function,user:Object}),emit=defineEmits(['logout','updated'])
const code=ref(''),relation=ref('other'),rows=ref([]),error=ref(''),notice=ref(''),busy=ref(false),summary=ref(null)
const bindingsLoading=ref(true),bindingsError=ref('')
let bindingsGeneration=0
let alive=true,key=crypto.randomUUID()
watch(code,()=>key=crypto.randomUUID())
async function load(){
 const version=++bindingsGeneration
 bindingsLoading.value=true;bindingsError.value=''
 try{const data=await props.api('/family/bindings');if(alive&&version===bindingsGeneration)rows.value=data.items}
 catch(e){if(alive&&version===bindingsGeneration)bindingsError.value=e.message}
 finally{if(alive&&version===bindingsGeneration)bindingsLoading.value=false}
}
async function act(fn){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
async function redeem(){await act(async()=>{await props.api('/family/bindings/redeem',{method:'POST',body:{code:code.value.toUpperCase(),relation:relation.value,request_key:key}});code.value='';notice.value='已完成账号授权';await load();if(alive)emit('updated')})}
async function unbind(row){if(!window.confirm('确认解除这个账号授权？'))return;await act(async()=>{await props.api('/family/bindings/'+row.binding_id,{method:'DELETE'});summary.value=null;await load();if(alive)emit('updated')})}
onMounted(()=>{if(props.user.role==='parent')load()});onBeforeUnmount(()=>alive=false)
</script>
<template><section class="family-connect"><p class="student-kicker">FAMILY CONNECTION</p><h1>连接家长账号</h1><template v-if="user.role==='parent'"><p>使用学生主动分享的一次性邀请码完成授权。可使用学校账号，或凭学生有效邀请码注册家长账号。</p><p v-if="error" class="student-error" role="alert">{{error}}</p><p v-if="notice" role="status">{{notice}}</p><form class="student-card" @submit.prevent="redeem"><label>学生分享的邀请码<input v-model="code" maxlength="6" minlength="6" required autocomplete="off" placeholder="6位字母数字"></label><label>与学生关系<select v-model="relation"><option value="father">父亲</option><option value="mother">母亲</option><option value="other">其他家长账号</option></select></label><button class="primary" :disabled="busy">确认绑定</button></form><section class="student-card"><h2>我的授权关系</h2><p v-if="bindingsLoading" role="status">正在加载授权关系…</p><div v-else-if="bindingsError" role="alert"><p>{{bindingsError}}</p><button class="secondary" @click="load">重试加载授权关系</button></div><template v-else><p v-if="!rows.length">尚未绑定，请向学生获取邀请码。</p><article v-for="row in rows" :key="row.binding_id"><h3>{{row.name}} · {{row.status==='active'?'已授权':'未授权'}}</h3><template v-if="row.status==='active'"><button class="secondary" :disabled="busy" @click="act(async()=>{const data=await api('/family/children/'+row.student_id+'/summary');if(alive)summary=data})">查看学习摘要</button><button class="secondary" :disabled="busy" @click="unbind(row)">解除绑定</button></template></article><div v-if="summary"><h3>正式学习摘要</h3><p>已完成{{summary.completed_sessions}}份练习 · 累计学习{{summary.learning_days}}天 · {{summary.pending_count}}题待复核</p></div></template></section></template><p v-else>此入口仅供已有家长账号使用。当前角色不是家长，请切换账号。</p><button class="secondary" @click="emit('logout')">退出 / 切换账号</button><p><a href="/parent/overview">打开家长空间</a></p><p><a href="/student/login">返回学生入口</a></p></section></template>
<style scoped>.family-connect{max-width:600px;margin:auto;padding:20px 16px}form,label{display:grid;gap:12px}form{gap:14px}</style>
