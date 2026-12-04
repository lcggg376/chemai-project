<script setup>
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import FormulaField from './FormulaField.vue'
import {workbenchTab,workbenchURL} from './workbenchRoutes.js'
import {createApiClient} from './apiClient.js'
import { ref, computed, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { render } from './formula.js'
import BankManager from './BankManager.vue'
import DiagnosisWorkbench from './DiagnosisWorkbench.vue'
import PracticeWorkbench from './PracticeWorkbench.vue'
import ReviewWorkbench from './ReviewWorkbench.vue'
import AnalyticsWorkbench from './AnalyticsWorkbench.vue'
import WarningCenter from './WarningCenter.vue'
import TeacherChat from './TeacherChat.vue'
import ExamList from './ExamList.vue'
import TeacherAnnouncements from './TeacherAnnouncements.vue'
import {defineAsyncComponent} from 'vue'
const OCRWorkbench=defineAsyncComponent(()=>import('./OCRWorkbench.vue'))
import {startWarningBadge} from './warningBadge.js'
import {studentRoute} from './studentRoutes.js'

import 'katex/dist/katex.min.css'
const navOpen=ref(false), navTrigger=ref(null)
async function toggleNavigation(){navOpen.value=!navOpen.value;if(navOpen.value){await nextTick();document.getElementById('teacher-sidebar')?.querySelector('a,button')?.focus()}}
function closeNavigation(){navOpen.value=false;navTrigger.value?.focus()}
function sidebarKey(event){
 if(event.key==='Escape'){closeNavigation();return}
 if(event.key!=='Tab'||!navOpen.value)return
 const nodes=[...event.currentTarget.querySelectorAll('a,button:not(:disabled)')].filter(n=>n.getClientRects().length)
 const first=nodes[0],last=nodes.at(-1)
 if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus()}
 else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus()}
}
const reviewDue=ref(0)
const warningCount=ref(null),warningBadgeError=ref(false)
let warningBadge

