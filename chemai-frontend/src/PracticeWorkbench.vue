<script setup>
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import {dialogFocus as vDialogFocus} from './dialogFocus.js'
import { render } from './formula.js'
import StudentChat from './StudentChat.vue'
const tutor=ref(false),tutorContext=ref(null)
async function askTutor(){await act(async()=>{await saveDraft();tutorContext.value={mode:current.value.mode||'adaptive',session_id:current.value.session_id,item_id:item.value.item_id,expected_revision:current.value.revision,draft:(text.value+'\n'+process.value).slice(0,8000)};tutor.value=true})}
function tutorNavigate(path){tutor.value=false;window.dispatchEvent(new CustomEvent('student-agent-navigate',{detail:path}))}
const props = defineProps({api:Function,user:Object,initialSessionId:Number,embedded:Boolean})
const emit = defineEmits(['close','updated'])
const studentPortal=()=>props.user.role==='student'&&location.pathname.startsWith('/student/')
const leaveDialog=ref(false);let leaveAction=null
const busy=ref(false),error=ref(''),notice=ref(''),contexts=ref({teachers:[],students:[]})
const assignments=ref([]),assignmentPage=ref(0),assignmentTotal=ref(0),history=ref([]),historyTotal=ref(0),page=ref(0),filter=ref(''),studentFilter=ref(''),classFilter=ref(''),reviewOnly=ref(false)
const teacherId=ref(''),topics=ref(''),types=ref(['choice']),count=ref(10),selectedStudents=ref([]),preview=ref(null)
const current=ref(null),position=ref(0),text=ref(''),process=ref(''),dirty=ref(false),submitKey=ref(''),mastery=ref(null)
const scores=ref({}),reasons=ref({}),feedback=ref({}),approvalReasons=ref({})
const labels={easy:'基础',medium:'中等',hard:'挑战'},typeNames={choice:'单选',fill_blank:'填空',calculation:'计算',experiment:'实验'}
const states={active:'进行中',awaiting_review:'待教师复核',completed:'已完成',ended_empty:'已结束',pending:'等待处理',running:'正在处理',manual_required:'需人工处理',failed:'处理失败',cancelled:'已取消',confirmed:'已确认',draft:'未提交'}
const isTeacher=computed(()=>props.user.role==='teacher')
const item=computed(()=>current.value?.items[position.value])
const selectedTeacher=computed(()=>contexts.value.teachers.find(t=>t.teacher_id===Number(teacherId.value)))
const allowedTopics=computed(()=>selectedTeacher.value?.knowledge_points||[])
const hasWork=computed(()=>current.value?.jobs.some(j=>['pending','running'].includes(j.state)))
const classIds=computed(()=>[...new Set(contexts.value.students.map(s=>s.class_id))])
const key=()=>crypto.randomUUID()
let initialized=false;let creationKey=key(),publicationKey=key(),timer,live=true,loadVersion=0
const request=(path,method='GET',body)=>props.api('/practice'+path,{method,...(body!==undefined?{body:JSON.stringify(body)}:{})})
async function act(fn){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){error.value=e.message}finally{busy.value=false}}
function config(){return {knowledge_points:topics.value.split(/[,，、\n]/).map(s=>s.trim()).filter(Boolean),question_types:types.value,target_count:Number(count.value)}}
function update(data){
 if(!live)return
 const oldId=item.value?.item_id
 const advance=!!current.value&&data.items.length>current.value.items.length&&position.value===current.value.items.length-1
 current.value=data
 emit('updated',data)
 const found=data.items.findIndex(i=>i.item_id===oldId)
 position.value=advance?data.items.length-1:found>=0?found:Math.max(0,data.items.length-1)
 if(!dirty.value)loadText()
 if(studentPortal())persistLocation()
 for(const i of data.items){if(scores.value[i.answer_id]===undefined)scores.value[i.answer_id]=i.score??i.ai_score??0}
}
function loadText(){text.value=item.value?.response?.answer||'';process.value=item.value?.response?.process||'';dirty.value=false;submitKey.value=''}
function edited(){dirty.value=true}
async function load(){
 const version=++loadVersion
 const [a,h]=await Promise.all([request('/assignments?limit=20&offset='+assignmentPage.value*20),request((reviewOnly.value?'/reviews':'/sessions')+'?limit=20&offset='+page.value*20+(filter.value?'&state='+filter.value:'')+(studentFilter.value?'&student_id='+studentFilter.value:'')+(classFilter.value?'&class_id='+classFilter.value:''))])
 if(!live||version!==loadVersion)return
 assignments.value=a.items;assignmentTotal.value=a.total;history.value=h.items;historyTotal.value=h.total
}
async function open(data){if(!live||!canLeave())return;dirty.value=false;current.value=null;update(data);sessionStorage.setItem('chemai_practice_'+props.user.account_id,String(data.session_id));await loadMastery()}
async function loadMastery(){if(!current.value)return;const id=current.value.session_id;const data=await request('/mastery/'+current.value.student_id+'?teacher_id='+current.value.teacher_id);if(live&&current.value?.session_id===id)mastery.value=data}
async function begin(){await act(async()=>{const data=await request('/sessions','POST',{...config(),teacher_id:Number(teacherId.value),request_key:creationKey});creationKey=key();await open(data)})}
async function startAssignment(id){await act(async()=>open(await request('/assignments/'+id+'/start','POST')))}
async function saveDraft(){
 if(!dirty.value||!item.value||item.value.submitted)return
 const id=item.value.item_id,body={answer:text.value,process:process.value,expected_revision:item.value.draft_revision}
 const result=await request('/items/'+id+'/draft','PUT',body)
 if(item.value?.item_id===id){item.value.draft_revision=result.draft_revision;item.value.response={answer:body.answer,process:body.process};if(text.value===body.answer&&process.value===body.process)dirty.value=false}
}
async function send(){await act(async()=>{
 await saveDraft();submitKey.value ||= key()
 update(await request('/items/'+item.value.item_id+'/submit','POST',{answer:text.value,process:process.value,expected_revision:current.value.revision,draft_revision:item.value.draft_revision,request_key:submitKey.value}))
 dirty.value=false;await loadMastery()
})}
async function move(delta){await act(async()=>{await saveDraft();if(!live)return;position.value+=delta;loadText();persistLocation()})}
async function next(){await act(async()=>{
 await saveDraft();update(await request('/sessions/'+current.value.session_id+'/next','POST',{expected_revision:current.value.revision}))
})}
async function finish(){if(!window.confirm('结束本次练习？已提交答案将保留，未提交草稿不计分。'))return;await act(async()=>{
 update(await request('/sessions/'+current.value.session_id+'/finish','POST',{expected_revision:current.value.revision}));dirty.value=false;loadText();await load();await loadMastery()
})}
function canLeave(){return !dirty.value||window.confirm('答案尚未同步，确认放弃未同步内容并离开？')}
async function back(){if(dirty.value&&studentPortal()){leaveAction=back;leaveDialog.value=true;return}if(!canLeave())return;dirty.value=false;current.value=null;sessionStorage.removeItem('chemai_practice_'+props.user.account_id);if(props.embedded){emit('close');return}if(studentPortal())window.dispatchEvent(new Event('student-practice-close'));await act(load)}
async function refresh(){await act(async()=>{if(current.value){update(await request('/sessions/'+current.value.session_id));await loadMastery()}else if(props.initialSessionId)await open(await request('/sessions/'+props.initialSessionId));else await load()})}
async function makePreview(){await act(async()=>{
 const key=publicationKey
 const data=await request('/assignments/preview','POST',{...config(),student_ids:selectedStudents.value,request_key:key})
 if(!live)return
 if(publicationKey===key)preview.value=data
 else notice.value='布置参数已变化，请重新预览后确认发布。'
})}
async function publish(){await act(async()=>{await request('/assignments','POST',{...config(),student_ids:selectedStudents.value,request_key:publicationKey});publicationKey=key();preview.value=null;notice.value='练习已发布，学生开始后分别生成个性化题目。';await load()})}
async function review(i){await act(async()=>{
 update(await request('/answers/'+i.answer_id+'/review','PUT',{score:Number(scores.value[i.answer_id]),reason:reasons.value[i.answer_id]||'',feedback:feedback.value[i.answer_id]||'',expected_revision:i.revision}));await loadMastery()
})}
async function reject(j){await act(async()=>update(await request('/jobs/'+j.job_id+'/reject','POST',{confirm:false,reason:approvalReasons.value[j.job_id]||''})))}
async function approve(j){await act(async()=>update(await request('/jobs/'+j.job_id+'/approve','POST',{confirm:true,reason:approvalReasons.value[j.job_id]||''})))}
async function retry(j){await act(async()=>update(await request('/jobs/'+j.job_id+'/retry','POST')))}
function navigation(e){if(!dirty.value)return;if(e.detail?.proceed){e.preventDefault();leaveAction=e.detail.proceed;leaveDialog.value=true}else if(!canLeave())e.preventDefault()}
async function leave(save){if(save){await act(saveDraft);if(dirty.value)return}else dirty.value=false;const action=leaveAction;leaveDialog.value=false;leaveAction=null;action?.()}
function persistLocation(){if(!live||!studentPortal()||props.embedded)return;const q=new URLSearchParams(location.search);q.set('page',String(page.value+1));q.set('assignment_page',String(assignmentPage.value+1));if(filter.value)q.set('state',filter.value);else q.delete('state');if(current.value)q.set('question',String(position.value+1));else q.delete('question');window.history.replaceState({...window.history.state},'',location.pathname+'?'+q);window.dispatchEvent(new Event('student-location'))}

