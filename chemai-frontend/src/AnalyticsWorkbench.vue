<script setup>
import {ref,computed,watch,onMounted,onBeforeUnmount} from 'vue'
import DashboardChart from './DashboardChart.vue'
import StudentInsightsDrawer from './StudentInsightsDrawer.vue'
const props=defineProps({api:Function})
const classes=ref([]),classId=ref(''),source=ref('exam'),panel=ref(null),busy=ref(false),error=ref('')
const heat=ref(null),heatError=ref(''),heatBusy=ref(false),heatPage=ref(0),knowledgePage=ref(0)
const trend=ref([]),trendError=ref(''),trendBusy=ref(false),studentId=ref(null)
const sources={exam:'正式考试',adaptive:'自适应练习',review:'间隔复习',reinforcement:'错题强化',legacy_practice:'历史练习'}
const qualityLabels={untagged:'缺少知识点标签的题目',stale_diagnosis:'待更新的过期诊断',invalid_or_future_exam:'暂不能纳入的考试记录',invalid_practice_score:'分数异常的练习记录'}
const reasons={concept:'概念',calculation:'计算',reading:'审题',forgetting:'遗忘'}
const hasAttention=computed(()=>!!(panel.value?.low_score_students.length||panel.value?.focus_students.length))
const analysisCount=computed(()=>Number(!!(trend.value.length||trendBusy.value||trendError.value))+Number(!!panel.value?.knowledge_points.length)+Number(!!panel.value?.barriers.coverage)+Number(hasAttention.value))
const missingAnalysis=computed(()=>{
 if(!panel.value)return []
 const rows=[]
 if(!trend.value.length&&!trendBusy.value&&!trendError.value)rows.push({id:'trend',label:'考试趋势',text:'暂无可展示的已完成考试趋势。'})
 if(!panel.value.knowledge_points.length)rows.push({id:'knowledge',label:'知识点得分',text:'此来源尚无已覆盖知识点，完成正式作答后可查看。'})
 if(!panel.value.barriers.coverage)rows.push({id:'barriers',label:'四类障碍',text:'尚未形成有效诊断。旧版画像 '+panel.value.barriers.legacy_coverage+' 人，无数据 '+panel.value.barriers.no_data+' 人。'})
 if(!hasAttention.value)rows.push({id:'attention',label:'关注学生',text:'当前没有连续两场低于60%或其他需要关注的学生。'})
 return rows
})
const percent=v=>v==null?'未覆盖':(v*100).toFixed(1)+'%'
let version=0,heatVersion=0,alive=true,initializing=true
function saveLocation(){const params=new URLSearchParams();if(classId.value)params.set('class_id',classId.value);params.set('source',source.value);if(studentId.value)params.set('student_id',studentId.value);history.replaceState(history.state,'','/dashboard?'+params)}
function openStudent(id){studentId.value=id;saveLocation()}
function closeStudent(){studentId.value=null;saveLocation()}
async function load(){
  const current=++version;++heatVersion;panel.value=null;heat.value=null;trend.value=[];error.value='';heatError.value='';trendError.value='';busy.value=true
  if(!classId.value){busy.value=false;return}
  saveLocation()
  try{const result=await props.api(`/dashboard/class/${classId.value}?source=${source.value}`);if(!alive||current!==version)return;panel.value=result;const requests=[];if(result.heatmap&&heatPage.value===0){heat.value=result.heatmap;heatBusy.value=false}else requests.push(loadHeat(current));if(Array.isArray(result.trend)){trend.value=result.trend;trendBusy.value=false}else requests.push(loadTrend(current));await Promise.all(requests)}
  catch(e){if(alive&&current===version){error.value=e.message;if([403,404].includes(e.status)){studentId.value=null;panel.value=null;heat.value=null;trend.value=[]}}}
  finally{if(alive&&current===version)busy.value=false}
}
async function loadHeat(current=version){
  const request=++heatVersion;heatBusy.value=true;heatError.value=''
  try{const result=await props.api(`/dashboard/class/${classId.value}/heatmap?source=${source.value}&offset=${heatPage.value*20}&limit=20`);if(alive&&current===version&&request===heatVersion)heat.value=result}
  catch(e){if(alive&&current===version&&request===heatVersion){heatError.value=e.message;if([403,404].includes(e.status)){panel.value=null;heat.value=null;trend.value=[];studentId.value=null;error.value=e.message}}}
  finally{if(alive&&current===version&&request===heatVersion)heatBusy.value=false}
}
async function loadTrend(current=version){
  trendBusy.value=true;trendError.value=''
  try{const result=await props.api(`/dashboard/class/${classId.value}/trend`);if(alive&&current===version)trend.value=result.items}
  catch(e){if(alive&&current===version){trendError.value=e.message;if([403,404].includes(e.status)){panel.value=null;heat.value=null;studentId.value=null;error.value=e.message}}}
  finally{if(alive&&current===version)trendBusy.value=false}
}
async function initialize(){
  busy.value=true;error.value=''
  try{const result=await props.api('/dashboard/classes');if(!alive)return;classes.value=result.items;const params=new URLSearchParams(location.search);const requested=params.get('class_id');if(requested&&!classes.value.some(c=>String(c.class_id)===requested)){error.value='所选班级已不可访问，请重新选择任教班级。';classId.value='';return}source.value=params.get('source') in sources?params.get('source'):'exam';classId.value=requested||classes.value[0]?.class_id||'';studentId.value=Number(params.get('student_id'))||null;initializing=false;await load()}
  catch(e){if(alive)error.value=e.message}
  finally{initializing=false;if(!classId.value||error.value)busy.value=false}
}
watch([classId,source],()=>{if(initializing)return;studentId.value=null;heatPage.value=0;knowledgePage.value=0;load()},{flush:'sync'})
watch(heatPage,()=>{if(!initializing)loadHeat()})
function refreshed(){if(classId.value)load()}
onMounted(()=>{initialize();window.addEventListener('warning-updated',refreshed)})
onBeforeUnmount(()=>{alive=false;++version;++heatVersion;window.removeEventListener('warning-updated',refreshed)})
</script>
<template>
  <section class="analytics-workbench">
    <div class="dashboard-filters">
      <label>任教班级<select v-model="classId" aria-label="任教班级"><option value="" disabled>请选择班级</option><option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{c.name}}</option></select></label>
      <label>学习数据来源<select v-model="source" aria-label="学习数据来源"><option v-for="(name,key) in sources" :key="key" :value="key">{{name}}</option></select></label>
      <button class="secondary" :disabled="busy" @click="classes.length?load():initialize()">刷新学情</button>
      <span class="dashboard-scope">考试与各类练习分开统计</span>
    </div>
    <p v-if="busy" class="dashboard-loading" role="status">正在汇总班级学情…</p>
    <p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="classId?load():initialize()">重试</button></p>
    <div v-if="!busy&&!classes.length&&!error" class="empty"><h2>请先由学校配置化学任教班级</h2><p>配置完成后，刷新即可查看班级名单与正式学习结果。</p></div>
    <template v-if="panel">
      <div class="dashboard-kpis">
        <article><span>班级人数</span><strong>{{panel.overview.total_students}}<small>人</small></strong></article>
        <article><span>正式考试场次</span><strong>{{panel.overview.exam_count}}<small>场</small></strong></article>
        <article><span>需关注学生 · 已去重</span><strong>{{panel.overview.attention_count}}<small>人</small></strong></article>
        <article><span>最近考试平均分</span><strong>{{panel.overview.recent_exam_avg==null?'—':panel.overview.recent_exam_avg.toFixed(1)}}<small>百分制</small></strong></article>
      </div>
      <p class="dashboard-source-summary"><b>{{sources[source]}}</b><span>正式作答 {{panel.overview.source_mastery.sample_count}} 题</span><span>得分率 {{percent(panel.overview.source_mastery.score_rate)}}</span><span>完全答对率 {{percent(panel.overview.source_mastery.accuracy)}}</span></p>

      <div v-if="analysisCount" class="dashboard-analysis-grid" :class="{'single-analysis':analysisCount===1}">
        <section v-if="trend.length||trendBusy||trendError" class="dashboard-section dashboard-trend">
          <header class="dashboard-section-heading"><h2>最近5次考试平均分</h2><button class="text-button" :disabled="trendBusy" @click="loadTrend()">刷新趋势</button></header>
          <p v-if="trendBusy" role="status">正在读取考试趋势…</p>
          <p v-if="trendError" class="error" role="alert">{{trendError}} <button class="text-button" @click="loadTrend()">重试趋势</button></p>
          <DashboardChart v-if="!trendError&&trend.length" type="line" title="班级考试平均分" :labels="trend.map(r=>r.name)" :values="trend.map(r=>r.percent_score)"/>
          <details class="dashboard-note"><summary>趋势统计口径</summary><p>{{panel.meta.trend_note}}。仅显示真实已有考试，不补虚拟趋势。</p></details>
        </section>
        <section v-if="panel.knowledge_points.length" class="dashboard-section dashboard-knowledge"><header class="dashboard-section-heading"><h2>知识点班级得分率</h2><span class="muted small">前8项</span></header><DashboardChart title="知识点得分率" :labels="panel.knowledge_points.slice(0,8).map(k=>k.knowledge_point)" :values="panel.knowledge_points.slice(0,8).map(k=>k.score_rate*100)"/><p class="dashboard-chart-note">得分率包含部分得分，全部知识点及题量见下方明细。</p></section>
        <section v-if="panel.barriers.coverage" class="dashboard-section dashboard-barriers"><header class="dashboard-section-heading"><h2>四类障碍构成</h2></header><DashboardChart type="doughnut" title="四类障碍" :labels="Object.values(reasons)" :values="Object.keys(reasons).map(r=>panel.barriers.values[r]*100)"/><p class="dashboard-chart-note">有效覆盖 {{panel.barriers.coverage}} 人 · 旧版画像 {{panel.barriers.legacy_coverage}} 人（未混算） · 无数据 {{panel.barriers.no_data}} 人</p></section>
        <section v-if="hasAttention" class="dashboard-section dashboard-attention">
          <header class="dashboard-section-heading"><h2>需要关注</h2><span class="muted small">{{panel.overview.attention_count}} 名学生</span></header>
          <div v-if="panel.low_score_students.length" class="attention-group"><h3>连续两场低于60%的学生</h3><div class="low-students"><button v-for="s in panel.low_score_students" :key="s.student_id" class="low-student secondary" @click="openStudent(s.student_id)"><strong>{{s.name}} · 需关注</strong><span v-for="exam in s.low_score_exams" :key="exam.key">{{exam.title}} {{percent(exam.score_rate)}}</span></button></div></div>
          <div v-if="panel.focus_students.length" class="attention-group"><h3>重点关注学生</h3><div class="focus-students"><button class="secondary" v-for="s in panel.focus_students" :key="s.student_id" @click="openStudent(s.student_id)"><strong>{{s.name}}</strong><span>{{s.reasons.join('；')}}</span></button></div></div>
          <details class="dashboard-note"><summary>连续低分判定规则</summary><p>比较最近两场不同考试；每场采用最新完成尝试，满60%不触发。成绩条件即时计算，不等待每日预警检查。</p></details>
        </section>
      </div>

      <section v-if="missingAnalysis.length" class="analysis-status-summary" aria-label="分析数据状态">
        <header v-if="!analysisCount" class="analysis-status-heading"><h2>学情分析</h2><p>{{panel.overview.total_students?'完成学习任务后，这里会逐步呈现班级的学习情况。':'配置班级名单并积累正式作答后，即可查看学习分析。'}}</p></header>
        <dl class="analysis-status-list"><div v-for="item in missingAnalysis" :key="item.id"><dt>{{item.label}}</dt><dd><span>{{item.text}}</span><button v-if="item.id==='trend'" class="text-button" @click="loadTrend()">刷新趋势</button></dd></div></dl>
        <details class="dashboard-note"><summary>统计与判定说明</summary><p>{{panel.meta.trend_note}}。趋势仅显示真实已有考试，不补虚拟数据；知识点得分率包含部分得分，四类障碍不与旧版画像混算。</p><p>连续低分比较最近两场不同考试，每场采用最新完成尝试，满60%不触发；成绩条件即时计算，不等待每日预警检查。</p></details>
      </section>

      <section class="dashboard-section dashboard-detail-group" aria-label="学生与知识点明细">
        <details class="dashboard-detail" :open="panel.knowledge_points.length>0">
          <summary><span>全部知识点</span><small>共 {{panel.knowledge_points.length}} 项</small></summary>
          <div class="dashboard-detail-content">
            <details v-if="panel.top_errors?.length" class="dashboard-note"><summary>查看错题率Top8</summary><ol><li v-for="kp in panel.top_errors" :key="kp.knowledge_point">{{kp.knowledge_point}}：{{percent(kp.error_rate)}}（错{{kp.error_count}}／共{{kp.sample_count}}题）</li></ol></details>
            <div v-if="panel.knowledge_points.length" class="dashboard-table"><table><thead><tr><th>知识点</th><th>班级得分率</th><th>完全答对率</th><th>错题率</th><th>错误／题量</th></tr></thead><tbody><tr v-for="kp in panel.knowledge_points.slice(knowledgePage*20,(knowledgePage+1)*20)" :key="kp.knowledge_point"><th>{{kp.knowledge_point}}</th><td>{{percent(kp.score_rate)}}</td><td>{{percent(kp.accuracy)}}</td><td>{{percent(kp.error_rate)}}</td><td>{{kp.error_count}}／{{kp.sample_count}}</td></tr></tbody></table></div>
            <p v-else class="muted small">请先积累此来源的正式作答，再查看知识点得分。</p>
            <div v-if="knowledgePage>0||panel.knowledge_points.length>20" class="dashboard-pages"><button class="secondary" :disabled="knowledgePage===0" @click="knowledgePage--">上一页知识点</button><span>共{{panel.knowledge_points.length}}项</span><button class="secondary" :disabled="(knowledgePage+1)*20>=panel.knowledge_points.length" @click="knowledgePage++">下一页知识点</button></div>
          </div>
        </details>
        <details class="dashboard-detail" :open="!!heat?.items.length||!!heatError||heatBusy">
          <summary><span>学生 × 知识点得分率热力图</span><small v-if="heat">{{heat.total}} 名学生</small></summary>
          <div class="dashboard-detail-content">
            <div class="dashboard-section-heading"><p class="small muted">格内为得分率；未覆盖与0分分别展示。点击学生查看详细学情。</p><button class="text-button" :disabled="heatBusy" @click="loadHeat()">刷新热力图</button></div>
            <p v-if="heatBusy" role="status">正在读取热力图…</p><p v-if="heatError" class="error" role="alert">{{heatError}} <button class="text-button" @click="loadHeat()">重试热力图</button></p>
            <div v-if="heat&&!heatError" class="dashboard-table"><table v-if="heat.items.length"><thead><tr><th>学生</th><th v-for="kp in heat.knowledge_points" :key="kp">{{kp}}</th></tr></thead><tbody><tr v-for="s in heat.items" :key="s.student_id" :class="{'low-row':s.low_score}"><th><button class="text-button" @click="openStudent(s.student_id)">{{s.name}}</button><span v-if="s.low_score" class="tag">连续低分</span></th><td v-for="kp in heat.knowledge_points" :key="kp" :style="{background:s.cells[kp].score_rate==null?'transparent':`rgba(0,33,71,${.04+s.cells[kp].score_rate*.16})`}">{{percent(s.cells[kp].score_rate)}}</td></tr></tbody></table><p v-if="!heat.knowledge_points.length" class="muted small">此来源尚无已覆盖知识点，可点击学生查看其他来源的学情。</p><p v-if="!heat.items.length" class="muted small">当前没有学生记录，配置班级名单后可在这里查看。</p><div v-if="heatPage>0||heat.total>20" class="dashboard-pages"><button class="secondary" :disabled="heatPage===0||heatBusy" @click="heatPage--">上一页学生</button><span>共{{heat.total}}名学生</span><button class="secondary" :disabled="(heatPage+1)*20>=heat.total||heatBusy" @click="heatPage++">下一页学生</button></div></div>
          </div>
        </details>
      </section>
      <details class="dashboard-note dashboard-data-note"><summary>数据范围与说明 · {{new Date(panel.meta.as_of).toLocaleString('zh-CN')}}</summary><p>当前班级名单、当前教师可见数据。{{panel.meta.correctness}}</p><p v-if="Object.keys(panel.meta.quality).length">数据说明：<span v-for="(count,key) in panel.meta.quality" :key="key">{{qualityLabels[key]||'其他缺失证据'}} {{count}} 条；</span>缺失或无效证据未被虚构补齐。</p></details>
    </template>
    <StudentInsightsDrawer v-if="studentId&&classId" :key="classId+':'+studentId" :api="api" :class-id="classId" :student-id="studentId" :source="source" @close="closeStudent"/>
  </section>