onBeforeUnmount(()=>warningBadge?.stop())
let badgeVersion=0
async function refreshReviewBadge(){const v=++badgeVersion;if(user.value?.role!=='student'){reviewDue.value=0;return}try{const data=await api('/review/summary');if(v===badgeVersion&&user.value?.role==='student')reviewDue.value=data.due}catch{}}
window.addEventListener('focus',refreshReviewBadge)
window.addEventListener('review-updated',refreshReviewBadge)
const badgeTimer=setInterval(refreshReviewBadge,30000)
onBeforeUnmount(()=>{clearInterval(badgeTimer);window.removeEventListener?.('focus',refreshReviewBadge);window.removeEventListener?.('review-updated',refreshReviewBadge)})
function authoringMode(input){const value=new URL(input,'https://workbench.local').searchParams.get('mode');return ['manual','ocr'].includes(value)?value:'ai'}
const token = ref(sessionStorage.getItem('chemai_token') || '')
const user = ref(null), username = ref(''), password = ref(''), tab = ref(workbenchTab(location.pathname+(location.search||''),history.state)), mode = ref(authoringMode(location.pathname+(location.search||'')))
const examTabs=[{id:'create',label:'出题工作台'},{id:'bank',label:'题库管理'},{id:'past',label:'历史真题库'},{id:'exams',label:'考试列表'}]
const inExamWorkspace=computed(()=>['create','bank','past','exams','history'].includes(tab.value))
const pageTitle=computed(()=>inExamWorkspace.value?'考试工作台':({chat:'AI聊天',notifications:'班级公告',ocr:'答题卡批改',dashboard:'班级学情',warnings:'学情预警',review:'复习中心',wrong:'错题本',practice:'自适应练习',diagnosis:'障碍诊断'}[tab.value]||'教学工作空间'))
const showEditor=computed(()=>mode.value==='manual'||generated.value||!!editId.value||!!form.value.content)
watch(user,refreshReviewBadge)
watch(()=>user.value?.account_id,()=>{warningBadge?.stop();warningBadge=null;warningCount.value=null;warningBadgeError.value=false;if(user.value?.role==='teacher'&&typeof document!=='undefined')warningBadge=startWarningBadge({api,isTeacher:()=>user.value?.role==='teacher',update:state=>{warningCount.value=state.count;warningBadgeError.value=state.error}})})
const busy = ref(false), error = ref(''), notice = ref(''), banks = ref([]), rows = ref([]), total = ref(0)
const search = ref(''), filterDifficulty = ref(''), filterSource = ref(''), page = ref(0), listBusy = ref(false)
const bankName = ref(''), report = ref(null), reviewed = ref(false), editId = ref(null), draftToken = ref(null)
const preview = ref(false), deleteTarget = ref(null), generated = ref(false), dirty = ref(false)
const topic = ref(''), aiDifficulty = ref('medium'), aiType = ref('choice')
const labels = {easy:'基础',medium:'中等',hard:'较难',competition:'竞赛'}
const types = {choice:'单项选择题',fill_blank:'填空题',calculation:'计算题',experiment:'实验题'}
const statuses = {passed:'通过',warning:'需复核',blocked:'已拦截'}
const dimensions = {coefficient:'系数配平',condition:'反应条件',product:'产物稳定性',structure:'分子结构'}
const blank = () => ({content:'',question_type:'choice',options:['','','',''],answer:'A',analysis:'',difficulty:'medium',tags:'',bank_id:''})
const form = ref(blank()), savedStem = ref(null)
const discardPrompt=ref('')
let discardResolve
function askDiscard(message){if(!dirty.value)return Promise.resolve(true);discardPrompt.value=message;return new Promise(resolve=>{discardResolve=resolve})}
function answerDiscard(answer){discardPrompt.value='';const resolve=discardResolve;discardResolve=null;resolve?.(answer)}
let toastTimer, listVersion = 0
function tell(message) { notice.value=message; clearTimeout(toastTimer); toastTimer=setTimeout(()=>notice.value='',3500) }
let accountGeneration=0,appAlive=true
onBeforeUnmount(()=>{appAlive=false;accountGeneration++})
const api=createApiClient({fetch,getSession:()=>({token:token.value,version:accountGeneration}),
 isCurrent:s=>appAlive&&s.version===accountGeneration&&s.token===token.value,
 onUnauthorized:()=>{accountGeneration++;token.value='';user.value=null;sessionStorage.removeItem('chemai_token');form.value=blank();dirty.value=false;rows.value=[];banks.value=[];report.value=null;reviewed.value=false;editId.value=null;draftToken.value=null;generated.value=false;preview.value=false},
 onDetail:detail=>{if(detail?.audit_report)report.value=detail.audit_report},
 errorMessage:(path,status,detail)=>typeof detail==='string'?detail:detail?.message||(status===422?(path.startsWith('/diagnosis')?'请检查诊断类型、原因与阈值（1–20整数）':'请检查必填字段、选项和知识点标签'):'请求失败，请稍后重试')
})
async function perform(fn) { if(busy.value)return; busy.value=true; error.value=''; try {await fn()} catch(e){error.value=e.message} finally{busy.value=false} }
async function loadIdentity() { user.value=await api('/auth/me'); if(user.value.role==='teacher'){await loadBanks();if(tab.value==='history')await loadList()}else if(user.value.role==='student'){dirty.value=false;if(window.location?.assign){window.location.assign(studentRoute(location.pathname+(location.search||'')).url);return}if(!['practice','diagnosis','wrong','review'].includes(tab.value))tab.value='diagnosis'}else throw new Error('请使用教师或学生账号进入诊断与练习页面') }
async function login() { await perform(async()=>{ const data=await api('/auth/login',{method:'POST',body:new URLSearchParams({username:username.value,password:password.value})}); token.value=data.access_token;sessionStorage.setItem('chemai_token',token.value);password.value='';await loadIdentity() }) }
async function logout() {if(!window.dispatchEvent(new Event('practice-navigation',{cancelable:true})))return;if(!await askDiscard('当前有未保存的草稿，确认退出？'))return;accountGeneration++;token.value='';user.value=null;sessionStorage.removeItem('chemai_token');rows.value=[];form.value=blank();dirty.value=false;report.value=null;editId.value=null;draftToken.value=null;generated.value=false;error.value=''}
async function loadBanks() { let offset=0, all=[]; while(true){const data=await api('/banks?limit=100&offset='+offset);all.push(...data.items);if(all.length>=data.total)break;offset+=100}banks.value=all;if(!form.value.bank_id&&all.length)form.value.bank_id=all[0].bank_id }
async function refreshBanks(){try{await loadBanks()}catch(e){error.value=e.message}}
async function createBank(){await perform(async()=>{if(!bankName.value.trim())throw new Error('请输入题库名称');const bank=await api('/banks',{method:'POST',body:JSON.stringify({name:bankName.value.trim()})});banks.value.push(bank);form.value.bank_id=bank.bank_id;bankName.value='';tell('题库已创建')})}
function payload(){return {content:form.value.content,question_type:form.value.question_type,options:form.value.question_type==='choice'?form.value.options:null,answer:form.value.answer,analysis:form.value.analysis,difficulty:form.value.difficulty,knowledge_points:form.value.tags.split(/[,，、\n]/).map(x=>x.trim()).filter(Boolean)}}
function valid(){const p=payload();if(!p.content.trim()||!p.answer.trim()||!p.knowledge_points.length)throw new Error('请填写题干、答案和至少一个知识点标签');if(p.question_type==='choice'&&p.options.some(x=>!x.trim()))throw new Error('请填写全部四个选项');return p}
async function audit(){await perform(async()=>{const data=valid();const snapshot=JSON.stringify(data);const result=await api('/workbench/audit',{method:'POST',body:JSON.stringify(data)});if(snapshot!==JSON.stringify(payload()))throw new Error('题目已变更，请重新审核');report.value=result;reviewed.value=false})}
async function save(){await perform(async()=>{
  const p=valid()
  if(!form.value.bank_id)throw new Error('请选择或创建目标题库')
  if(!reviewed.value)throw new Error('请先审核题目并勾选教师复核确认')
  let data
  try { data=await api('/workbench/questions'+(editId.value?'/'+editId.value:''),{method:editId.value?'PUT':'POST',body:JSON.stringify({...p,bank_id:Number(form.value.bank_id),confirm_review:reviewed.value,draft_token:draftToken.value})}) }
  catch(e){if(e.status===404){await loadBanks();form.value.bank_id=''}throw e}
  savedStem.value=p.content;form.value.visual_content=data.visual_content
  editId.value=data.question_id;dirty.value=false;tell('题目已保存入库')
})}
async function generate(){await perform(async()=>{if(!topic.value.trim())throw new Error('请输入目标知识点');if(!await askDiscard('生成新题将替换当前未保存的草稿，是否继续？'))return;const data=await api('/workbench/generate',{method:'POST',body:JSON.stringify({knowledge_points:topic.value.split(/[,，、]/).map(x=>x.trim()).filter(Boolean),difficulty:aiDifficulty.value,question_type:aiType.value})});const bank=form.value.bank_id;form.value={...data.draft,options:data.draft.options||['','','',''],tags:data.draft.knowledge_points.join('，'),bank_id:bank};editId.value=null;draftToken.value=data.draft_token;generated.value=true;preview.value=true;report.value=data.audit_report;reviewed.value=false;tell('草稿已生成，请审核修改后入库')})}
async function reset(){if(busy.value)return false;if(!await askDiscard('放弃当前未保存的修改？'))return false;const bank=form.value.bank_id;form.value={...blank(),bank_id:bank};editId.value=null;draftToken.value=null;generated.value=false;report.value=null;reviewed.value=false;error.value='';dirty.value=false;preview.value=false;return true}
async function newQuestion(){if(await reset()){mode.value='manual';tab.value='create';currentWorkbenchURL='/workbench?mode=manual';history.replaceState({...history.state,tab:'create',mode:'manual'},'',currentWorkbenchURL)}}
async function setMode(next){if(busy.value||next===mode.value)return;if(mode.value==='ocr'&&!window.dispatchEvent(new Event('practice-navigation',{cancelable:true})))return;if(!await askDiscard('切换模式将放弃未保存的草稿，是否继续？'))return;dirty.value=false;await reset();mode.value=next;currentWorkbenchURL='/workbench'+(next!=='ai'?'?mode='+next:'');history.replaceState({...history.state,tab:'create',mode:next},'',currentWorkbenchURL)}
async function edit(row){if(busy.value)return;if(!await askDiscard('放弃当前未保存的修改并编辑此题？'))return;form.value={...row,options:row.options?.map(x=>x.text)||['','','',''],tags:row.knowledge_points.join('，'),bank_id:row.bank_id||''};savedStem.value=row.content;editId.value=row.question_id;draftToken.value=null;generated.value=row.source==='ai';report.value=row.audit_report;reviewed.value=false;mode.value='manual';tab.value='create';dirty.value=false;preview.value=false}
async function loadList(){const version=++listVersion;listBusy.value=true;error.value='';try {const params=new URLSearchParams({q:search.value,difficulty:filterDifficulty.value,source:filterSource.value,offset:page.value*20,limit:20});for(const [k,v]of [...params])if(v==='')params.delete(k);const data=await api('/workbench/questions?'+params);if(version===listVersion){rows.value=data.items;total.value=data.total}}catch(e){if(version===listVersion)error.value=e.message}finally{if(version===listVersion)listBusy.value=false}}
async function remove(){await perform(async()=>{await api('/workbench/questions/'+deleteTarget.value.question_id,{method:'DELETE'});deleteTarget.value=null;if(rows.value.length===1&&page.value>0)page.value--;else await loadList();tell('题目已删除')})}
let restoringHistory=false,revertingPractice=false
let currentWorkbenchURL=location.pathname+(location.search||'')
history.replaceState({...history.state,tab:tab.value},'',currentWorkbenchURL)
watch(tab,(next,old)=>{
 navOpen.value=false
 if(revertingPractice)return
 if((['practice','wrong','review','warnings','ocr'].includes(old)||(old==='create'&&mode.value==='ocr'))&&!window.dispatchEvent(new Event('practice-navigation',{cancelable:true}))){
  revertingPractice=true;tab.value=old;revertingPractice=false
  if(restoringHistory)history.pushState({tab:old},'',currentWorkbenchURL)
  return
 }
 if(user.value?.role==='student'&&!['diagnosis','practice','wrong','review'].includes(next)){
  tab.value='diagnosis';currentWorkbenchURL=workbenchURL('diagnosis','student')
  history.replaceState({tab:'diagnosis'},'',currentWorkbenchURL);return
 }
 if(!restoringHistory){currentWorkbenchURL=workbenchURL(next,user.value?.role)+(next==='create'&&mode.value!=='ai'?'?mode='+mode.value:'');history.pushState({tab:next,mode:mode.value},'',currentWorkbenchURL)}
},{flush:'sync'})
window.addEventListener('popstate',event=>{
 restoringHistory=true
 try{
  const targetURL=location.pathname+(location.search||''),next=workbenchTab(targetURL,event.state),nextMode=authoringMode(targetURL)
  if(tab.value==='create'&&next==='create'&&mode.value==='ocr'&&nextMode!=='ocr'&&!window.dispatchEvent(new Event('practice-navigation',{cancelable:true}))){history.pushState({tab:'create',mode:mode.value},'',currentWorkbenchURL);return}
  tab.value=next
  if(tab.value===next){if(next==='create')mode.value=nextMode;currentWorkbenchURL=targetURL}
 }
 finally{restoringHistory=false}
})
watch([tab,page],()=>{if(tab.value==='history'&&user.value?.role==='teacher')loadList()})
watch([search,filterDifficulty,filterSource],()=>{if(page.value)page.value=0;else if(tab.value==='history')loadList()})
watch(()=>JSON.stringify(payload()),()=>{dirty.value=true;report.value=null;reviewed.value=false},{flush:'sync'})
const canSave=computed(()=>reviewed.value&&report.value&&report.value.overall!=='blocked'&&!busy.value)
function date(s){return new Date(s).toLocaleString('zh-CN',{hour12:false})}
onMounted(async()=>{if(token.value)await perform(loadIdentity)})
window.addEventListener('beforeunload',e=>{if(dirty.value){e.preventDefault();e.returnValue=''}})
</script>