function beforeUnload(e){if(dirty.value){e.preventDefault();e.returnValue=''}}
watch([topics,types,count,selectedStudents],()=>{preview.value=null;publicationKey=key();creationKey=key()},{deep:true})
watch(teacherId,()=>{creationKey=key();if(!isTeacher.value&&!topics.value)topics.value=(selectedTeacher.value?.weak_knowledge_points||[]).join('，')})
watch([page,assignmentPage],()=>{if(!initialized)return;persistLocation();if(live)load().catch(e=>error.value=e.message)})
watch([filter,studentFilter,classFilter,reviewOnly],()=>{if(!initialized)return;page.value=0;persistLocation();if(live)load().catch(e=>error.value=e.message)})
watch(()=>props.initialSessionId,async id=>{if(!live||!studentPortal()||props.embedded)return;if(id&&current.value?.session_id!==id)await act(async()=>open(await request('/sessions/'+id)));else if(!id&&current.value){current.value=null;dirty.value=false;await act(load)}})
onMounted(async()=>{
 window.addEventListener('beforeunload',beforeUnload);window.addEventListener('practice-navigation',navigation)
 await act(async()=>{
  contexts.value=await request('/contexts');teacherId.value=contexts.value.teachers[0]?.teacher_id||''
  const prefill=new URLSearchParams(location.search);topics.value=prefill.get('kp')||''
  if(studentPortal()){page.value=Math.max(0,Number(prefill.get('page')||1)-1);assignmentPage.value=Math.max(0,Number(prefill.get('assignment_page')||1)-1);filter.value=prefill.get('state')||''}
  if(prefill.get('student_id'))selectedStudents.value=[Number(prefill.get('student_id'))]
  await load()
  const saved=props.initialSessionId||(!studentPortal()&&sessionStorage.getItem('chemai_practice_'+props.user.account_id))
  if(saved)try{await open(await request('/sessions/'+saved))}catch(e){sessionStorage.removeItem('chemai_practice_'+props.user.account_id);if(props.initialSessionId)throw e}
  if(studentPortal()&&current.value&&prefill.get('question_item')){const pos=current.value.items.findIndex(i=>i.item_id===Number(prefill.get('question_item')));if(pos>=0){position.value=pos;loadText()}}
  if(studentPortal()&&current.value&&prefill.get('question')){position.value=Math.min(current.value.items.length-1,Number(prefill.get('question'))-1);loadText();persistLocation()}
 })
 initialized=true
 timer=setInterval(async()=>{
  if(!live||busy.value||!current.value||dirty.value)return
  const awaitingAnswer=current.value.items.some(i=>i.submitted&&i.state!=='confirmed')
  const revisableReport=current.value.state==='completed'&&!isTeacher.value&&current.value.items.some(i=>i.submitted&&i.question?.question_type!=='choice')
  if(!hasWork.value&&!awaitingAnswer&&!revisableReport&&current.value.state!=='awaiting_review'&&!current.value.jobs.some(j=>j.state==='awaiting_review'))return
  const id=current.value.session_id
  try{const data=await request('/sessions/'+id);if(live&&current.value?.session_id===id){const changed=data.confirmed_count!==current.value.confirmed_count||data.score!==current.value.score;update(data);if(changed)await loadMastery();error.value=''}}catch(e){if(live&&current.value?.session_id===id)error.value=e.message}
 },2500)
})
onBeforeUnmount(()=>{live=false;clearInterval(timer);window.removeEventListener('beforeunload',beforeUnload);window.removeEventListener('practice-navigation',navigation)})
</script>

