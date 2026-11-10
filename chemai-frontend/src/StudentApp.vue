<script setup>
import {ref,onMounted,onBeforeUnmount,computed,watch} from 'vue'
import {studentRoute,studentNext} from './studentRoutes.js'
import StudentHome from './StudentHome.vue'
import StudentExams from './StudentExams.vue'
import StudentReport from './StudentReport.vue'
import StudentSettings from './StudentSettings.vue'
import StudentChat from './StudentChat.vue'
import FamilyConnect from './FamilyConnect.vue'
import NotificationCenter from './NotificationCenter.vue'
import {startStudentActivity} from './studentActivity.js'
import PracticeWorkbench from './PracticeWorkbench.vue'
import ReviewWorkbench from './ReviewWorkbench.vue'
const family=location.pathname==='/family/connect'
const route=ref(studentRoute(location.pathname+location.search)),user=ref(null),profile=ref(null),loading=ref(true),error=ref('')
const token=ref(sessionStorage.getItem('chemai_token')||''),username=ref(''),password=ref(''),visible=ref(false),busy=ref(false),due=ref(null),intro=ref(false),demoMode=ref(null)
const notificationUnread=ref(null)
let activityTracker,badgeGeneration=0
watch(()=>user.value?.account_id,()=>{activityTracker?.stop();activityTracker=null;notificationUnread.value=null;if(user.value?.role==='student'&&typeof document!=='undefined')activityTracker=startStudentActivity(api)})
const tabs=[['home','首页','⌂','/student/home'],['practice','练习','✎','/student/practice'],['wrong','错题','▤','/student/wrong'],['me','我的','○','/student/settings']]
let alive=true,generation=0,timer,lastURL=route.value.url
const title=computed(()=>route.value.title)
function write(path,replace=false){const target=studentRoute(path);history[replace?'replaceState':'pushState']({student:true},'',target.url);route.value=target;lastURL=target.url;window.dispatchEvent(new Event('student-route-changed'));window.scrollTo(0,0)}
function navigate(path,replace=false){if(!window.dispatchEvent(new CustomEvent('practice-navigation',{cancelable:true,detail:{proceed:()=>write(path,replace)}})))return false;write(path,replace);return true}
function agentNavigate(event){navigate(studentNext(event.detail))}
function sync(){route.value=studentRoute(location.pathname+location.search);lastURL=route.value.url}
function pop(){const target=location.pathname+location.search;if(!window.dispatchEvent(new CustomEvent('practice-navigation',{cancelable:true,detail:{proceed:()=>write(target)}}))){history.pushState({student:true},'',lastURL);return}sync();window.dispatchEvent(new Event('student-route-changed'))}
async function api(path,options={}){
 const original=token.value,v=generation,body=options.body
 const response=await fetch('/api'+path,{...options,body:body&&typeof body==='object'&&!(body instanceof FormData)&&!(body instanceof URLSearchParams)?JSON.stringify(body):body,
  headers:{...(original?{Authorization:'Bearer '+original}:{}),...(body&&!(body instanceof FormData)&&!(body instanceof URLSearchParams)?{'Content-Type':'application/json'}:{}),...options.headers}})
 if(!alive||v!==generation||original!==token.value)throw Error('账号或页面已变化')
 if(!response.ok){let data;try{data=await response.json()}catch{};if(response.status===401){token.value='';user.value=null;profile.value=null;generation++;sessionStorage.removeItem('chemai_token')}
  throw Object.assign(Error(typeof data?.detail==='string'?data.detail:response.status===422?'请检查填写内容':'请求失败，请重试'),{status:response.status})}
 if(options.responseType==='stream')return response.body
 if(options.responseType==='blob')return response.blob()
 return response.status===204?null:response.json()
}
async function badges(){if(user.value?.role!=='student')return;const v=++badgeGeneration;const results=await Promise.allSettled([api('/review/summary'),api('/notifications/unread-count')]);if(!alive||v!==badgeGeneration)return;if(results[0].status==='fulfilled')due.value=results[0].value.due;if(results[1].status==='fulfilled')notificationUnread.value=results[1].value.global_unread}
async function capabilities(){try{const data=await api('/student/capabilities');if(alive)demoMode.value=data.demo_mode}catch{}}
async function identity(){if(!token.value){loading.value=false;return}try{user.value=await api('/auth/me');if(user.value.role==='student'){profile.value=await api('/student/me');await badges();capabilities();if(!family&&route.value.page==='login'){const next=new URLSearchParams(location.search).get('next');write(studentNext(next),true)}}}catch(e){error.value=e.message}finally{loading.value=false}}
async function login(){if(busy.value)return;busy.value=true;error.value='';try{const data=await api('/auth/login',{method:'POST',body:new URLSearchParams({username:username.value,password:password.value})});token.value=data.access_token;sessionStorage.setItem('chemai_token',token.value);password.value='';await identity();if(user.value?.role==='student'&&!family&&!localStorage.getItem('student-intro:'+user.value.account_id))intro.value=true}catch(e){error.value=e.message}finally{busy.value=false}}
function logout(message){if(!window.dispatchEvent(new Event('practice-navigation',{cancelable:true})))return;generation++;token.value='';user.value=null;profile.value=null;demoMode.value=null;sessionStorage.removeItem('chemai_token');error.value=typeof message==='string'?message:'';if(!family)write('/student/login',true)}
function practiced(data){if(data?.session_id&&route.value.page==='practice'){const path='/student/practice/sessions/'+data.session_id;if(path!==route.value.path){history.replaceState({student:true},'',path+(route.value.query.size?'?'+route.value.query:''));sync()}}badges()}
function practiceClosed(){navigate(route.value.query.get('from')==='plan'?'/student/report?view=plan&plan_id='+route.value.query.get('plan_id')+(route.value.query.get('day')?'&day='+route.value.query.get('day'):''):'/student/practice',true)}
function returnPath(){
 const q=new URLSearchParams(route.value.query)
 if(route.value.page==='practice'&&route.value.id){if(q.get('from')==='plan')return '/student/report?view=plan&plan_id='+q.get('plan_id')+'&day='+(q.get('day')||1);return '/student/practice'+(q.size?'?'+q:'')}
 if(route.value.page==='wrong'&&route.value.id){q.delete('session');return '/student/wrong'+(q.size?'?'+q:'')}
 if(route.value.page==='review')return q.get('from')==='me'?'/student/settings':'/student/wrong'
 if(route.value.page==='exams'&&route.value.id)return '/student/exams?page='+(q.get('page')||1)+'&record_id='+route.value.id
 return '/student/home'
}
function introduced(){localStorage.setItem('student-intro:'+user.value.account_id,'1');intro.value=false}
onMounted(()=>{if(!family&&route.value.page!=='login')write(route.value.url,true);identity();window.addEventListener('popstate',pop);window.addEventListener('student-location',sync);window.addEventListener('student-agent-navigate',agentNavigate);window.addEventListener('student-practice-close',practiceClosed);window.addEventListener('focus',badges);window.addEventListener('review-updated',badges);timer=setInterval(badges,30000)})
onBeforeUnmount(()=>{activityTracker?.stop();alive=false;generation++;clearInterval(timer);window.removeEventListener('popstate',pop);window.removeEventListener('student-location',sync);window.removeEventListener('student-agent-navigate',agentNavigate);window.removeEventListener('student-practice-close',practiceClosed);window.removeEventListener('focus',badges);window.removeEventListener('review-updated',badges)})
</script>