<template>
  <div v-if="!user || !['teacher','student'].includes(user.role)" class="login-shell">
    <div class="login-brand"><div class="brand-mark">C<span>AI</span></div><p>CHEMAI · TEACHER STUDIO</p><h1>把教学灵感，<br>变成一道好题。</h1><p>从知识点到题目，从草稿到入库。<br>让每一次出题，都有据可循。</p><div class="molecule">H₂ + O₂ → H₂O</div></div>
    <form class="login-card" @submit.prevent="login"><span class="eyebrow">教师工作空间</span><h2>登录 ChemAI</h2><p class="muted">教师可进入教学工作台，学生可查看本人的诊断报告</p><label>账号<input v-model="username" autocomplete="username" required placeholder="请输入账号"></label><label>密码<input v-model="password" type="password" autocomplete="current-password" required placeholder="请输入密码"></label><p v-if="error" class="error" role="alert">{{error}}</p><button class="primary full" :disabled="busy">{{busy?'正在登录…':'登录并进入工作台 →'}}</button><button v-if="user" type="button" class="text-button" @click="logout">退出当前账号</button><p class="small muted">账号由学校管理员创建，暂不开放自助注册。</p></form>
  </div>
  <div v-else :class="['app-shell',{'teacher-shell':user.role==='teacher','teacher-chat-shell':user.role==='teacher'&&tab==='chat'}]">
    <button v-if="navOpen&&user.role==='teacher'" class="teacher-nav-backdrop" aria-label="关闭导航" @click="closeNavigation"></button><aside tabindex="-1" id="teacher-sidebar" class="sidebar" :class="{'student-sidebar':user.role==='student','is-open':navOpen}" @keydown="sidebarKey"><a class="brand" href="/workbench"><span class="brand-mark">C<span>AI</span></span><span>ChemAI<small>智辅化学 · {{user.role==='teacher'?'教师端':'学生端'}}</small></span></a><nav class="teacher-nav" aria-label="工作空间功能"><div v-if="user.role!=='teacher'" class="nav-caption">教学工作空间</div><template v-if="user.role==='teacher'"><button :class="['nav-item',{active:tab==='chat'}]" @click="tab='chat'"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9H13a8.5 8.5 0 0 1 8 8v.5Z"/></svg>AI聊天</button><button :class="['nav-item',{active:tab==='ocr'}]" @click="tab='ocr'" title="答题卡批改"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3m13-5h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3m8 0h3a2 2 0 0 0 2-2v-3M7 8h10M7 12h10M7 16h6"/></svg>答题卡批改</button><button :class="['nav-item',{active:inExamWorkspace}]" @click="tab='create'"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4h16v16H4z M4 9h16 M9 9v11"/></svg>考试工作台</button><button :class="['nav-item',{active:tab==='dashboard'}]" @click="tab='dashboard'" title="班级学情"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20V10h4v10 M10 20V4h4v16 M16 20v-7h4v7"/></svg>班级学情</button><button :class="['nav-item',{active:tab==='warnings'}]" @click="tab='warnings'" title="学情预警"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2 21h20L12 3Z M12 9v5 M12 17h.01"/></svg>学情预警 <span v-if="warningCount||warningBadgeError" class="tag warning-count" :title="warningBadgeError?'预警数量刷新失败':'待处理预警'">{{warningBadgeError?'?':warningCount}}</span></button></template><button :class="['nav-item',{active:tab==='diagnosis'}]" @click="tab='diagnosis'"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4h16v16H4z M7 12h3l2-5 2 10 2-5h2"/></svg>障碍诊断</button><button :class="['nav-item',{active:tab==='practice'}]" @click="tab='practice'"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 4h6v4H9z M8 6H5v15h14V6h-3 M8 12h8 M8 16h5"/></svg>自适应练习</button><template v-if="user.role==='student'"><button :class="['nav-item',{active:tab==='wrong'}]" @click="tab='wrong'">错题本</button><button :class="['nav-item',{active:tab==='review'}]" @click="tab='review'">复习中心 <span v-if="reviewDue" class="tag review-due-badge">{{reviewDue}}</span></button></template><button v-if="user.role==='teacher'" :class="['nav-item',{active:tab==='notifications'}]" @click="tab='notifications'"><svg class="teacher-nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5h16v12H8l-4 4V5Z M8 9h8 M8 13h5"/></svg>班级公告</button></nav><div v-if="user.role==='teacher'&&tab==='chat'" id="teacher-chat-sidebar" class="teacher-chat-sidebar-slot"></div><div v-if="user.role!=='teacher'" class="sidebar-note"><span class="atom">⚗</span><strong>学术严谨，灵感自由</strong><p>AI 提供草稿，教师把关质量。<br>每一道好题，都值得认真打磨。</p></div><div class="profile"><span class="avatar">{{user.role==='teacher'?'师':'生'}}</span><span>{{user.username}}<small>{{user.role==='teacher'?'教师账号':'学生账号'}}</small></span><button class="logout" @click="logout" title="退出登录">退出</button></div></aside>
    <div class="workspace"><header class="topbar"><button v-if="user.role==='teacher'" ref="navTrigger" class="teacher-menu-toggle" aria-label="展开导航" :aria-expanded="navOpen" aria-controls="teacher-sidebar" @click="toggleNavigation"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button><span>ChemAI <span class="slash">/</span> 教学工作空间 <span class="slash">/</span> <strong>{{pageTitle}}</strong></span><span class="session"><i></i> {{user.role==='teacher'?'教师工作空间':'学生学习空间'}}</span></header>
      <main :class="{'teacher-chat-page':tab==='chat','analytics-page':tab==='dashboard'}"><div v-if="tab!=='chat'" class="page-heading"><h1>{{pageTitle}}</h1><button v-if="tab==='bank'||tab==='history'" class="secondary" @click="newQuestion">＋ 手动创建题目</button></div>
      <nav v-if="inExamWorkspace" class="exam-tabs" aria-label="考试工作台栏目"><button v-for="item in examTabs" :key="item.id" :class="{selected:tab===item.id||(item.id==='create'&&tab==='history')}" :aria-current="tab===item.id?'page':undefined" @click="tab=item.id">{{item.label}}</button><button class="authoring-history-link" :class="{selected:tab==='history'}" @click="tab='history';page=0">出题历史</button></nav>
      <p v-if="error" class="error banner" role="alert">{{error}} <button class="text-button" @click="error=''">关闭</button></p>
      <template v-if="tab==='create'">
        <fieldset class="workbench-controls" :disabled="busy" :aria-busy="busy">
        <div class="studio-tabs" aria-label="出题方式"><button :class="{selected:mode==='ai'}" @click="setMode('ai')">AI 生成</button><button :class="{selected:mode==='manual'}" @click="setMode('manual')">手动录入</button><button :class="{selected:mode==='ocr'}" @click="setMode('ocr')">OCR 上传</button></div>
        <OCRWorkbench v-if="mode==='ocr'" :key="user.account_id+':paper-import'" :api="api" initial-purpose="question_paper" :embedded="true" />
        <template v-else>
        <section v-if="mode==='ai'" class="ai-panel"><div class="ai-intro"><span class="ai-icon">✧</span><div><h2>从一个知识点开始</h2><p>描述你的教学目标，AI 为你生成可编辑的题目草稿。</p></div><span class="tag teal">教师主导 · AI 辅助</span></div><form @submit.prevent="generate"><div class="ai-controls"><label class="topic">目标知识点<input v-model="topic" placeholder="如：氧化还原反应，电子转移" required maxlength="500"></label><label>题型<select v-model="aiType"><option v-for="(name,key) in types" :value="key">{{name}}</option></select></label><label>难度<select v-model="aiDifficulty"><option v-for="key in ['easy','medium','hard']" :value="key">{{labels[key]}}</option></select></label><button class="ai-button" :disabled="busy">{{busy?'正在处理…':'✧ 生成题目草稿'}}</button></div><div class="suggestions"><span>试试这些知识点</span><button type="button" v-for="s in ['氧化还原反应','离子反应','盐类水解']" @click="topic=s">{{s}} ↗</button></div></form></section>
        <div v-if="showEditor" class="editor-layout"><section class="editor-card"><div class="card-heading"><div><span class="section-number">01</span><h2>{{editId?'编辑题目 #'+editId:generated?'AI 题目草稿':'题目编辑器'}}</h2><span v-if="generated" class="tag teal">AI 辅助</span></div><div><button class="text-button" @click="preview=!preview">{{preview?'修改题目':'查看题目效果'}}</button><button class="text-button" :disabled="busy" @click="reset">新建 / 清空</button></div></div>
          <div v-if="preview" class="question-preview"><div class="tag">{{types[form.question_type]}} · {{labels[form.difficulty]}}</div><QuestionVisuals :stem="form.content || '填写题干后，在这里预览题目。'" :inline-illustrations="form.question_type!=='choice'&&form.content===savedStem" :content="form.visual_content" :api="api" slot="content"/><QuestionOptions v-if="form.question_type==='choice'" :options="form.options" :content="form.visual_content" :api="api"/><hr><p><b>正确答案：</b><span v-html="render(form.answer)"></span></p><div class="formula-text" v-html="render(form.analysis)"></div></div>
          <form v-else :key="draftToken||editId||'manual'" class="question-form" @submit.prevent="audit"><div class="field-row"><label>题目类型<select v-model="form.question_type"><option v-for="(name,key) in types" :value="key">{{name}}</option></select></label><label>难度等级<select v-model="form.difficulty"><option v-for="(name,key) in labels" :value="key">{{name}}</option></select></label></div><FormulaField v-model="form.content" label="题干" rows="5" required placeholder="输入完整题干…" :disabled="busy"/><div v-if="form.question_type==='choice'" class="question-options"><label class="field-title">选项 <em>*</em></label><FormulaField v-for="(_,i) in form.options" :key="i" v-model="form.options[i]" :label="'选项 '+'ABCD'[i]" rows="2" maxlength="3000" required :disabled="busy"/></div><label v-if="form.question_type==='choice'">正确答案 <em>*</em><select v-model="form.answer"><option v-for="s in 'ABCD'" :value="s">{{s}}</option></select></label><FormulaField v-else v-model="form.answer" label="正确答案" rows="3" required :disabled="busy"/><FormulaField v-model="form.analysis" label="题目解析" rows="3" placeholder="写下解题思路、关键步骤及易错点…" :disabled="busy"/><label>知识点标签 <em>*</em><input v-model="form.tags" required placeholder="输入知识点，以逗号分隔，如：氧化还原反应，电子转移" maxlength="2000"></label><button type="submit" class="secondary" :disabled="busy">{{busy?'正在处理…':'运行四维审核 →'}}</button></form>
        </section>
        <aside class="review-column"><section class="review-card"><div class="card-heading"><div><span class="section-number">02</span><h2>四维安全审核</h2></div><span :class="['tag',report?.overall||'neutral']">{{report?statuses[report.overall]:'待审核'}}</span></div><p class="muted small">每次修改后需重新审核，保存时服务端再次校验。</p><div class="audit-dimension" v-for="(name,key) in dimensions"><span :class="['audit-icon',report?.[key]?.status]">{{!report?'·':report[key].status==='passed'?'✓':report[key].status==='blocked'?'×':'!'}}</span><div><strong>{{name}}</strong><p><span v-html="render(report?report[key].detail:'等待题目完成后审核')"></span></p></div></div><details class="review-footnote"><summary>审核范围说明</summary>规则审核范围为题干和解析。干扰选项不作配平硬拦截，全部选项及答案仍需教师核对。离子电荷、复杂结构和深层化学语义需人工复核。</details></section>
        <section class="save-card"><div class="card-heading"><div><span class="section-number">03</span><h2>确认并入库</h2></div></div><label>目标题库<select v-model="form.bank_id"><option disabled value="">请选择题库</option><option v-for="bank in banks" :value="bank.bank_id">{{bank.name}}</option></select></label><div class="new-bank"><input v-model="bankName" aria-label="新题库名称" placeholder="新题库名称" maxlength="200"><button class="secondary" :disabled="busy||!bankName.trim()" @click="createBank">创建</button></div><label class="check-row"><input v-model="reviewed" type="checkbox" :disabled="!report||report.overall==='blocked'"><span>我已核对题干、答案与解析，并完成人工复核。</span></label><button class="primary full" :disabled="!canSave" @click="save">{{busy?'正在处理…':editId?'保存修改':'确认入库 →'}}</button><p class="muted small">{{report?.overall==='blocked'?'请先修正被拦截的方程式。':'AI 生成不会自动入库，题目由你最终确认。'}}</p></section></aside></div>

        <div v-if="!showEditor" class="authoring-empty"><span class="authoring-empty-icon" aria-hidden="true">＋</span><h2>从知识点开始出题</h2><p>选择题型与难度，生成后在这里编辑、审核并保存。</p></div>
        </template>
        </fieldset>