<template>
 <div v-if="tutor" class="agent-dialog-mask" @keydown.esc="tutor=false"><section v-dialog-focus class="agent-dialog" role="dialog" aria-modal="true" aria-label="当前题目助教"><StudentChat :api="api" :route="{query:null}" :learning-context="tutorContext" embedded @close="tutor=false" @navigate="tutorNavigate" /></section></div>
<section class="practice" :class="{'practice-reading':current}" :aria-busy="busy">
 <div v-if="leaveDialog" class="practice-leave-mask"><section v-dialog-focus role="dialog" aria-modal="true" aria-label="离开练习前保存" class="practice-leave-dialog"><h2>答案还没同步</h2><p>保存草稿后再离开，下次可以接着做。</p><p v-if="error" role="alert" class="error">{{error}}</p><button class="primary" :disabled="busy" @click="leave(true)">保存草稿并离开</button><button class="secondary" :disabled="busy" @click="leave(false)">放弃未同步内容</button><button class="secondary" :disabled="busy" @click="leaveDialog=false;leaveAction=null">继续编辑</button></section></div>
 <p v-if="error" class="error" role="alert">{{error}} <button class="text-button" :disabled="busy" @click="refresh">刷新状态</button></p>
 <p v-if="notice" class="practice-note" role="status">{{notice}}</p>
 <div v-if="current||embedded" class="practice-toolbar"><button class="secondary" :disabled="busy" @click="back">{{current?'← 练习列表':'← 返回列表'}}</button><span v-if="current" class="tag">{{states[current.state]}}</span><button class="text-button" :disabled="busy" @click="refresh">刷新</button></div>
 <template v-if="!current&&!embedded">
  <section class="practice-card">
   <header class="practice-form-heading">
    <h2>{{isTeacher?'布置个性化练习':'开始一次针对性练习'}}</h2>
    <button class="text-button" :disabled="busy" @click="refresh">刷新</button>
   </header>
   <p class="muted">优先巩固薄弱知识点。系统按最近30次已确认作答调整难度，无历史时从中等起步。</p>
   <form @submit.prevent="isTeacher?makePreview():begin()">
    <label v-if="!isTeacher">学习范围与负责教师<select v-model="teacherId" required><option value="" disabled>请选择</option><option v-for="t in contexts.teachers" :key="t.teacher_id" :value="t.teacher_id">{{t.name}}</option></select></label>
    <p v-if="!isTeacher&&!contexts.teachers.length" class="muted">暂无有效任教教师，请联系学校配置任教关系。</p>
    <fieldset v-if="isTeacher" class="practice-students">
     <legend>接收学生（每批最多5名）</legend>
     <div class="recipient-list">
      <label v-for="s in contexts.students" :key="s.student_id">
       <input type="checkbox" :value="s.student_id" v-model="selectedStudents" :disabled="!selectedStudents.includes(s.student_id)&&selectedStudents.length>=5">
       <span>{{s.name}} <small>· 班级{{s.class_id}}</small></span>
      </label>
      <span v-if="!contexts.students.length">暂无任教学生</span>
     </div>
    </fieldset>
    <label>知识点范围<input v-model="topics" required maxlength="2000" placeholder="例如：氧化还原反应，离子反应"></label>
    <div class="practice-tags"><button type="button" v-for="kp in allowedTopics" :key="kp" class="knowledge-tag" @click="topics=topics?topics+'，'+kp:kp">＋ {{kp}}</button></div>
    <div class="practice-row practice-config"><fieldset><legend>允许题型</legend><label v-for="(name,t) in typeNames" :key="t" class="practice-check"><input type="checkbox" :value="t" v-model="types">{{name}}</label></fieldset><label>目标题量<input type="number" v-model="count" min="1" max="20" required></label></div>
    <p class="small muted">{{isTeacher?'学生开始后独立选题。发布需确认，生成题审核通过后交付。':'本范围教师负责主观题复核。AI建议分不会直接计入正式成绩。'}} 题库不足时尝试AI生成，失败可重试。</p>
    <button class="primary" :disabled="busy||!types.length||(!isTeacher&&!teacherId)||(isTeacher&&!selectedStudents.length)">{{busy?'正在处理…':isTeacher?'预览布置范围':'开始练习 →'}}</button>
   </form>
   <div v-if="preview" class="practice-preview"><h3>发布前确认</h3><p>{{preview.config.knowledge_points.join('、')}} · 目标{{preview.config.target_count}}题</p><p v-for="s in preview.students" :key="s.student_id">学生{{s.student_id}} · {{labels[s.parameters.base_zpd]}}ZPD → {{labels[s.parameters.difficulty]}} · {{s.parameters.strategy}} · 可兜底{{s.candidate_count}}题</p><button class="primary" :disabled="busy" @click="publish">确认发布给 {{preview.students.length}} 名学生</button></div>
  </section>
  <section class="practice-card"><h2>{{isTeacher?'已发布练习':'教师布置的练习'}}</h2><p v-if="!assignments.length" class="muted">暂无练习任务</p><article v-for="a in assignments" :key="a.assignment_id" class="practice-list-row"><div><strong>#{{a.assignment_id}} · {{a.config.knowledge_points.join('、')}}</strong><p class="small muted">目标{{a.config.target_count}}题 · {{a.students.length}}名学生</p></div><button v-if="!isTeacher" class="secondary" :disabled="busy" @click="startAssignment(a.assignment_id)">{{a.students[0]?.progress?'查看 / 继续':'开始'}}</button><div v-else><p v-for="s in a.students" :key="s.student_id">{{s.name}}：{{s.progress?states[s.progress.state]:'待开始'}} {{s.progress?s.progress.submitted_count+'题已提交':''}}</p></div></article><div class="practice-toolbar"><span>共{{assignmentTotal}}次布置 · 第{{assignmentPage+1}}页</span><button class="secondary" :disabled="assignmentPage===0||busy" @click="assignmentPage--">上一页布置</button><button class="secondary" :disabled="(assignmentPage+1)*20>=assignmentTotal||busy" @click="assignmentPage++">下一页布置</button></div></section>
  <section class="practice-card"><h2>{{isTeacher?'学生练习与待复核':'我的练习记录'}}</h2><label v-if="isTeacher" class="practice-check"><input type="checkbox" v-model="reviewOnly">只看待复核（含新题审核）</label><div class="practice-row"><label>状态<select v-model="filter"><option value="">全部状态</option><option v-for="s in ['active','awaiting_review','completed','ended_empty']" :key="s" :value="s">{{states[s]}}</option></select></label><label v-if="isTeacher">班级<select v-model="classFilter"><option value="">全部班级</option><option v-for="id in classIds" :key="id" :value="id">班级{{id}}</option></select></label><label v-if="isTeacher">学生<select v-model="studentFilter"><option value="">全部学生</option><option v-for="s in contexts.students" :key="s.student_id" :value="s.student_id">{{s.name}}</option></select></label></div><p v-if="!history.length" class="muted">暂无匹配的练习记录</p><article class="practice-list-row" v-for="s in history" :key="s.session_id"><div><strong>#{{s.session_id}} · {{s.mode==='review'?'间隔复习':s.mode==='reinforcement'?'变式强化':'自适应练习'}} · {{s.config.knowledge_points.join('、')}}</strong><p class="small muted">{{states[s.state]}} · 已提交{{s.submitted_count}} / {{s.target_count}}题 · 已确认{{s.confirmed_count}}题 · 正式{{s.score}} / {{s.max_score}}分</p></div><button class="secondary" :disabled="busy" @click="act(()=>open(s))">{{isTeacher?'查看 / 复核':'查看 / 继续'}}</button></article><div class="practice-toolbar"><span>共{{historyTotal}}次 · 第{{page+1}}页</span><button class="secondary" :disabled="page===0||busy" @click="page--">上一页</button><button class="secondary" :disabled="(page+1)*20>=historyTotal||busy" @click="page++">下一页</button></div></section>
 </template>
 <template v-else-if="current">
  <p v-if="current.review_result?.is_mastered" class="practice-note" role="status">本轮已掌握，错题已移至已掌握历史。<span v-if="current.review_result.mastery_source==='training'">3道变式全部正式答对，强化训练达标。</span></p><p v-else-if="current.mode==='review'&&current.confirmed_count" class="practice-note">连续正确 {{current.review_result?.consecutive_correct}} / 3 · 下次复习：{{new Date(current.review_result?.next_review_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}}</p><div class="practice-summary"><div><small>已提交</small><strong>{{current.submitted_count}} / {{current.target_count}}</strong></div><div><small>正式得分 · 已确认{{current.confirmed_count}}题</small><strong>{{current.score}} / {{current.max_score}}</strong></div><div><small>待复核</small><strong>{{current.submitted_count-current.confirmed_count}}题</strong></div></div>
  <p v-if="current.state==='awaiting_review'" class="practice-note">已结束作答，等待教师复核。未确认题目不视为错误，正式报告将在复核后更新。</p>
  <p v-if="current.ended_reason==='student_finished'" class="muted">本次提前结束，未提交题目不计分。</p>
  <section v-if="item" class="practice-card practice-question">
   <div class="practice-toolbar"><button v-if="studentPortal()&&!item.restricted" class="secondary" :disabled="busy" @click="askTutor">问问助教</button><span class="eyebrow">第{{position+1}}题 / 已出{{current.items.length}}题</span><span v-if="item.question" class="tag">{{typeNames[item.question.question_type]}} · {{labels[item.question.difficulty]}}</span></div>
   <p class="small muted">{{item.reason.knowledge_point}} · <span v-html="render(item.reason.strategy)"></span> <template v-if="!current.mode||current.mode==='adaptive'">· {{item.reason.sample_count?('最近'+item.reason.sample_count+'题正确率 '+Math.round(item.reason.accuracy*100)+'%'):'暂无历史，以中等ZPD冷启动'}}{{item.reason.fallback?' · 题量不足，已用邻近难度补位':''}}</template></p>
   <p v-if="item.restricted" class="practice-note">本题已撤回或不可用，内容限制展示。未提交时可获取替代题。</p>
   <template v-if="item.question">
    <div class="formula-text practice-stem" v-html="render(item.question.content)"></div><QuestionVisuals :content="item.question.visual_content" :api="api" slot="content"/><QuestionOptions v-if="isTeacher||item.submitted||item.restricted||current.state!=='active'" :options="item.question.options" :content="item.question.visual_content" :api="api"/>
    <form v-if="!isTeacher&&!item.submitted&&!item.restricted&&current.state==='active'" @submit.prevent="send">
     <fieldset :disabled="busy" class="practice-answer"><legend class="sr-only">你的答案</legend><label v-if="item.question.question_type==='choice'" v-for="o in item.question.options" :key="o.label" :class="['practice-option',{chosen:text===o.label}]"><input type="radio" name="practice-answer" :value="o.label" v-model="text" @change="edited"><b>{{o.label}}</b><div class="practice-option-body"><span class="formula-text" v-html="render(o.text)"></span><QuestionVisuals :content="item.question.visual_content" :api="api" :slot="o.label" :show-slot-label="false"/></div></label><label v-if="item.question.question_type!=='choice'">答案<textarea v-model="text" @input="edited" rows="3" maxlength="10000" required></textarea></label><label v-if="item.question.question_type!=='choice'">解题过程<textarea v-model="process" @input="edited" rows="5" maxlength="10000" placeholder="写出条件、公式、计算或实验推理过程"></textarea></label></fieldset>
     <p class="small muted" role="status">{{dirty?'有未同步内容，请保存或提交':'草稿已同步'}}。提交后本题不能改答。</p><div class="practice-toolbar"><button class="secondary" type="button" :disabled="busy||!dirty" @click="act(saveDraft)">保存草稿</button><button class="primary" :disabled="busy||!text.trim()">{{busy?'正在提交…':'提交本题'}}</button></div>
    </form>
    <div v-if="item.submitted" class="practice-feedback"><p>你的答案：<span v-html="render(item.response?.answer||'')"></span></p><div v-if="item.response?.process" v-html="render(item.response.process)"></div><p><strong>{{item.state==='confirmed'?'正式得分 '+item.score+' / 10':item.ai_score!==undefined?'AI建议 '+item.ai_score+' / 10，待教师复核':'等待批改 / 教师复核'}}</strong></p><p>标准答案：<span v-html="render(item.question.answer)"></span></p><div v-html="render(item.question.analysis||'暂无解析')"></div><div v-if="item.feedback" v-html="render(item.feedback)"></div><p v-if="item.state!=='confirmed'" class="small muted">尚未用于难度调整，你可以继续作答。</p></div>
    <form v-if="isTeacher&&item.submitted&&item.question.question_type!=='choice'" class="practice-review" @submit.prevent="review(item)"><h3>教师复核</h3><div v-if="item.ai_result"><p>AI建议：{{item.ai_result.score}} / 10 · {{item.ai_result.model}} · {{item.ai_result.audit_report.overall}}</p><div v-html="render(item.ai_result.feedback)"></div></div><label>正式分数（0–10）<input v-model="scores[item.answer_id]" type="number" min="0" max="10" step="0.01" required></label><label>内部复核原因（学生不可见）<textarea v-model="reasons[item.answer_id]" required maxlength="2000"></textarea></label><label>给学生的反馈<textarea v-model="feedback[item.answer_id]" maxlength="10000"></textarea></label><button class="primary" :disabled="busy">确认分数 / 保存修订</button></form>
   </template>
   <div class="practice-toolbar"><button class="secondary" :disabled="position===0||busy" @click="move(-1)">上一题</button><button v-if="position<current.items.length-1" class="secondary" :disabled="busy" @click="move(1)">查看下一题</button><button v-else-if="!isTeacher&&current.state==='active'&&(item.submitted||item.restricted)" class="primary" :disabled="busy||hasWork" @click="next">获取下一题 →</button></div>
  </section>
  <section v-if="!item" class="practice-card"><h2>{{hasWork?'正在准备你的题目…':'等待合规题目'}}</h2><p class="muted">生成结果需通过化学审核。需要人工复核时会出现在负责教师队列。</p><button v-if="!isTeacher&&current.state==='active'&&!current.jobs.length" class="primary" :disabled="busy" @click="next">准备第一题</button></section>
  <section v-for="j in current.jobs.filter(j=>['pending','running','failed','manual_required','awaiting_review'].includes(j.state))" :key="j.job_id" class="practice-card"><p role="status">{{j.kind==='generate'?'出题':'批改'}}：{{states[j.state]}} {{j.error}}</p><button v-if="['failed','manual_required'].includes(j.state)&&(j.kind==='generate'||isTeacher)" class="secondary" :disabled="busy" @click="retry(j)">重试</button><div v-if="isTeacher&&j.kind==='generate'&&j.result?.draft"><h3>新题审核</h3><div v-html="render(j.result.draft.content)"></div><QuestionVisuals :content="j.result.draft.visual_content" :api="api" slot="content"/><QuestionOptions :options="j.result.draft.options" :content="j.result.draft.visual_content" :api="api"/><p>答案：<span v-html="render(j.result.draft.answer)"></span></p><div v-html="render(j.result.draft.analysis)"></div><p v-for="(v,k) in j.result.audit_report" :key="k"><span v-html="render(typeof v==='object'?v.detail:'')"></span></p><label>人工核对说明<input v-model="approvalReasons[j.job_id]" maxlength="2000"></label><button class="primary" :disabled="busy||!approvalReasons[j.job_id]" @click="approve(j)">确认已复核题干、答案和解析并交付</button><button class="secondary" :disabled="busy||!approvalReasons[j.job_id]" @click="reject(j)">拒绝草稿，重新生成</button></div></section>
  <button v-if="!isTeacher&&current.state==='active'" class="text-button" :disabled="busy" @click="finish">结束本次练习</button>
  <section v-if="mastery?.knowledge_points.length" class="practice-card"><h2>知识掌握记录</h2><p v-for="kp in mastery.knowledge_points" :key="kp.name">{{kp.name}} · {{Math.round(kp.mastery*100)}}% · {{kp.correct_count}} / {{kp.sample_count}}题已确认</p><p v-if="mastery.improvement">最近两次练习正确率变化：{{(mastery.improvement.improvement_rate*100).toFixed(1)}}个百分点（题量、难度可能不同，仅供参考）</p><p v-else class="small muted">完成两次练习后可查看正确率变化。</p></section>
 </template>
</section>
</template>

<style scoped>.practice-leave-mask{position:fixed;inset:0;z-index:90;background:#00214766;display:grid;place-items:center;padding:20px}.practice-leave-dialog{background:white;border-radius:16px;max-width:440px;padding:24px}.practice-leave-dialog button{margin:6px}
.practice{width:100%;min-width:0;margin:0}.practice-reading{max-width:1100px}.practice-card{background:#fff;border:1px solid #dde3e7;border-radius:8px;padding:16px;margin-bottom:14px}.practice-card h2{font-size:17px;margin:0 0 10px}.practice-card h3{font-size:17px}.practice label{display:block;margin:10px 0;color:#273f50}.practice input:not([type=checkbox]):not([type=radio]),.practice select,.practice textarea{display:block;width:100%;margin-top:5px;padding:8px 10px;border:1px solid #c7d1d8;border-radius:7px;font:inherit;background:white}.practice fieldset{border:1px solid #dde3e7;border-radius:7px;padding:12px}.practice fieldset.practice-answer{border:0;padding:0}.practice-check{white-space:nowrap;display:inline-flex!important;gap:7px;margin:8px 15px 8px 0!important;align-items:center}.practice-check input[type=checkbox]{width:auto;flex:0 0 auto;padding:0;margin:0}.practice-row{display:flex;gap:12px;flex-wrap:wrap;margin:10px 0}.practice-row>label,.practice-row>fieldset{flex:1;min-width:140px;max-width:100%}.practice-toolbar{display:flex;align-items:center;gap:12px;justify-content:space-between;margin:12px 0;flex-wrap:wrap}.practice-option{display:flex!important;gap:14px;border:1px solid #ccd6df;border-radius:8px;padding:12px;cursor:pointer}.practice-option.chosen{border:2px solid #123247;background:#f0f7f7}.practice-option input{accent-color:#123247}.practice-summary{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:14px 0}.practice-summary>div{background:#eef3f5;padding:14px;border-radius:8px}.practice-summary small,.practice-summary strong{display:block}.practice-summary strong{font-size:23px;margin-top:5px;color:#15394e}.practice-note,.practice-preview{background:#edf5f4;border-left:3px solid #287b78;padding:16px}.practice-feedback{background:#f5f7f9;border-radius:8px;padding:14px;margin-top:14px;overflow-wrap:anywhere}.practice-review{border-top:1px solid #ccd6df;margin-top:20px}.practice-stem{font-size:19px;line-height:1.9;margin:16px 0;overflow-wrap:anywhere}.practice-list-row{display:flex;align-items:flex-start;gap:14px;justify-content:space-between;border-top:1px solid #e8edef;padding:12px 0}.practice-list-row>div{min-width:0;overflow-wrap:anywhere}.practice-list-row button{flex-shrink:0}.practice-students{max-height:220px;overflow:auto}.practice-tags{display:flex;flex-wrap:wrap;gap:6px}.sr-only{position:absolute;clip:rect(0,0,0,0);width:1px;height:1px;overflow:hidden}.practice :deep(.katex-display){overflow-x:auto;overflow-y:hidden}.practice button:focus-visible,.practice input:focus-visible,.practice textarea:focus-visible{outline:3px solid #4a9b94;outline-offset:3px}@media(max-width:600px){.practice-card{padding:14px}.practice-summary{gap:7px}.practice-summary>div{padding:11px}.practice-summary strong{font-size:20px}.practice-list-row{align-items:flex-start;flex-wrap:wrap}.practice-row{gap:10px}.practice-row>fieldset{flex-basis:100%}.practice-stem{font-size:17px}.practice-option{padding:13px}.practice-toolbar .primary{flex-grow:1}}
.practice-option-body{min-width:0;flex:1;overflow-wrap:anywhere}.practice-option-body :deep(figure){margin:4px 0}

.practice { max-width: 68rem; }
.practice-form-heading { display: flex; align-items: center; gap: 1rem; }
.practice-form-heading h2 { margin: 0; }
.practice fieldset.practice-students, .practice-config fieldset { border: 0; margin: 0; padding: 0; min-width: 0; }
.practice legend { padding: 0; font-weight: 600; }
.practice-students { margin-block: 10px; }
.recipient-list { display: flex; flex-wrap: wrap; gap: 2px 16px; padding: 3px; }
.recipient-list label { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; max-width: 100%; margin: 0; cursor: pointer; overflow-wrap: anywhere; }
.recipient-list small { color: #586879; white-space: nowrap; }
.recipient-list label:has(:disabled) { opacity: .6; cursor: default; }
.practice-config { align-items: end; gap: 8px 24px; }
.practice-config > fieldset { flex: 0 1 auto; }
.practice-config > label { flex: 0 0 6rem; min-width: 0; margin: 0; }
.practice-row:not(.practice-config) > label { flex: 0 1 13rem; }
.practice-card > .practice-toolbar { justify-content: flex-start; }
.practice-tags .knowledge-tag { padding: 3px 8px; background: #f2f6f6; border-radius: 4px; }
@media (max-width: 600px) { .recipient-list label { min-height: 40px; } }
</style>

<style scoped>.agent-dialog-mask{position:fixed;inset:0;background:#00214766;z-index:90;display:flex;justify-content:center;padding:16px}.agent-dialog{background:#faf8f5;width:min(900px,100%);overflow:auto;border-radius:18px;padding:18px}@media(max-width:430px){.agent-dialog-mask{padding:4px}.agent-dialog{padding:10px}}.practice-option-body{min-width:0;flex:1;overflow-wrap:anywhere}.practice-option-body :deep(figure){margin:4px 0}
</style>
