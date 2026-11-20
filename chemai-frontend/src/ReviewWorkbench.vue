<script setup>
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import {ref,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {render} from './formula.js'
import PracticeWorkbench from './PracticeWorkbench.vue'
const props=defineProps({api:Function,user:Object,mode:String})
const studentPortal=()=>props.user.role==='student'&&location.pathname.startsWith('/student/')
const pageSize=studentPortal()&&props.mode==='wrong'?5:20
const rows=ref([]),total=ref(0),page=ref(0),kp=ref(''),mastered=ref('false'),points=ref([])
const stats=ref({total:0,new_week:0,mastered:0}),summary=ref({due:0,today_completed:0,mastered:0,unavailable:0})
const error=ref(''),busy=ref(false),expanded=ref(null),details=ref(null),events=ref(null),session=ref(null),notice=ref('')
const sources={manual:'手动标记',training:'强化训练达标',spaced_review:'连续3次答对',legacy:'历史已掌握',correction:'错误证据已更正'}
const date=t=>t?new Date(t).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}):'—'
let initialized=false,restoreExpanded=null;let live=true,version=0,timer,actionKeys=new Map()
const request=(path,method='GET',body)=>props.api(path,{method,...(body?{body:JSON.stringify(body)}:{})})
function actionBody(r,kind){const id=kind+':'+r.wrong_id+':'+r.revision;if(!actionKeys.has(id))actionKeys.set(id,crypto.randomUUID());return {expected_revision:r.revision,request_key:actionKeys.get(id)}}
async function act(fn){if(busy.value)return;busy.value=true;error.value='';try{await fn()}catch(e){if(live)error.value=e.message}finally{if(live)busy.value=false}}
async function load(){
 const v=++version
 const query=new URLSearchParams({offset:page.value*pageSize,limit:pageSize})
 if(kp.value)query.set('knowledge_point',kp.value)
 if(mastered.value!=='all')query.set('mastered',mastered.value)
 const [data,s]=await Promise.all([request(props.mode==='review'?'/review/due?offset='+page.value*pageSize+'&limit='+pageSize:'/wrong-questions?'+query),request('/review/summary')])
 if(!live||v!==version)return
 rows.value=data.items;total.value=data.total;summary.value=s
 if(data.stats)stats.value=data.stats
 if(data.knowledge_points)points.value=data.knowledge_points
 window.dispatchEvent(new CustomEvent('review-updated',{detail:s}))
 if(restoreExpanded){const id=restoreExpanded;restoreExpanded=null;const detail=await request('/wrong-questions/'+id);if(!live||v!==version)return;expanded.value=id;details.value=detail;events.value=null}
 syncLocation()
}
function syncLocation(){if(!studentPortal())return;const params=new URLSearchParams(location.search);if(kp.value)params.set('kp',kp.value);else params.delete('kp');params.set('page',String(page.value+1));params.set('mastered',mastered.value);if(expanded.value)params.set('expanded',expanded.value);else params.delete('expanded');window.history.replaceState({...window.history.state},'',location.pathname+'?'+params);window.dispatchEvent(new Event('student-location'))}
function masteredHistory(){const id=expanded.value;mastered.value='true';page.value=0;restoreExpanded=id}
async function expand(r){await act(async()=>{
 if(expanded.value===r.wrong_id){expanded.value=null;syncLocation();return}
 const id=r.wrong_id,data=await request('/wrong-questions/'+id)
 if(!live)return
 expanded.value=id;details.value=data;events.value=null
 syncLocation()
 if(data.plan_id){const h=await request('/review/plans/'+data.plan_id+'/history');if(live&&expanded.value===id)events.value=h}
})}
async function begin(r,training=false){await act(async()=>{
 const data=await request(training?'/wrong-questions/'+r.wrong_id+'/training':'/review/plans/'+r.plan_id+'/start','POST',actionBody(r,training?'training':'review'))
 if(!live)return
 actionKeys.delete((training?'training':'review')+':'+r.wrong_id+':'+r.revision)
 showSession(data.session_id,training)
})}
function showSession(id,training=true){session.value=id;if(studentPortal()){const params=new URLSearchParams(location.search);if(training){window.history.replaceState({...window.history.state},'','/student/wrong/training/'+id+'?'+params)}else{params.set('session',id);window.history.replaceState({...window.history.state},'','/student/review?'+params)}window.dispatchEvent(new Event('student-location'))}else if(training)history.replaceState({tab:'wrong'},'','/wrong/training/'+id)}
async function master(r){if(!window.confirm('标记已掌握后将停止本轮复习，错误历史仍保留。确认？'))return;await act(async()=>{
 await request('/wrong-questions/'+r.wrong_id+'/master','POST',actionBody(r,'manual'));notice.value='已移至已掌握历史';expanded.value=null;await load()
})}
async function close(){session.value=null;if(studentPortal()){const params=new URLSearchParams(location.search);params.delete('session');window.history.replaceState({...window.history.state},'',(props.mode==='wrong'?'/student/wrong':'/student/review')+'?'+params);window.dispatchEvent(new Event('student-location'))}else if(props.mode==='wrong')history.replaceState({tab:'wrong'},'','/wrong');await act(load)}
let refreshPending
function changed(){clearTimeout(refreshPending);refreshPending=setTimeout(()=>{if(live)load().catch(e=>error.value=e.message)},100)}
function focus(){if(!busy.value)load().catch(e=>error.value=e.message)}
watch([kp,mastered],()=>{if(!initialized)return;page.value=0;expanded.value=null;load().catch(e=>{if(live)error.value=e.message})})
watch(page,()=>{if(!initialized)return;expanded.value=null;load().catch(e=>{if(live)error.value=e.message})})
onMounted(async()=>{
 const match=location.pathname.match(/^(?:\/student)?\/wrong\/training\/(\d+)$/);if(match)session.value=Number(match[1])
 if(studentPortal()){const params=new URLSearchParams(location.search);restoreExpanded=Number(params.get('expanded'))||null;kp.value=params.get('kp')||'';mastered.value=params.get('mastered')||'false';page.value=Math.max(0,Number(params.get('page')||1)-1);if(params.get('session'))session.value=Number(params.get('session'))}
 await nextTick();if(!live)return;initialized=true
 await act(load);if(!live)return;window.addEventListener('focus',focus)
 timer=setInterval(()=>{if(!busy.value)load().catch(e=>{if(live)error.value=e.message})},30000)
})
onBeforeUnmount(()=>{live=false;version++;clearInterval(timer);clearTimeout(refreshPending);window.removeEventListener('focus',focus)})
</script>