</template>
      <section v-else-if="tab==='past'" class="past-library"><div class="empty"><h2>历史真题库</h2><p>历史真题资源尚未接入。你可以先将已有试卷通过 OCR 上传，核对后保存到自己的题库。</p><button class="secondary" @click="tab='create';setMode('ocr')">上传已有试卷</button></div></section>
      <ExamList v-else-if="tab==='exams'" :api="api" @grade="tab='ocr'" />
      <TeacherChat v-else-if="tab==='chat'&&user.role==='teacher'" :key="user.account_id+':chat'" :api="api" @navigate="closeNavigation" /><TeacherAnnouncements v-else-if="tab==='notifications'&&user.role==='teacher'" :key="user.account_id+':notifications'" :api="api" /><OCRWorkbench v-else-if="tab==='ocr'&&user.role==='teacher'" :key="user.account_id+':ocr'" :api="api" /><AnalyticsWorkbench v-else-if="tab==='dashboard'&&user.role==='teacher'" :key="user.account_id+':dashboard'" :api="api" /><WarningCenter v-else-if="tab==='warnings'&&user.role==='teacher'" :key="user.account_id+':warnings'" :api="api" /><BankManager v-else-if="tab==='bank'" :key="user.account_id" :api="api" @edit="edit" @updated="refreshBanks" /><ReviewWorkbench v-else-if="['review','wrong'].includes(tab)" :key="user.account_id+':'+tab" :mode="tab" :api="api" :user="user" /><PracticeWorkbench v-else-if="tab==='practice'" :key="user.account_id" :api="api" :user="user" /><DiagnosisWorkbench v-else-if="tab==='diagnosis'" :key="user.account_id" :api="api" :user="user" /><template v-else><section class="library-card"><div class="filters"><input v-model="search" type="search" placeholder="搜索题干或知识点…" aria-label="搜索题目"><select v-model="filterDifficulty" aria-label="筛选难度"><option value="">全部难度</option><option v-for="(name,key) in labels" :value="key">{{name}}</option></select><select v-model="filterSource" aria-label="筛选来源"><option value="">全部来源</option><option value="manual">手动录入</option><option value="ai">AI 辅助</option><option value="ocr">OCR 导入</option></select><button class="secondary" @click="loadList">刷新</button></div><div class="library-meta">共 {{total}} 道题目 <span>{{tab==='history'?'按创建时间倒序':'你的个人教学资产'}}</span></div><div v-if="listBusy" class="empty" role="status">正在加载题目…</div><div v-else-if="!rows.length" class="empty"><span>⚗</span><h2>{{search||filterDifficulty||filterSource?'没有匹配的题目':'好题，从这里开始积累'}}</h2><p>可以调整筛选条件，或在出题工作台创建第一道题目。</p><button class="primary" @click="tab='create'">去出题 →</button></div><div v-else class="question-list"><article v-for="row in rows" :key="row.question_id"><div class="list-top"><span class="question-id">#{{String(row.question_id).padStart(4,'0')}}</span><span class="tag">{{types[row.question_type]}}</span><span class="tag">{{labels[row.difficulty]}}</span><span :class="['tag',row.audit_status]">{{statuses[row.audit_status]}}</span><time>{{date(row.created_at)}}</time></div><QuestionVisuals :stem="row.content" stem-class="formula-text list-stem" :content="row.visual_content" :api="api" slot="content"/><QuestionOptions :options="row.options" :content="row.visual_content" :api="api"/><div class="list-bottom"><div><span v-for="kp in row.knowledge_points" class="knowledge-tag">{{kp}}</span><a v-if="row.source==='ocr'" class="text-button" :href="'/ocr-grading?question_id='+row.question_id">查看原卷</a><span class="muted small">{{row.source==='ocr'?'▧ OCR 导入':row.source==='ai'?'✧ AI 辅助':'✎ 手动录入'}}</span></div><div><button class="text-button" @click="edit(row)">查看 / 编辑</button><button class="text-button danger" @click="deleteTarget=row">删除</button></div></div></article></div><div class="pagination"><span>第 {{page+1}} / {{Math.max(1,Math.ceil(total/20))}} 页</span><button class="secondary" :disabled="page===0||listBusy" @click="page--">上一页</button><button class="secondary" :disabled="(page+1)*20>=total||listBusy" @click="page++">下一页</button></div></section>