</template>
<style scoped>
.analytics-workbench{width:100%;min-width:0;font-size:13px}
.dashboard-filters{display:flex;align-items:end;gap:12px;flex-wrap:wrap;margin-bottom:14px}
.dashboard-filters label{min-width:0;flex:0 1 200px;font-size:12px}
.dashboard-filters select{width:100%;min-width:0;padding:8px 10px;margin-top:5px;font-size:13px;height:38px}
.dashboard-filters>.secondary{padding:8px 14px;height:38px;font-size:12px}
.dashboard-scope{margin-left:auto;align-self:center;color:#6b7280;font-size:11px}
.dashboard-loading{margin:12px 0;color:#6b7280}
.dashboard-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:0 0 12px;background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:12px 0}
.dashboard-kpis article{display:flex;flex-direction:column;gap:5px;padding:0 16px;min-width:0;border-right:1px solid #e5e7eb}
.dashboard-kpis article:last-child{border-right:0}
.dashboard-kpis strong{font-size:24px;line-height:1.25;font-weight:600;color:#002147;font-variant-numeric:tabular-nums}
.dashboard-kpis strong small{margin-left:7px;font-size:11px;color:#6b7280;font-weight:400}
.dashboard-kpis span{font-size:12px;color:#6b7280;line-height:1.5}
.dashboard-source-summary{display:flex;gap:8px 20px;flex-wrap:wrap;font-size:12px;color:#6b7280;margin-bottom:14px}
.dashboard-source-summary b{color:#002147;font-weight:500}
.dashboard-analysis-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:12px;align-items:start}.dashboard-analysis-grid.single-analysis{grid-template-columns:minmax(0,1fr)}.dashboard-analysis-grid>.dashboard-section{display:flex;flex-direction:column}
.dashboard-analysis-grid>.dashboard-section:last-child:nth-child(odd){grid-column:1/-1}
@media(min-width:601px){.dashboard-analysis-grid>.dashboard-attention:last-child:nth-child(odd){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:20px}.dashboard-attention:last-child:nth-child(odd)>.dashboard-section-heading,.dashboard-attention:last-child:nth-child(odd)>.dashboard-note{grid-column:1/-1}.dashboard-attention:last-child:nth-child(odd)>.attention-group+.attention-group{border-top:0;margin-top:0;padding-top:0}}
.dashboard-section{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:14px;min-width:0}
.dashboard-section-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:12px}
.dashboard-section h2{font-size:15px;line-height:1.5;margin:0;font-weight:600}
.dashboard-section-heading>.text-button{padding:2px 0;font-size:12px;flex-shrink:0}
.dashboard-section-heading>.small{font-size:11px}

.dashboard-chart-note{font-size:11px;color:#6b7280;line-height:1.7;margin-top:10px}
.dashboard-note{font-size:11px;color:#6b7280;line-height:1.8;margin-top:12px}
.dashboard-note summary{cursor:pointer;color:#6b7280}
.dashboard-note p{margin-top:6px}
.dashboard-note ol{padding-left:20px}
.dashboard-attention{max-height:350px;overflow:auto}
.attention-group+.attention-group{border-top:1px solid #e5e7eb;margin-top:12px;padding-top:12px}
.attention-group h3{font-size:12px;line-height:1.6;margin:0 0 6px;font-weight:500;color:#002147}
.attention-group p{font-size:12px}
.low-students,.focus-students{display:grid;grid-template-columns:1fr;gap:8px}
.low-student,.focus-students button{max-width:100%;text-align:left;padding:10px 12px;font-size:12px}
.low-student{border-left:3px solid #b43c28!important;background:#faf8f5!important}
.low-student span,.focus-students span{display:block;font-size:11px;margin-top:4px;white-space:normal;line-height:1.7}
.low-row th{border-left:3px solid #b43c28}
.dashboard-detail-group{padding:0}
.dashboard-detail+.dashboard-detail{border-top:1px solid #e5e7eb}
.dashboard-detail>summary{padding:12px 16px;font-size:13px;font-weight:500;cursor:pointer;color:#002147}
.dashboard-detail>summary small{margin-left:10px;color:#6b7280;font-size:11px;font-weight:400}
.dashboard-detail-content{padding:0 16px 14px}
.dashboard-detail-content>.dashboard-note{margin-top:0;margin-bottom:10px}
.dashboard-table{max-width:100%;overflow:auto}
.dashboard-table table{width:100%;border-collapse:collapse;font-size:12px}
.dashboard-table th,.dashboard-table td{padding:10px;text-align:left;border-bottom:1px solid #e5e7eb;white-space:nowrap}
.dashboard-table thead th{background:#faf8f5;color:#6b7280;font-weight:500}
.dashboard-pages{display:flex;justify-content:space-between;gap:8px;margin-top:14px;align-items:center;flex-wrap:wrap;font-size:11px;color:#6b7280}
.dashboard-pages button{font-size:12px;padding:7px 12px}
.dashboard-data-note{margin:14px 0 0}
.analysis-status-summary{margin-bottom:14px;border:1px solid #e5e7eb;border-radius:8px;background:#fff;padding:0 16px}
.analysis-status-heading{display:flex;align-items:baseline;gap:14px;padding:12px 0 10px;border-bottom:1px solid #e5e7eb}
.analysis-status-heading h2{font-size:14px;line-height:1.6;flex-shrink:0;margin:0}
.analysis-status-heading p{font-size:12px;color:#6b7280;line-height:1.7}
.analysis-status-list{margin:0}
.analysis-status-list>div{display:grid;grid-template-columns:110px minmax(0,1fr);gap:12px;align-items:baseline;padding:9px 0;border-bottom:1px solid #e5e7eb}
.analysis-status-list>div:last-child{border-bottom:0}
.analysis-status-list dt{font-size:12px;color:#002147;font-weight:500}
.analysis-status-list dd{display:flex;align-items:baseline;justify-content:space-between;gap:14px;font-size:12px;color:#6b7280;line-height:1.7;margin:0}
.analysis-status-list button{font-size:11px;padding:0;white-space:nowrap}
.analysis-status-summary>.dashboard-note{padding:9px 0 12px;margin:0;border-top:1px solid #e5e7eb}

@media(max-width:900px){.dashboard-scope{display:none}.dashboard-analysis-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.dashboard-kpis article{padding:0 14px}.dashboard-kpis span{font-size:11px}}
@media(max-width:600px){.dashboard-filters{gap:10px;margin-bottom:14px}.dashboard-filters label{flex:1;min-width:120px}.dashboard-filters>.secondary{height:36px}.dashboard-kpis{grid-template-columns:repeat(2,minmax(0,1fr));padding:0}.dashboard-kpis article{padding:12px 14px}.dashboard-kpis article:nth-child(2){border-right:0}.dashboard-kpis article:nth-child(-n+2){border-bottom:1px solid #e5e7eb}.dashboard-kpis strong{font-size:22px}.dashboard-source-summary{gap:4px 14px;font-size:11px;margin-bottom:14px}.dashboard-source-summary b{flex-basis:100%}.dashboard-analysis-grid{grid-template-columns:1fr;gap:12px;margin-bottom:12px}.analysis-status-summary{padding:0 14px}.analysis-status-heading{display:block;padding:14px 0 10px}.analysis-status-heading p{font-size:11px;margin-top:5px}.analysis-status-list>div{grid-template-columns:80px minmax(0,1fr);gap:4px 10px;padding:10px 0}.analysis-status-list dd{display:block;font-size:11px}.analysis-status-list button{display:block;margin-top:4px}.dashboard-section{padding:14px}.dashboard-detail-group{padding:0}.dashboard-detail>summary{padding:13px 14px;font-size:12px}.dashboard-detail>summary small{font-size:10px}.dashboard-detail-content{padding:0 14px 14px}.dashboard-section h2{font-size:14px}}
</style>