<template>
<section class="review-workbench" :aria-busy="busy">
 <p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="act(load)">刷新状态</button></p>
 <p v-if="notice" class="review-note" role="status">{{notice}}</p>
 <div class="review-stats" v-if="mode==='review'"><div><small>可作答到期</small><strong>{{summary.due}}</strong></div><div><small>今日正式完成</small><strong>{{summary.today_completed}}</strong></div><div><small>已掌握</small><strong>{{summary.mastered}}</strong></div></div>
 <div class="review-stats" v-else><div><small>全部错题</small><strong>{{stats.total}}</strong></div><div><small>近7天新增</small><strong>{{stats.new_week}}</strong></div><div><small>已掌握</small><strong>{{stats.mastered}}</strong></div></div>
 <p class="muted small">统计按本人全部有效错题计算 · 北京时间</p>
 <p class="review-note" v-if="mode==='review'">重新作答后查看答案和解析。连续3次正式答对即移至已掌握历史；未达标时按1、3、7、14、30天间隔复习，答错回退一档。</p>
 <p v-if="summary.unavailable" class="muted">{{summary.unavailable}}道原题暂不可用，请联系教师处理；不计入可作答到期角标。</p>
 <PracticeWorkbench v-if="session" :key="session" :api="api" :user="user" :initial-session-id="session" embedded @close="close" @updated="changed" />
 <template v-else>
 <section v-if="studentPortal()&&mode==='wrong'&&expanded&&details&&!rows.some(r=>r.wrong_id===expanded)" class="review-card"><h2>保留你的错题定位</h2><div class="formula-text" v-html="render(details.question.content)"></div><QuestionVisuals :content="details.question.visual_content" :api="api" slot="content"/><QuestionOptions :options="details.question.options" :content="details.question.visual_content" :api="api"/><p>{{details.is_mastered?'本题已移至已掌握历史 · '+(sources[details.mastery_source]||'已掌握'):'本题当前不在这一页，原筛选和分页已保留。'}}</p><button v-if="details.is_mastered" class="secondary" @click="masteredHistory">查看这道题的已掌握历史</button></section>
 <div class="review-toolbar"><template v-if="mode==='wrong'"><label>知识点<select v-model="kp"><option value="">全部知识点</option><option v-for="p in points" :key="p">{{p}}</option></select></label><label>掌握状态<select v-model="mastered"><option value="false">待巩固</option><option value="true">已掌握历史</option><option value="all">全部</option></select></label></template><button class="secondary" :disabled="busy" @click="act(load)">刷新</button></div>
 <p v-if="!rows.length&&!busy" class="review-card">{{mode==='review'?'当前没有到期复习，稍后再来。':'没有匹配的错题。'}} <button v-if="kp||mastered!=='false'" class="text-button" @click="kp='';mastered='false'">清除筛选</button></p>
 <article class="review-card" v-for="r in rows" :key="r.wrong_id">
  <div class="review-toolbar"><span class="knowledge-tag" v-for="tag in r.question.knowledge_points||[]" :key="tag">{{tag}}</span><span class="tag">{{r.is_mastered?(sources[r.mastery_source]||'已掌握'):'待巩固'}} · 错误{{r.error_count}}次</span></div>
  <div class="formula-text" v-if="r.available" v-html="render(r.question.content)"></div><template v-if="r.available"><QuestionVisuals :content="r.question.visual_content" :api="api" slot="content"/><QuestionOptions :options="r.question.options" :content="r.question.visual_content" :api="api"/></template><p v-else>原题不可用，请联系教师。</p>
  <p class="muted small">{{r.is_mastered?'已结束本轮复习':'连续正确 '+r.consecutive_correct+' / 3 · 间隔档位 '+r.review_level+' / 4'}} · 下次：{{date(r.next_review_at)}}</p>
  <div class="review-toolbar"><button v-if="mode==='review'" class="primary" :disabled="busy||!r.available" @click="begin(r)">{{r.pending_session_id?'继续 / 查看待复核':'遮住答案重新作答'}}</button><button v-else class="secondary" :disabled="busy||!r.available" @click="expand(r)">{{expanded===r.wrong_id?'收起':'查看错题与解析'}}</button></div>
  <section v-if="expanded===r.wrong_id&&details" class="review-detail">
   <p><strong>你的作答：</strong><span v-html="render(details.response?.answer||'历史记录未提供作答内容')"></span></p><p><strong>正确答案：</strong><span v-html="render(details.question.answer)"></span></p><div class="formula-text" v-html="render(details.question.analysis||'暂无解析')"></div>
   <div class="review-toolbar"><button class="primary" :disabled="busy" @click="begin(details,true)">做3道变式题</button><button v-if="!r.is_mastered" class="secondary" :disabled="busy" @click="master(details)">标记已掌握</button></div>
   <p class="small muted">手动标记仅结束本轮复习，不修改正式成绩或历史错误次数。</p>
   <h3 v-if="details.trainings?.length">强化训练历史</h3><button v-for="t in details.trainings||[]" :key="t.session_id" class="text-button" @click="showSession(t.session_id)">训练 #{{t.session_id}} · {{date(t.created_at)}} · 查看 / 继续</button>
   <h3 v-if="events?.items.length||events?.legacy_history.length">复习与更正历史</h3><p v-for="e in events?.items||[]" :key="e.event_id" class="small">{{date(e.created_at)}} · {{e.kind==='review'?(e.detail.correct?'复习答对':'复习答错'):e.kind==='manual'?'手动标记':e.kind==='training'?'强化训练状态':'错误证据'}} · 版本{{e.revision}} <span v-if="e.transition">· 档位 {{e.transition.before.review_level}} → {{e.transition.after.review_level}}</span></p><p v-for="(e,i) in events?.legacy_history||[]" :key="'legacy'+i" class="small">历史复习 · {{date(e.reviewed_at)}} · {{e.is_correct?'答对':'答错'}}</p>
  </section>
 </article>
 <div class="review-toolbar"><span>共{{total}}道 · 第{{page+1}}页</span><button class="secondary" :disabled="busy||page===0" @click="page--">上一页</button><button class="secondary" :disabled="busy||(page+1)*pageSize>=total" @click="page++">下一页</button></div>
 </template>