</template>
      <footer v-if="tab!=='chat'">ChemAI 智辅化学 <span>为每一道好题，注入一点催化剂。</span></footer></main></div>
  </div>
  <div v-if="notice" class="toast" role="status">✓ {{notice}}</div>
  <div v-if="deleteTarget" class="modal-backdrop" @click.self="!busy&&(deleteTarget=null)"><section class="modal" role="dialog" aria-modal="true" aria-labelledby="delete-title"><h2 id="delete-title">删除这道题目？</h2><p>题目 #{{deleteTarget.question_id}} 删除后无法恢复。被考试或学习记录引用的题目不能删除。</p><div><button class="secondary" :disabled="busy" @click="deleteTarget=null">取消</button><button class="danger-button" :disabled="busy" @click="remove">确认删除</button></div><p v-if="error" class="error" role="alert">{{error}}</p></section></div>

<div v-if="discardPrompt" class="modal-backdrop" @click.self="answerDiscard(false)" @keydown.esc="answerDiscard(false)"><section class="modal" role="dialog" aria-modal="true" aria-labelledby="discard-title"><h2 id="discard-title">未保存的修改</h2><p>{{discardPrompt}}</p><div><button class="secondary" autofocus @click="answerDiscard(false)">保留草稿</button><button class="danger-button" @click="answerDiscard(true)">放弃并继续</button></div></section></div>
</template>