<template>
<div class="student-app">
 <p v-if="demoMode==='fixture'" class="student-demo" role="status">合成数据验收环境 · AI与照片识别使用测试夹具，结果不代表真实模型效果。</p>
 <div v-if="loading" class="student-loading" role="status">正在打开你的学习空间…</div>
 <main v-else-if="!user" class="student-login">
  <a href="/student/login" class="student-brand">C<span>AI</span> <b>ChemAI</b></a><p class="student-kicker">一点思考，每天进步</p><h1>{{family?'连接家长账号':'你好，新的进步从这里开始'}}</h1><p>使用学校提供的{{family?'家长':'学生'}}账号登录</p>
  <form @submit.prevent="login"><label>账号<input v-model="username" autocomplete="username" required placeholder="老师提供的账号"></label><label>密码<span class="password-box"><input v-model="password" aria-label="密码" :type="visible?'text':'password'" autocomplete="current-password" required><button type="button" :aria-pressed="visible" @click="visible=!visible">{{visible?'隐藏':'显示'}}</button></span></label><p v-if="error" role="alert" class="error">{{error}}</p><button class="primary" :disabled="busy">{{busy?'登录中…':'进入学习空间'}}</button></form><p class="muted small">还没有账号或忘记密码？请联系学校老师。</p>
 </main>
 <main v-else-if="family"><FamilyConnect :api="api" :user="user" @logout="logout" /></main>
 <main v-else-if="user.role!=='student'" class="student-login"><h1>这是学生的学习空间</h1><p>当前账号不属于学生角色，请使用对应入口。</p><a href="/workbench">前往教师工作台</a><a href="/family/connect">家长绑定入口</a><button class="secondary" @click="logout">切换账号</button></main>
 <template v-else>
  <header class="student-header"><button v-if="route.page!=='home'" class="student-back" @click="navigate(returnPath())">‹ <span>返回</span></button><a v-else class="student-brand" href="/student/home" @click.prevent="navigate('/student/home')">C<span>AI</span><b>ChemAI</b></a><strong>{{title}}</strong><button class="text-button" aria-label="消息中心" @click="navigate('/student/messages')">消息 <b v-if="notificationUnread">{{notificationUnread>99?'99+':notificationUnread}}</b></button><button class="student-avatar" aria-label="个人设置" @click="navigate('/student/settings')">{{profile?.display_name?.slice(0,1)||'我'}}</button></header>
  <main class="student-main">
   <section v-if="intro" class="student-card student-intro"><h2>你的化学学习搭子</h2><p>先了解自己，再练习与复习。正式成绩由教师把关，进步只和自己比较。</p><button class="primary" @click="introduced">开始探索</button><button class="secondary" @click="introduced">跳过介绍</button></section>
   <StudentHome v-if="route.page==='home'" :api="api" :profile="profile" :due="due" @navigate="navigate" />
   <section v-else-if="route.page==='messages'" class="student-card"><h1>消息中心</h1><NotificationCenter :api="api" role="student" @updated="badges" @navigate="navigate" /></section>
   <StudentExams v-else-if="route.page==='exams'" :key="route.url" :api="api" :route="route" @navigate="navigate" />
   <PracticeWorkbench v-else-if="route.page==='practice'" :api="api" :user="user" :initial-session-id="route.id||Number(route.query.get('session'))||undefined" @updated="practiced" />
   <ReviewWorkbench v-else-if="route.page==='wrong'||route.page==='review'" :key="route.page+':'+(route.id||route.query.get('session')||'')" :api="api" :user="user" :mode="route.page==='review'?'review':'wrong'" />
   <StudentReport v-else-if="route.page==='report'" :key="route.url" :api="api" :user="user" :route="route" @navigate="navigate" />
   <StudentSettings v-else-if="route.page==='settings'" :api="api" :profile="profile" :due="due" :unread="notificationUnread" @navigate="navigate" @logout="logout" />
   <StudentChat v-else-if="route.page==='chat'" :api="api" :route="route" @navigate="navigate" />
  </main>
  <nav class="student-tabs" aria-label="学生主导航"><button v-for="[tab,label,icon,path] in tabs" :key="tab" :aria-current="route.tab===tab?'page':undefined" @click="navigate(path)"><span aria-hidden="true">{{icon}}</span>{{label}}<b v-if="tab==='wrong'&&due">{{due>99?'99+':due}}</b></button></nav>
 </template>