</section>
</template>

<style scoped>
.review-workbench{width:100%;min-width:0;margin:0}.review-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.review-stats>div{padding:14px;background:#f5f0e8;border-radius:8px}.review-stats strong{display:block;font-size:var(--metric-size);color:#002147;margin-top:2px}.review-card{background:white;border:1px solid #e5e2dc;border-radius:8px;margin:10px 0;padding:12px 14px;line-height:1.7;overflow-wrap:anywhere}.review-toolbar{display:flex;align-items:end;gap:12px;flex-wrap:wrap;margin:12px 0}.review-toolbar label{display:grid;gap:5px;min-width:0;flex:0 1 240px}.review-toolbar label>select{margin-top:0}.review-toolbar select{width:100%;min-width:0;padding:10px;font:inherit;border:1px solid #c7d1d8;border-radius:6px;background:white}.review-note{background:#f5f0e8;border-left:3px solid #0d7377;padding:16px;line-height:1.7}.review-card>.formula-text,.review-detail{max-width:1000px}.review-detail{border-top:1px solid #e5e2dc;padding-top:12px}.review-workbench :deep(.katex-display){overflow-x:auto;overflow-y:hidden}.review-workbench button:focus-visible,.review-workbench select:focus-visible{outline:3px solid #0d7377;outline-offset:3px}@media(max-width:768px){.review-stats{gap:8px}.review-stats>div{padding:12px}.review-card{padding:16px}.review-toolbar button{min-height:44px}}
</style>