<style scoped>
.teacher-nav-icon{width:18px;height:18px;flex:0 0 18px;display:block}
.teacher-shell .sidebar{width:216px;padding:20px 12px 0;height:100dvh;overflow:hidden;gap:0;flex-direction:column;align-items:stretch;flex-wrap:nowrap}
.teacher-shell .brand{padding:0 10px 22px;gap:10px;font-size:21px;flex-shrink:0}
.teacher-shell .brand-mark{font-size:23px;padding:4px 7px}.teacher-shell .brand small{font-size:10px}.teacher-shell .brand>span:last-child{display:block}
.teacher-shell .teacher-nav{flex-shrink:0;padding-bottom:12px}
.teacher-shell .nav-item{width:100%;min-height:36px;padding:8px 12px;margin:2px 0;gap:12px;font-size:13px;font-weight:400;line-height:20px;border-radius:8px;white-space:nowrap}
.teacher-shell .nav-item.active{font-weight:500;box-shadow:inset 2px 0 #d4a574}
.teacher-shell .workspace{margin-left:216px;width:calc(100% - 216px)}
.teacher-shell .profile{margin:auto 0 0;padding:14px 10px;flex-shrink:0;min-height:65px;justify-content:flex-start;flex-wrap:nowrap;gap:10px;border-top:1px solid #ffffff1c}.teacher-shell .profile>span:not(.avatar){display:block}.teacher-shell .profile .avatar{display:grid;flex-shrink:0}.teacher-shell .logout{margin-left:auto}
.teacher-shell .teacher-chat-sidebar-slot{flex:1;min-height:0;border-top:1px solid #ffffff1c;padding-top:14px;margin-top:0}
.teacher-shell .topbar{height:56px;padding:0 28px;flex-shrink:0}
.teacher-chat-shell .workspace{height:100dvh;display:flex;flex-direction:column;min-width:0}
.teacher-chat-shell main.teacher-chat-page{padding:0;margin:0;width:100%;max-width:none;flex:1;min-height:0}
.teacher-shell main.analytics-page{width:100%;max-width:1240px;margin:0 auto;padding:18px 24px 0}
.teacher-menu-toggle,.teacher-nav-backdrop{display:none}
@media(max-height:740px) and (min-width:768px){.teacher-shell .brand{padding-bottom:12px}.teacher-shell .nav-item{min-height:32px;padding:6px 12px}.teacher-shell .teacher-nav{max-height:48vh;overflow:auto}}
@media(max-width:767px){
 .teacher-shell main.analytics-page{padding:16px 16px 0}
 .teacher-shell .sidebar{display:none;position:fixed;left:0;top:0;width:260px;z-index:41;background:#002147;height:100dvh;padding:20px 12px 0}
 .teacher-shell .sidebar.is-open{display:flex}
 .teacher-shell .brand{display:flex}.teacher-shell .profile{display:flex}.teacher-shell .nav-item{flex-direction:row;justify-content:flex-start;font-size:13px}
 .teacher-shell .workspace{margin-left:0;width:100%}.teacher-shell .topbar{padding:0 16px;gap:12px;height:56px}.teacher-shell .topbar>.session{display:none}.teacher-shell .topbar>span{flex:1}.teacher-shell .topbar .slash{margin:0 8px}
 .teacher-menu-toggle{display:flex;align-items:center;justify-content:center;background:none;color:#002147;padding:10px;margin-left:-10px}
 .teacher-nav-backdrop{display:block;position:fixed;inset:0;background:#00214770;z-index:40;border-radius:0}
 .teacher-shell .teacher-nav{max-height:52vh;overflow:auto}
}
.nav-item>.review-due-badge,.nav-item>.warning-count{background:#faf8f5;color:#002147;width:auto;min-width:20px;margin-left:auto;padding:2px 6px;display:inline-flex;align-items:center;justify-content:center;font-size:12px;line-height:1.4;font-weight:600}
@media(min-width:761px) and (max-width:1000px){.student-sidebar .nav-item{font-size:12px;line-height:1.5;flex-direction:column;gap:4px}.student-sidebar .nav-item>.review-due-badge,.nav-item>.warning-count{margin-left:0}}
</style>