</div>
</template>

<style>
.student-app{--student-teal:#0d7377;font-family:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;min-height:100dvh;background:#faf8f5;color:#1a1a2e}.student-app *{box-sizing:border-box}.student-demo{margin:0;padding:10px 20px;background:#fff1d6;color:#754c24;text-align:center;font-size:12px}.student-header{position:sticky;top:0;z-index:20;min-height:64px;background:#faf8f5f5;border-bottom:1px solid #e5e7eb;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px max(20px,calc((100vw - 960px)/2));backdrop-filter:blur(12px)}.student-header strong{font-size:16px}.student-brand{display:flex;align-items:center;gap:4px;font-size:27px;font-weight:700;color:#002147;text-decoration:none}.student-brand span{font-size:9px;align-self:flex-end}.student-brand b{font-size:18px;margin-left:8px}.student-back{border:0;background:transparent;color:#002147;font-size:27px;display:flex;gap:8px;align-items:center}.student-back span{font-size:13px}.student-avatar{border:0;border-radius:50%;background:#e0f2f1;color:#0d7377;min-width:48px;min-height:48px}.student-main{max-width:960px;margin:auto;padding:28px 20px calc(110px + env(safe-area-inset-bottom))}.student-card{border:1px solid #e5e7eb;background:white;border-radius:20px;padding:24px;margin-bottom:20px}.student-card h2{font-size:18px;margin:0 0 16px}.student-card h3{font-size:16px}.student-app h1{font-family:inherit;font-weight:700;font-size:30px;line-height:1.4}.student-app p{line-height:1.75}.student-kicker{font-size:12px;letter-spacing:2px;color:#0d7377}.student-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.student-stat{background:#f0f7f6;border-radius:16px;padding:18px}.student-stat strong{display:block;color:#002147;font-size:28px}.student-stat small{display:block;color:#6b7280}.student-links{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.student-link{border:1px solid #e5e7eb;border-radius:14px;padding:18px;min-height:72px;background:#fff;color:#002147;text-align:left;display:flex;align-items:center;justify-content:space-between;font-size:15px}.student-tabs{position:fixed;z-index:30;bottom:0;left:0;right:0;background:#ffffffed;border-top:1px solid #e5e7eb;display:flex;justify-content:center;gap:0;padding-bottom:env(safe-area-inset-bottom);backdrop-filter:blur(12px)}.student-tabs button{position:relative;background:transparent;border:0;min-height:68px;max-width:240px;flex:1;color:#6b7280;font-size:12px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px}.student-tabs button>span{font-size:21px}.student-tabs button[aria-current]{color:#0d7377;background:#f0f7f6}.student-tabs b{position:absolute;top:6px;right:calc(50% - 28px);font-size:10px;background:#002147;color:white;border-radius:20px;padding:1px 5px}.student-app input,.student-app select,.student-app textarea{max-width:100%;min-width:0}.student-app button{cursor:pointer;min-height:48px}.student-app button:disabled{cursor:default;opacity:.55}.student-app a{color:#0d7377}.student-app :focus-visible{outline:3px solid #0d7377;outline-offset:3px}.student-app .primary{background:#002147;border:1px solid #002147;color:white;border-radius:12px;padding:12px 18px}.student-app .secondary{border-radius:12px;padding:10px 16px}.student-app .practice-layout{grid-template-columns:minmax(0,1fr)}.student-app .practice-workbench,.student-app .review-workbench{min-width:0}.student-login{width:min(100%,480px);margin:auto;padding:60px 24px}.student-login form{display:grid;gap:18px;margin-top:28px}.student-login label{display:grid;gap:8px}.student-login h1{font-size:29px}.password-box{display:flex;gap:6px}.password-box input{flex:1}.password-box button{background:#f0f7f6;border:0;border-radius:8px}.student-loading{padding:80px 20px;text-align:center;color:#6b7280}.student-toolbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:16px}.student-toolbar label{flex:1;min-width:130px}.student-toolbar button{flex-shrink:0}.student-error{background:#fff5f3;color:#b43c28;padding:16px;border-radius:12px}.student-app .error{overflow-wrap:anywhere}.student-app .review-card,.student-app .practice-card{border-radius:16px}.student-app details{margin:12px 0}.student-app summary{cursor:pointer}.student-app .formula-text{overflow-wrap:anywhere}.student-intro{background:#e0f2f1}.student-intro button{margin-right:10px}@media(max-width:600px){.student-header{padding:8px 16px}.student-main{padding:20px 16px 110px}.student-grid{gap:8px}.student-stat{padding:14px 10px}.student-stat strong{font-size:24px}.student-card{padding:18px}.student-links{gap:10px}.student-link{padding:14px}.student-app h1{font-size:26px}.student-login{padding-top:40px}}
</style>
