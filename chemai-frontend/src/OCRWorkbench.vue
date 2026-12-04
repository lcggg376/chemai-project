<script setup>
import QuestionVisuals from './QuestionVisuals.vue'
import QuestionOptions from './QuestionOptions.vue'
import {ref,computed,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {render,renderOCR} from './formula.js'
import OCRQuestionFields from './OCRQuestionFields.vue'
import OCRRegionEditor from './OCRRegionEditor.vue'
import OCRPagePreview from './OCRPagePreview.vue'
import OCRRecognizedContent from './OCRRecognizedContent.vue'
import {buildOCRPageReview} from './ocrReview.js'
const props=defineProps({api:Function,initialPurpose:{type:String,default:'answer_sheet'},embedded:Boolean})
const classes=ref([]),classId=ref(''),students=ref([]),papers=ref([]),banks=ref([]),capabilities=ref(null)
const batch=ref(null),historyRows=ref([]),historyTotal=ref(0),historyPage=ref(0),purpose=computed(()=>props.initialPurpose),files=ref([]),reprocess=ref(false)
const busy=ref(false),error=ref(''),notice=ref(''),dirty=ref(false),uploading=ref(false),section=ref('pages')
const pageId=ref(null),pageText=ref(''),pageMultiple=ref(false),selectedPages=ref([]),previewUrl=ref(''),previewError=ref('')
const paperId=ref(''),paper=ref(null),paperForm=ref(null),paperReviewed=ref(false),studentId=ref(''),takenAt=ref(''),groupSheet=ref('')
const sheetId=ref(null),answerIndex=ref(0),answerEdit=ref(null),publishMode=ref(''),targetRecord=ref(''),revisionReason=ref(''),selectedSheets=ref([])
const draftId=ref(null),draftEdit=ref(null),draftLabel=ref(''),draftSources=ref([]),bankId=ref(''),importReviewed=ref(false),newVersion=ref(false),replaceVisuals=ref(false)
const chatOpen=ref(false),conversation=ref(null),chatText=ref(''),chatBusy=ref(false)
const resultItems=ref([]),formulaSelection=ref(null)
const conflict=ref(false),latestConflict=ref(null)
const textEditing=ref(false),regionDirty=ref(false),imageToolsOpen=ref(false)
const imageTools=ref(null)
const updatedImageDraft=ref(null)
const deleteTarget=ref(null),deletedBatch=ref(null)
const previewDocument=ref(null),conversionOpen=ref(false)
const paperDraftVersions=ref([]),historicalJobs=ref(null),groupEdit=ref(null),groupSelection=ref([])
let alive=true,loadVersion=0,previewVersion=0,classVersion=0,historyVersion=0,pollTimer=null,controller=null,previewPage=null
const key=()=>crypto.randomUUID()
const request=(path,method='GET',body)=>props.api('/ocr'+path,{method,...(body?{body:JSON.stringify(body)}:{})})
const types={choice:'单选',fill_blank:'填空',calculation:'计算',experiment:'实验'}
const statuses={processing:'处理中',needs_review:'待核对',partial:'部分已保存',complete:'已完成',failed:'处理失败',cancelled:'已取消'}
const stages={prepare:'准备页面',document:'文档路由',ocr:'百度识别',extract:'提取内容',grade:'建议批改'}
const contentErrors={ambiguous_question_draft_sources:'同题号存在多份来源草稿，请核对来源后再提取',published_question_draft_source_conflict:'已入库题目的起始页发生变化，请核对原题与来源后处理',invalid_extracted_question_fields:'AI返回的题目字段格式不正确，原识别文字已保留；可重试提取或手动补题',invalid_processed_result:'提取结果未通过校验，原识别文字已保留；可重试或手动补题',extracted_formula_missing:'AI提取遗漏了已恢复的公式；请重试提取或手动补录',unmapped_confirmed_image_region:'图片题号无法对应提取结果；请核对区域题号后重新提取',invalid_extracted_options:'AI返回的四个选项不完整；请核对或手动补录',model_cannot_create_asset_references:'AI返回了未经授权的插图引用，请重新提取',llm_output_truncated:'AI提取结果超出输出长度，原页已保留；请重试或按题目拆分资料',incomplete_extracted_questions:'AI提取的题目不完整，原页已保留；请重试提取或核对题号',ambiguous_extracted_question_labels:'提取题号重复或不明；请核对后分题补录',question_image_materialization_failed:'插图生成失败，请检查保存的区域和原页后重试',content_document_limit:'图文内容过大，请减少区域或分题处理'}
const jobStates={pending:'等待',running:'处理中',succeeded:'已完成',failed:'失败',cancelled:'已取消'}
const pageStates={unsubmitted:'未识别',pending:'排队中',running:'识别中',waiting:'等待重试',succeeded:'已识别',failed:'识别失败'}
const pageIssues={baidu_rate_limited:'识别服务限流',baidu_timeout_or_network:'识别服务超时或网络异常',baidu_quota_exhausted:'识别额度已用完',baidu_auth_failed:'识别服务鉴权失败',baidu_not_configured:'识别服务未配置',baidu_response_too_large:'识别结果超出大小限制',permission_changed:'访问权限已变更',cancelled_or_changed:'处理已取消或来源已更新'}
const isPaperBatch=computed(()=>batch.value?.purpose==='question_paper')
const paperProgress=computed(()=>batch.value?.progress)
const suggestedPaperGroups=computed(()=>paperProgress.value?.suggested_paper_groups||[])
const pageCounts=computed(()=>paperProgress.value?.page_counts||{})
const questionCounts=computed(()=>paperProgress.value?.question_counts||{})
const waitingQuestions=computed(()=>paperProgress.value?.pending_questions?.filter(item=>item.reason==='waiting_for_page').length||0)
const paperPages=computed(()=>paperProgress.value?.pages||batch.value?.pages||[])
const sourcePageIndex=computed(()=>paperPages.value.findIndex(page=>page.page_id===pageId.value))
const paperDrafts=computed(()=>{
 const drafts=batch.value?.drafts||[]
 if(paperProgress.value)return paperDraftVersions.value
 const order=new Map(paperPages.value.map((page,index)=>[page.page_id,index]))
 const sourceOrder=d=>order.get(d.sources[0]?.page_id)??Infinity
 return [...drafts].sort((a,b)=>sourceOrder(a)-sourceOrder(b)||String(a.label).localeCompare(String(b.label),'zh-CN',{numeric:true})).map(draftSummary)
})
const freeGroupFiles=computed(()=>{
 const assigned=new Set(groupEdit.value?.groups.flat()||[])
 return batch.value?.files.filter(file=>!assigned.has(file.file_id))||[]
})
const groupChanged=computed(()=>!!groupEdit.value&&JSON.stringify(groupEdit.value.groups)!==groupEdit.value.original)
const hasEdits=computed(()=>dirty.value||regionDirty.value||groupChanged.value)
const selectedPage=computed(()=>batch.value?.pages.find(p=>p.page_id===pageId.value))
const pageReview=computed(()=>buildOCRPageReview(selectedPage.value,batch.value?.sheets))
const paperInGrading=computed(()=>batch.value?.purpose==='answer_sheet'&&pageReview.value.questions.length>0&&!pageReview.value.linkedAnswers.length&&!pageReview.value.unverifiedAnswers.some(a=>a.studentAnswer.trim()))
const batchHasAnswers=computed(()=>batch.value?.pages.some(p=>buildOCRPageReview(p).unverifiedAnswers.some(a=>a.studentAnswer.trim())))
const canConvertPaper=computed(()=>batch.value?.purpose==='answer_sheet'&&!batch.value.active&&!batch.value.cancelled&&!batch.value.sheets.length&&!batch.value.drafts.length&&!batchHasAnswers.value)
const canRefreshDraftContent=computed(()=>batch.value?.purpose==='question_paper'&&selectedPage.value&&!batch.value.active&&!batch.value.cancelled&&!dirty.value&&!regionDirty.value)
const sheet=computed(()=>batch.value?.sheets.find(s=>s.sheet_id===sheetId.value))
const answer=computed(()=>sheet.value?.answers[answerIndex.value])
const draft=computed(()=>batch.value?.drafts.find(d=>d.draft_id===draftId.value))
const formulaIssues=computed(()=>selectedPage.value?.content_document?.formulas.filter(f=>f.status==='needs_review')||[])
const extractionNotes=computed(()=>batch.value?.pages.flatMap(p=>(p.extracted?.notes||[]).map(text=>({page_id:p.page_id,number:p.number,text})))||[])
const draftMissing=computed(()=>{const q=draftEdit.value;if(!q)return [];const missing=[];if(!draftLabel.value.trim())missing.push('题号');if(!q.content.trim())missing.push('题干');if(q.question_type==='choice'&&(!q.options||q.options.length!==4||q.options.some(x=>!x.trim())))missing.push('四个选项');if(!q.answer.trim()||q.question_type==='choice'&&!/^[A-D]$/.test(q.answer))missing.push('标准答案');if(!q.knowledge_points?.length)missing.push('知识点');return missing})
const importedCurrent=computed(()=>draft.value?.imports.some(r=>r.revision===draft.value.revision))
const importReady=computed(()=>!dirty.value&&draft.value?.audit&&draft.value.audit.overall!=='blocked'&&!draftMissing.value.length)
const draftStatuses={saved:'已入库',review:'待核对',incomplete:'待补全'}
function draftSummary(d){
 const review_state=d.imports.some(r=>r.revision===d.revision)?'saved':d.data.answer&&d.data.knowledge_points?.length?'review':'incomplete'
 return {draft_id:d.draft_id,revision:d.revision,label:d.label,page_id:d.sources[0]?.page_id,review_state}
}
function editSourceText(){if(regionDirty.value)return;imageToolsOpen.value=false;textEditing.value=true}
async function cancelSourceText(){pageText.value=selectedPage.value?.text||'';pageMultiple.value=!!selectedPage.value?.geometry?.multiple_students;dirty.value=false;textEditing.value=false;if(isPaperBatch.value)await act(refreshPaperPage)}
async function openDraftImages(){const id=draftSources.value[0]||pageId.value;if(id&&await choosePage(id)){section.value='pages';imageToolsOpen.value=true;await nextTick();imageTools.value?.scrollIntoView?.({block:'start'});imageTools.value?.focus?.({preventScroll:true})}}
async function useUpdatedImages(){replaceVisuals.value=true;touch();await saveDraft()}
const canRecognize=computed(()=>{
 if(!batch.value||batch.value.cancelled||batch.value.active)return false
 if(isPaperBatch.value&&paperProgress.value)return pageCounts.value.unsubmitted>0&&paperPages.value.every(page=>page.preview_ready)
 return !batch.value.sheets.some(s=>s.record_id)&&!batch.value.drafts.some(d=>d.imports.length)&&batch.value.pages.every(p=>p.preview_ready)
})
const canExtractPaper=computed(()=>isPaperBatch.value&&!batch.value.cancelled&&(paperProgress.value?.can_extract??questionCounts.value.ready>0))
const canConfirmSplit=computed(()=>!batch.value?.cancelled&&!batch.value?.active&&suggestedPaperGroups.value.length>0)
const canRetryPaper=computed(()=>!batch.value?.cancelled&&!!paperProgress.value?.can_retry)
const showPaperStart=computed(()=>!batch.value?.cancelled&&(paperProgress.value?!!pageCounts.value.unsubmitted:canRecognize.value))
const pendingConfirmations=computed(()=>sheet.value?.answers.filter(a=>!a.confirmed).length||0)
const totalScore=computed(()=>sheet.value?.answers.reduce((sum,a)=>sum+Number(a.final_score||0),0)||0)
const totalMaximum=computed(()=>sheet.value?.answers.reduce((sum,a)=>sum+Number(a.max_score),0)||0)
function question(value={}){return {visual_content:value.visual_content||{blocks:[]},content:value.content||'',question_type:value.question_type||'choice',options:value.options?.map(x=>typeof x==='string'?x:x.text)||['','','',''],answer:value.answer||'',analysis:value.analysis||'',knowledge_points:value.knowledge_points||[],difficulty:value.difficulty||'medium'}}
function questionPayload(value){return {...value,options:value.question_type==='choice'?value.options:null}}
function localTime(value){const date=value?new Date(value):new Date();return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16)}
function uploadTime(value){return value?new Date(value).toLocaleString():''}
function compactPaperName(name){
 const stem=(name||'').replace(/\.(?:pdf|jpe?g|png|bmp|webp)$/i,'').trim()
 const characters=Array.from(stem)
 return characters.length>24?characters.slice(0,17).join('')+'…'+characters.slice(-6).join(''):stem
}
function batchName(item){return item.purpose==='question_paper'?compactPaperName(item.name||item.files?.[0]?.name)||'试卷导入':'批次 #'+item.batch_id}
function fileLabel(id){
 const index=batch.value?.files.findIndex(file=>file.file_id===id)??-1
 return index<0?'文件':'文件'+(index+1)
}
function groupFileLabel(id){
 const file=batch.value?.files.find(candidate=>candidate.file_id===id)
 const stem=compactPaperName(file?.name)
 return fileLabel(id)+(stem?' · '+stem:'')
}
function pageLabel(p){
 if(!p)return '来源页'
 const label='第'+(p.printed_number??p.number+1)+'页'
 return isPaperBatch.value&&batch.value.files.length>1?fileLabel(p.file_id)+' · '+label:label
}
function pageLabelById(id){return pageLabel(paperPages.value.find(p=>p.page_id===id))}
function jobPlace(job){
 if(job.page_id)return pageLabelById(job.page_id)
 return job.file_id?fileLabel(job.file_id):''
}
function progressIssue(reason){return reason==='waiting_for_page'?'等待补齐来源页':pageIssues[reason]||contentErrors[reason]||reason||'需要核对'}
function touch(){dirty.value=true}
function selectFormulaText(event){const input=event.target;formulaSelection.value={pageId:pageId.value,start:input.selectionStart,end:input.selectionEnd,text:pageText.value.slice(input.selectionStart,input.selectionEnd)}}
function useFormula(formula){const selection=formulaSelection.value;if(!selection||selection.pageId!==pageId.value||selection.start===selection.end||pageText.value.slice(selection.start,selection.end)!==selection.text){error.value='请先在识别内容中选中需要替换的文字';return}pageText.value=pageText.value.slice(0,selection.start)+'$'+formula.latex+'$'+pageText.value.slice(selection.end);formulaSelection.value=null;touch()}
function leave(){if(!hasEdits.value)return true;if(!window.confirm('当前有未保存的修改，放弃并继续？'))return false;dirty.value=false;regionDirty.value=false;closeGroupEditor();return true}
async function chooseSection(next){if(next===section.value||busy.value||chatBusy.value||!leave())return;regionDirty.value=false;textEditing.value=false;imageToolsOpen.value=false;pageText.value=selectedPage.value?.text||'';hydrateDraft();hydrateAnswer();section.value=next;if(isPaperBatch.value)await act(refreshPaperSection)}
function navigation(event){if(busy.value||chatBusy.value||!leave()){event.preventDefault();nextTick(()=>{if(alive&&batch.value)locationState()})}}
function beforeUnload(event){if(hasEdits.value||uploading.value){event.preventDefault();event.returnValue=''}}
function locationState(){const params=new URLSearchParams();if(props.embedded)params.set('mode','ocr');if(batch.value)params.set('batch',batch.value.batch_id);if(sheetId.value)params.set('sheet',sheetId.value);history.replaceState({tab:props.embedded?'create':'ocr'},'',(props.embedded?'/workbench':'/ocr-grading')+(params.size?'?'+params:''))}
function newUpload(){if(busy.value||!leave())return;clear();locationState()}
function revokePreview(){if(previewUrl.value)URL.revokeObjectURL(previewUrl.value);previewUrl.value='';previewPage=null}
function clear(){conversionOpen.value=false;previewDocument.value=null;deleteTarget.value=null;++loadVersion;++previewVersion;controller?.abort();clearTimeout(pollTimer);revokePreview();batch.value=null;pageId.value=null;sheetId.value=null;draftId.value=null;answerEdit.value=null;draftEdit.value=null;pageText.value='';paperForm.value=null;conversation.value=null;selectedSheets.value=[];selectedPages.value=[];resultItems.value=[];dirty.value=false;updatedImageDraft.value=null;regionDirty.value=false;textEditing.value=false;conflict.value=false;latestConflict.value=null;historicalJobs.value=null;paperDraftVersions.value=[];closeGroupEditor()}
function clearProtectedBatch(status,id=batch.value?.batch_id){
 if(status!==404||!batch.value||batch.value.batch_id===id){clear();++classVersion;students.value=[];papers.value=[];paper.value=null;locationState()}
 if(status!==404){++historyVersion;historyRows.value=[];historyTotal.value=0;deletedBatch.value=null;return}
 if(id==null)return
 const remaining=historyRows.value.filter(item=>item.batch_id!==id)
 historyTotal.value-=historyRows.value.length-remaining.length
 historyRows.value=remaining
 if(deleteTarget.value?.batch_id===id)deleteTarget.value=null
 if(deletedBatch.value?.batch_id===id)deletedBatch.value=null
 void loadHistory().catch(()=>{})
}
async function act(fn,targetBatchId=null){
 if(busy.value)return
 ++loadVersion;controller?.abort();busy.value=true;error.value='';notice.value=''
 try{await fn()}catch(e){
  if(alive){
   error.value=e.message
   const id=targetBatchId??batch.value?.batch_id
   if(e.status===401||e.status===403||e.status===404&&id!=null)clearProtectedBatch(e.status,id)
   if(e.status===409&&dirty.value){conflict.value=true;latestConflict.value=null}
  }
 }finally{if(alive){busy.value=false;schedule()}}
}
async function compareConflict(){await act(async()=>{const id=batch.value.batch_id;const data=await request('/batches/'+id);if(alive&&batch.value?.batch_id===id)latestConflict.value=data})}
function adoptConflict(){const latest=latestConflict.value;if(!latest)return;const nextSheet=latest.sheets.find(s=>s.sheet_id===sheetId.value);const nextAnswer=nextSheet?.answers.find(a=>a.draft_id===answerEdit.value?.draft_id);if(answerEdit.value&&(!nextAnswer||nextSheet.student_id!==sheet.value?.student_id||nextSheet.paper_id!==sheet.value?.paper_id)){error.value='该份作答已重建，请先复制本地文字，再重新选择学生作答。';return}if(answerEdit.value){answerEdit.value.revision=nextAnswer.revision;answerIndex.value=nextSheet.answers.findIndex(a=>a.draft_id===nextAnswer.draft_id)}setBatchDetails(latest);importReviewed.value=false;latestConflict.value=null;conflict.value=false;notice.value='已采用当前版本号，本地输入仍保留；请核对后重新保存。'}
async function all(path){const rows=[];let offset=0;while(true){const data=await props.api(path+(path.includes('?')?'&':'?')+'offset='+offset+'&limit=100');rows.push(...data.items);if(rows.length>=data.total||data.items.length===0)break;offset+=100}return rows}
async function loadHistory(){
 const version=++historyVersion
 try{
  const data=await request('/batches?offset='+historyPage.value*20+'&limit=20&purpose='+purpose.value)
  if(alive&&version===historyVersion){historyRows.value=data.items;historyTotal.value=data.total}
 }catch(e){
  if(!alive||version!==historyVersion)return
  if(e.status===401||e.status===403)clearProtectedBatch(e.status)
  throw e
 }
}
async function prepareDelete(item){if(busy.value)return;await act(async()=>{deleteTarget.value=await request('/batches/'+item.batch_id)},item.batch_id)}
async function deleteHistory(){const target=deleteTarget.value;if(!target)return;await act(async()=>{const receipt=await request('/batches/'+target.batch_id,'DELETE',{revision:target.revision});deleteTarget.value=null;deletedBatch.value={...receipt,purpose:target.purpose,name:batchName(target)};if(batch.value?.batch_id===target.batch_id){clear();locationState()}await loadHistory();if(historyPage.value&&!historyRows.value.length){historyPage.value--;await loadHistory()}notice.value='批次已删除，已入库题目和成绩保留。'},target.batch_id)}
async function undoDelete(){const receipt=deletedBatch.value;if(!receipt)return;await act(async()=>{await request('/batches/'+receipt.batch_id+'/restore','POST',{revision:receipt.revision});deletedBatch.value=null;await loadHistory();notice.value='批次已恢复；之前的处理任务不会自动重新运行。'},receipt.batch_id)}
async function loadClass(){const v=++classVersion;const id=classId.value;if(!id)return;const [s,p]=await Promise.all([all('/classes/'+id+'/students'),all('/exams')]);if(alive&&v===classVersion){students.value=s;papers.value=p.filter(x=>x.class_id===Number(id))}}
async function changeClass(){if(batch.value&&batch.value.class_id!==Number(classId.value)){if(!leave()){classId.value=batch.value.class_id;return}clear();locationState()}await act(loadClass)}
function schedule(){
 clearTimeout(pollTimer)
 if(!alive||!batch.value?.active)return
 pollTimer=setTimeout(async()=>{
  try{
   if(!busy.value){
    if(isPaperBatch.value)await pollPaperProgress()
    else await loadBatch(batch.value.batch_id,false)
   }
  }catch(e){if(alive)error.value=e.message}
  finally{schedule()}
 },5000)
}
function hydrateAnswer(){if(answer.value){answerEdit.value={...answer.value,final_score:answer.value.final_score??answer.value.suggestion?.score??'',reason:answer.value.reason||answer.value.suggestion?.reason||''}}else answerEdit.value=null}
function redirectBatch(data){
 const params=new URLSearchParams(),incoming=new URLSearchParams(location.search)
 const isPaper=data.purpose==='question_paper'
 if(isPaper)params.set('mode','ocr')
 params.set('batch',data.batch_id)
 const related=isPaper?'question_id':'sheet',value=Number(incoming.get(related))
 if(Number.isSafeInteger(value)&&value>0)params.set(related,value)
 window.location.replace((isPaper?'/workbench':'/ocr-grading')+'?'+params)
}
function beginBatchRead(){
 const version=++loadVersion
 controller?.abort()
 controller=new AbortController()
 return {signal:controller.signal,isCurrent:()=>alive&&version===loadVersion}
}
function setBatchDetails(data){
 batch.value=data
 if(data.purpose==='question_paper')paperDraftVersions.value=data.draft_versions||data.drafts.map(draftSummary)
}
function applyBatchDetails(data,hydrate){
 const differentBatch=batch.value?.batch_id!==data.batch_id
 const previousDraft=draft.value
 if(differentBatch){
  conversation.value=null;selectedSheets.value=[];selectedPages.value=[]
  section.value=data.purpose==='question_paper'&&data.drafts.length?'import':'pages'
  textEditing.value=false;regionDirty.value=false;historicalJobs.value=null
 }
 setBatchDetails(data)
 classId.value=data.class_id
 if(!data.pages.some(p=>p.page_id===pageId.value))pageId.value=data.pages[0]?.page_id
 if(!data.sheets.some(s=>s.sheet_id===sheetId.value))sheetId.value=data.sheets[0]?.sheet_id||null
 if(!data.drafts.some(d=>d.draft_id===draftId.value))draftId.value=paperDrafts.value[0]?.draft_id||null
 if(hydrate||!hasEdits.value&&(!busy.value||isPaperBatch.value)){
  pageText.value=selectedPage.value?.text||''
  pageMultiple.value=!!selectedPage.value?.geometry?.multiple_students
  hydrateAnswer()
  if(hydrate||!isPaperBatch.value||previousDraft?.draft_id!==draft.value?.draft_id||previousDraft?.revision!==draft.value?.revision)hydrateDraft()
 }
 locationState()
}
async function loadBatch(id,hydrate=true){
 const read=beginBatchRead()
 try{
  const data=await props.api('/ocr/batches/'+id,{signal:read.signal})
  if(!read.isCurrent()||data.batch_id!==id||batch.value?.batch_id===id&&data.revision<batch.value.revision)return
  if(data.purpose!==purpose.value){redirectBatch(data);return false}
  if(!hydrate&&isPaperBatch.value&&hasEdits.value)return
  applyBatchDetails(data,hydrate)
  if(!isPaperBatch.value||section.value==='pages')await loadPreview()
  schedule()
 }catch(e){
  if(!read.isCurrent()||e.name==='AbortError')return
  if([401,403,404].includes(e.status))clearProtectedBatch(e.status,id)
  throw e
 }
}
async function pollPaperProgress(){
 const id=batch.value.batch_id,read=beginBatchRead()
 try{
  const next=await props.api('/ocr/batches/'+id+'?view=progress',{signal:read.signal})
  if(!read.isCurrent()||batch.value?.batch_id!==id||next.batch_id!==id||next.revision<batch.value.revision)return
  const {active,cancelled,status,revision,progress,draft_versions,paper_groups=batch.value.paper_groups}=next
  batch.value={...batch.value,active,cancelled,status,revision,progress,paper_groups}
  paperDraftVersions.value=draft_versions
  if(!hasEdits.value)await refreshPaperSection(read)
 }catch(e){
  if(!read.isCurrent()||e.name==='AbortError')return
  if([401,403,404].includes(e.status))clearProtectedBatch(e.status,id)
  throw e
 }
}
async function refreshPaperSection(read=beginBatchRead()){
 if(!isPaperBatch.value||hasEdits.value)return
 const id=batch.value.batch_id
 const stillReading=()=>read.isCurrent()&&batch.value?.batch_id===id&&!hasEdits.value
 if(section.value==='pages'){
  await refreshPaperPage(read)
 }else if(section.value==='import'){
  const candidates=paperDrafts.value
  const selected=candidates.find(item=>item.draft_id===draftId.value)||candidates[0]
  if(!selected){if(draftId.value){draftId.value=null;hydrateDraft()}return}
  const cached=batch.value.drafts.find(item=>item.draft_id===selected.draft_id)
  if(cached?.revision===selected.revision){if(draftId.value!==selected.draft_id){draftId.value=selected.draft_id;hydrateDraft()}return}
  const alreadySelected=draftId.value
  const data=await props.api('/ocr/drafts/'+selected.draft_id,{signal:read.signal})
  if(!stillReading()||alreadySelected!==draftId.value||data.draft_id!==selected.draft_id||data.revision<selected.revision)return
  batch.value.drafts=[...batch.value.drafts.filter(item=>item.draft_id!==data.draft_id),data]
  draftId.value=data.draft_id
  hydrateDraft()
 }
}
async function refreshPaperPage(read=beginBatchRead()){
 const id=batch.value.batch_id,current=selectedPage.value
 const stillReading=()=>read.isCurrent()&&batch.value?.batch_id===id&&!hasEdits.value
 const status=paperPages.value.find(page=>page.page_id===current?.page_id)
 if(current&&status&&(status.revision!==current.revision||status.preview_ready!==current.preview_ready)){
  const data=await props.api('/ocr/pages/'+current.page_id+'/detail',{signal:read.signal})
  if(!stillReading()||data.page_id!==pageId.value||data.revision<status.revision)return
  batch.value.pages=batch.value.pages.map(page=>page.page_id===data.page_id?data:page)
  pageText.value=data.text||''
  pageMultiple.value=!!data.geometry?.multiple_students
  if(previewPage===data.page_id)previewDocument.value=data.content_document||null
 }
 if(stillReading())await loadPreview()
}
async function showHistoricalJobs(event){
 if(!event.target.open||busy.value)return
 await act(async()=>{
  const id=batch.value.batch_id
  const data=await request('/batches/'+id)
  if(alive&&batch.value?.batch_id===id&&data.batch_id===id)historicalJobs.value=data.jobs
 })
}
async function loadPreview(){
 const p=selectedPage.value
 if(previewUrl.value&&previewPage===p?.page_id){if(p.content_document)previewDocument.value=p.content_document;return}
 const version=++previewVersion
 revokePreview();previewDocument.value=p?.content_document||null;previewError.value=''
 if(!p?.preview_ready)return
 const current=()=>alive&&version===previewVersion&&pageId.value===p.page_id
 try{
  const blob=await props.api('/ocr/pages/'+p.page_id+'/preview',{responseType:'blob'})
  if(!current())return
  previewUrl.value=URL.createObjectURL(blob);previewPage=p.page_id
 }catch(e){
  if(!current())return
  if(isPaperBatch.value&&[401,403,404].includes(e.status)){clearProtectedBatch(e.status);throw e}
  previewError.value=e.message
 }
 if(!p.content_document&&(!isPaperBatch.value||p.provider||p.text?.trim())){
  try{const candidate=await request('/pages/'+p.page_id+'/content-rebuild');if(current())previewDocument.value=candidate.document||null}
  catch{/* Historical evidence may be unavailable; keep the complete original page. */}
 }
}
async function convertToPaper(){await act(async()=>{if(dirty.value)throw new Error('请先保存或取消当前修改');if(!canConvertPaper.value)throw new Error('当前批次不支持转换，请先核对所有页面和学生作答');const data=await request('/batches/'+batch.value.batch_id+'/convert-to-question-paper','POST',{revision:batch.value.revision,request_key:key()});conversionOpen.value=false;redirectBatch(data)})}
async function refreshDraftContent(){
 if(chatBusy.value)return
 await act(async()=>{
  if(dirty.value||regionDirty.value)throw new Error('请先保存或取消当前修改，再修复本页公式与图表')
  if(!canRefreshDraftContent.value)throw new Error('当前页面暂不支持修复，请等待处理完成后重试')
  const id=batch.value.batch_id,currentPage=selectedPage.value
  const data=await request('/pages/'+currentPage.page_id+'/refresh-draft-content','POST',{revision:currentPage.revision})
  if(!alive||batch.value?.batch_id!==id||pageId.value!==currentPage.page_id)return
  setBatchDetails(data)
  pageText.value=selectedPage.value?.text||'';pageMultiple.value=!!selectedPage.value?.geometry?.multiple_students
  if(!data.drafts.some(d=>d.draft_id===draftId.value))draftId.value=data.drafts[0]?.draft_id||null
  hydrateDraft();hydrateAnswer();textEditing.value=false;formulaSelection.value=null;updatedImageDraft.value=null
  previewDocument.value=selectedPage.value?.content_document||null
  await loadPreview()
  if(!alive||batch.value?.batch_id!==id)return
  schedule()
  notice.value='已基于已保存原图修复本页公式与图表；教师修改和已入库题目保持不变，请逐题核对。'
 })
}
async function chooseBatch(id){if(!leave())return;await act(async()=>{clear();await loadBatch(id);await loadClass()})}
async function choosePage(id){
 if(busy.value||chatBusy.value)return false
 if(id===pageId.value&&section.value==='pages')return true
 if(!leave())return false
 if(isPaperBatch.value){textEditing.value=false;imageToolsOpen.value=false}
 if(id!==pageId.value){++previewVersion;revokePreview();previewDocument.value=null;previewError.value=''}
 pageId.value=id;pageText.value=selectedPage.value?.text||'';pageMultiple.value=!!selectedPage.value?.geometry?.multiple_students
 await act(isPaperBatch.value?refreshPaperPage:loadPreview)
 return pageId.value===id
}
async function selectSourcePage(event){
 const select=event.target
 if(!await choosePage(Number(select.value)))select.value=String(pageId.value??'')
}
function stepSourcePage(offset){
 const page=paperPages.value[sourcePageIndex.value+offset]
 if(page)return choosePage(page.page_id)
}
async function showSourcePage(id){if(await choosePage(id))section.value='pages'}
function openGroupEditor(extractAfter=false){
 const groups=(batch.value.paper_groups||[]).map(group=>[...group])
 groupEdit.value={groups:[...groups,...suggestedPaperGroups.value.map(group=>[...group])],original:JSON.stringify(groups),revision:batch.value.revision,extractAfter}
 groupSelection.value=[]
}
function closeGroupEditor(){groupEdit.value=null;groupSelection.value=[]}
function addPaperGroup(){
 const selected=new Set(groupSelection.value)
 const group=freeGroupFiles.value.filter(file=>selected.has(file.file_id)).map(file=>file.file_id)
 if(group.length<2)return
 groupEdit.value.groups.push(group)
 groupSelection.value=[]
}
function moveGroupedFile(index,position,change){
 const group=groupEdit.value.groups[index],next=position+change
 if(next<0||next>=group.length)return
 const [file]=group.splice(position,1)
 group.splice(next,0,file)
}
async function savePaperGroups(){
 await act(async()=>{
  if(dirty.value||regionDirty.value)throw new Error('请先保存或取消当前修正')
  const id=batch.value.batch_id
  const {groups,revision,extractAfter}=groupEdit.value
  const data=await request('/batches/'+id+'/paper-groups','POST',{revision,groups})
  closeGroupEditor()
  if(data?.batch_id===id&&Array.isArray(data.pages))applyBatchDetails(data,false)
  else await loadBatch(id,false)
  notice.value='文件顺序已确认'
  if(extractAfter)await submitBatchCommand('extract')
 })
}
function selectFiles(list){error.value='';const chosen=[...list];if(!chosen.length||chosen.length>10){error.value='请选择1至10个文件';return}if(chosen.some(f=>!f.size||f.size>10*1024*1024||!(/\.(jpe?g|png|bmp|webp|pdf)$/i).test(f.name))){error.value='仅支持JPG/PNG/BMP/WEBP/PDF，每文件最多10MiB，不能是空文件';return}files.value=chosen}
async function upload(){if(!classId.value||!files.value.length){error.value='请选择班级和文件';return}if(!leave())return;await act(async()=>{const body=new FormData();body.append('class_id',classId.value);body.append('purpose',purpose.value);body.append('request_key',key());body.append('reprocess',String(reprocess.value));files.value.forEach(f=>body.append('files',f));uploading.value=true;try{const data=await props.api('/ocr/batches',{method:'POST',body});clear();await loadBatch(data.batch_id);files.value=[];await loadHistory();notice.value='上传完成，正在准备预览'}finally{uploading.value=false}})}
async function submitBatchCommand(name){
 const id=batch.value.batch_id
 const data=await request('/batches/'+id+'/'+name,'POST',{revision:batch.value.revision,request_key:key()})
 if(isPaperBatch.value&&data?.batch_id===id&&Array.isArray(data.pages))applyBatchDetails(data,false)
 else await loadBatch(id)
}
async function runCommand(name){await act(async()=>{
 if(hasEdits.value)throw new Error('请先保存或取消当前修正')
 await submitBatchCommand(name)
})}
function beginPaperExtraction(){
 if(canConfirmSplit.value)openGroupEditor(true)
 else return runCommand('extract')
}
function extractWithoutSuggestedGroups(){
 closeGroupEditor()
 return runCommand('extract')
}
function contentSaved(data,context){setBatchDetails(data);pageText.value=selectedPage.value?.text||'';dirty.value=false;regionDirty.value=false;if(context?.regions&&draftId.value){updatedImageDraft.value=draftId.value;notice.value='图片区域已保存，返回题目后可使用已确认的新图片。'}schedule()}
async function savePage(){await act(async()=>{await request('/pages/'+pageId.value,'PATCH',{revision:selectedPage.value.revision,text:pageText.value,multiple_students:pageMultiple.value});dirty.value=false;await loadBatch(batch.value.batch_id);textEditing.value=false;notice.value=batch.value.purpose==='question_paper'?'文字修正已保存。提取题目请使用“提取已识别题目”。':'修正已保存，请重新核对受影响的学生分组'})}
async function choosePaper(){await act(async()=>{paper.value=paperId.value?await request('/papers/'+paperId.value):null})}
function newPaper(copy=false){if(busy.value||chatBusy.value)return;if(!leave())return;const previous=paper.value;const configureExisting=previous&&!previous.items.length&&!copy;paperForm.value={paper_id:configureExisting?previous.paper_id:null,name:copy?previous.name+'（新版本）':configureExisting?previous.name:'',type:copy||configureExisting?previous.type:'monthly',items:copy?previous.items.map((i,n)=>({label:i.label||String(n+1),max_score:i.max_score,question:question(i.snapshot),confirm_review:false})):[]};if(!copy)addPaperItem();dirty.value=false}
function addPaperItem(){if(paperForm.value.items.length>=100)return;paperForm.value.items.push({label:String(paperForm.value.items.length+1),max_score:'5',question:question(),confirm_review:false});dirty.value=true}
async function savePaper(){await act(async()=>{if(!paperForm.value.items.length)throw new Error('请至少配置一道题');const existing=paperForm.value.paper_id;const data=await request(existing?'/papers/'+existing+'/configuration':'/papers',existing?'PUT':'POST',{class_id:Number(classId.value),name:paperForm.value.name,type:paperForm.value.type,items:paperForm.value.items.map(item=>({...item,question:questionPayload(item.question)}))});paperId.value=data.paper_id;paper.value=data;paperForm.value=null;dirty.value=false;await loadClass();notice.value='试卷配置已保存'})}
async function enablePaper(){await act(async()=>{if(!paperReviewed.value)throw new Error('请先核对现有题目并勾选确认');paper.value=await request('/papers/'+paperId.value+'/configuration','PUT',{class_id:Number(classId.value),name:paper.value.name,type:paper.value.type,items:paper.value.items.map(i=>({label:i.label,max_score:i.max_score,question_id:i.question_id,confirm_review:true}))});notice.value='已采用现有试卷题目'})}
function editGroup(){if(busy.value||chatBusy.value)return;if(!leave())return;const existing=batch.value.sheets.find(s=>s.sheet_id===Number(groupSheet.value));selectedPages.value=existing?[...existing.page_ids]:[];studentId.value=existing?.student_id||'';paperId.value=existing?.paper_id||paperId.value;takenAt.value=existing?localTime(existing.taken_at):'';if(paperId.value)choosePaper()}
async function group(){await act(async()=>{if(!takenAt.value||!studentId.value||!paperId.value||!selectedPages.value.length)throw new Error('请选择学生、试卷、页面，并确认实际考试时间');const existing=batch.value.sheets.find(s=>s.sheet_id===Number(groupSheet.value));await request('/batches/'+batch.value.batch_id+'/grouping','POST',{revision:batch.value.revision,sheet_id:existing?.sheet_id||null,sheet_revision:existing?.revision??null,student_id:Number(studentId.value),paper_id:Number(paperId.value),page_ids:selectedPages.value,taken_at:new Date(takenAt.value).toISOString(),grouping_confirmed:true});dirty.value=false;await loadBatch(batch.value.batch_id);section.value='review';notice.value='分组已确认，请逐题核对答案'})}
function chooseSheet(id){if(busy.value||chatBusy.value)return;if(!leave())return;sheetId.value=id;answerIndex.value=0;publishMode.value='';targetRecord.value='';revisionReason.value='';hydrateAnswer();locationState()}
function chooseAnswer(index){if(busy.value||chatBusy.value)return;if(!leave())return;answerIndex.value=index;hydrateAnswer()}
async function saveAnswer(confirmed){await act(async()=>{const edit=answerEdit.value;if(edit.final_score===''&&confirmed)throw new Error('请填写最终分数');await request('/sheets/'+sheetId.value+'/answers/'+edit.draft_id,'PATCH',{revision:edit.revision,answer:edit.answer,blank_confirmed:edit.blank_confirmed,final_score:edit.final_score===''?null:edit.final_score,reason:edit.reason,confirmed});dirty.value=false;await loadBatch(batch.value.batch_id);notice.value=confirmed?'本题已复核确认':'修正已保存，尚未正式确认'})}
async function resolveIssues(){if(!window.confirm('已对照原页处理重复/未知题号，并把有效作答合并到对应题目？'))return;await act(async()=>{await request('/sheets/'+sheetId.value,'PATCH',{revision:sheet.value.revision,issues_resolved:true});await loadBatch(batch.value.batch_id)})}
function selections(ids){return ids.map(id=>{const s=batch.value.sheets.find(x=>x.sheet_id===id);const current=id===sheetId.value;const target=current?s.attempts.find(r=>r.record_id===Number(targetRecord.value)):null;return {sheet_id:id,revision:s.revision,mode:current&&publishMode.value?publishMode.value:null,record_id:target?.record_id||null,record_fingerprint:target?.fingerprint||null,reason:current?revisionReason.value:''}})}
async function grade(){await act(async()=>{if(dirty.value)throw new Error('请先保存修正');await request('/batches/'+batch.value.batch_id+'/grade','POST',{revision:batch.value.revision,request_key:key(),sheets:[{sheet_id:sheetId.value,revision:sheet.value.revision}]});await loadBatch(batch.value.batch_id)})}
async function publish(){await act(async()=>{if(dirty.value)throw new Error('请先保存修正');const result=await request('/batches/'+batch.value.batch_id+'/publish','POST',{revision:batch.value.revision,request_key:key(),sheets:selections([sheetId.value])});resultItems.value=result.items;await loadBatch(batch.value.batch_id);notice.value=result.saved?'已录入考试记录，下游诊断状态单独显示':'尚未保存，请查看原因'})}
function hydrateDraft(){replaceVisuals.value=false;const d=draft.value;if(d){draftEdit.value=question(d.data);draftLabel.value=d.label;draftSources.value=d.sources.map(s=>s.page_id);importReviewed.value=false;newVersion.value=false}else draftEdit.value=null}
async function chooseDraft(id){if(busy.value||chatBusy.value)return;if(!leave())return;draftId.value=id;hydrateDraft();if(isPaperBatch.value)await act(refreshPaperSection)}
function newDraft(){if(busy.value||chatBusy.value)return;if(!leave())return;draftId.value=null;draftEdit.value=question();draftLabel.value='';draftSources.value=pageId.value?[pageId.value]:[];replaceVisuals.value=true;dirty.value=true}
async function saveDraft(){await act(async()=>{const path=draftId.value?'/drafts/'+draftId.value:'/batches/'+batch.value.batch_id+'/drafts';const data=await request(path,draftId.value?'PATCH':'POST',{revision:draft.value?.revision||0,label:draftLabel.value,data:questionPayload(draftEdit.value),source_page_ids:draftSources.value,replace_visuals_from_sources:replaceVisuals.value});dirty.value=false;draftId.value=data.draft_id;if(replaceVisuals.value)updatedImageDraft.value=null;await loadBatch(batch.value.batch_id);notice.value='题目草稿已保存，请审核后入库'})}
async function auditDraft(){await act(async()=>{if(dirty.value)throw new Error('请先保存题目草稿');await request('/drafts/'+draftId.value+'/audit','POST',{revision:draft.value.revision});await loadBatch(batch.value.batch_id)})}
async function importDraft(){await act(async()=>{if(dirty.value||!importReviewed.value||!bankId.value)throw new Error('请保存、审核题目，选择本人题库并勾选复核确认');const result=await request('/batches/'+batch.value.batch_id+'/import','POST',{revision:batch.value.revision,request_key:key(),drafts:[{draft_id:draftId.value,revision:draft.value.revision,bank_id:Number(bankId.value),confirm_review:importReviewed.value,new_version:newVersion.value}]});resultItems.value=result.items;await loadBatch(batch.value.batch_id);notice.value=result.saved?'题目已入本人题库':'尚未入库，请查看原因'})}
async function openChat(){chatOpen.value=!chatOpen.value;if(!chatOpen.value||!batch.value)return;await act(async()=>{const list=await request('/batches/'+batch.value.batch_id+'/agent/conversations');const id=list.items[0]?.conversation_id;if(id)conversation.value=await request('/agent/conversations/'+id);else conversation.value=await request('/batches/'+batch.value.batch_id+'/agent/conversations','POST')})}
async function sendChat(){if(chatBusy.value||!chatText.value.trim())return;chatBusy.value=true;error.value='';const text=chatText.value;try{await request('/agent/conversations/'+conversation.value.conversation_id+'/messages','POST',{request_key:key(),content:text,sheets:selections(selectedSheets.value)});if(alive){chatText.value='';conversation.value=await request('/agent/conversations/'+conversation.value.conversation_id)}}catch(e){if(alive)error.value=e.message}finally{if(alive)chatBusy.value=false}}
async function action(card,cancel=false){await act(async()=>{if(dirty.value)throw new Error('请先保存修正，再生成匹配版本的确认卡');await request('/agent/actions/'+card.action_id+(cancel?'/cancel':'/confirm'),'POST');conversation.value=await request('/agent/conversations/'+conversation.value.conversation_id);await loadBatch(batch.value.batch_id)})}
onMounted(()=>{window.addEventListener('practice-navigation',navigation);window.addEventListener('beforeunload',beforeUnload);act(async()=>{const [c,cap,b]=await Promise.all([props.api('/dashboard/classes'),request('/capabilities'),all('/banks')]);if(!alive)return;classes.value=c.items;capabilities.value=cap;banks.value=b;bankId.value=b[0]?.bank_id||'';classId.value=c.items[0]?.class_id||'';await loadHistory();const params=new URLSearchParams(location.search);let id=Number(params.get('batch'));const sid=Number(params.get('sheet')),qid=Number(params.get('question_id'));if(Number.isSafeInteger(qid)&&qid>0){const source=await request('/questions/'+qid+'/source');id=source.batch_id;draftId.value=source.draft_id;section.value='import'}if(Number.isSafeInteger(id)&&id>0){sheetId.value=Number.isSafeInteger(sid)&&sid>0?sid:null;if(await loadBatch(id)===false)return}await loadClass()})})
onBeforeUnmount(()=>{alive=false;++loadVersion;++previewVersion;++classVersion;controller?.abort();clearTimeout(pollTimer);revokePreview();window.removeEventListener('practice-navigation',navigation);window.removeEventListener('beforeunload',beforeUnload)})
</script>

<template>
  <section class="ocr-workbench" :aria-busy="busy">
    <p v-if="error" class="error" role="alert">{{error}} <button class="text-button" @click="error=''">关闭提示</button></p>
    <section v-if="conflict" class="ocr-card"><h2>版本冲突，本地输入已保留</h2><button class="secondary" :disabled="busy" @click="compareConflict">读取服务器当前版本</button><template v-if="latestConflict"><p class="muted">下方为服务器当前内容。与本地输入核对后，才采用此版本重新提交。</p><p v-if="pageId">服务器页面范围：{{latestConflict.pages.find(p=>p.page_id===pageId)?.geometry?.multiple_students?'同页多人，需要拆分':'未标记同页多人'}}</p><label v-if="pageId">服务器当前识别文本<textarea readonly rows="4" :value="latestConflict.pages.find(p=>p.page_id===pageId)?.text||'页面已不存在'"></textarea></label><div v-if="sheetId"><p v-for="a in latestConflict.sheets.find(s=>s.sheet_id===sheetId)?.answers||[]" :key="a.draft_id">第{{a.label}}题：<span v-html="render(a.answer)"></span> · 当前分数{{a.final_score??'未判分'}}</p></div><button class="primary" :disabled="busy" @click="adoptConflict">已核对服务器内容，保留本地输入并采用此版本</button></template></section>
    <p v-if="capabilities?.demo_mode" class="ocr-notice">隔离验收模式：供应商为模拟夹具，不代表真实OCR或模型效果。</p><p v-if="notice" class="ocr-notice" role="status">{{notice}}</p>
    <div class="ocr-toolbar">
      <label class="ocr-class-select">任教班级<select v-model="classId" :disabled="busy" @change="changeClass"><option value="" disabled>请选择班级</option><option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{c.name||c.class_name}}</option></select></label>
      <div v-if="batch" class="ocr-actions"><button class="secondary" :disabled="busy" @click="newUpload">新建上传</button><button class="text-button" :disabled="busy" @click="openChat">{{chatOpen?'收起对话':'OCR助手'}}</button></div>
    </div>
    <div v-if="!classes.length&&!busy" class="empty">请先配置化学任教班级，再上传纸质材料。</div>
    <fieldset v-if="!batch" class="ocr-upload" :disabled="busy">
      <div class="ocr-drop" @dragover.prevent @drop.prevent="!busy&&selectFiles($event.dataTransfer.files)">
        <label for="ocr-files" class="ocr-drop-label">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M12 16V4m-4 4 4-4 4 4M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/></svg>
          <strong>{{purpose==='question_paper'?'点击选择或拖入试卷':'点击选择或拖入答题卡照片 / PDF'}}</strong>
          <span>支持 JPG / PNG / BMP / WEBP / PDF，可批量上传</span>
          <input id="ocr-files" type="file" multiple accept=".jpg,.jpeg,.png,.bmp,.webp,.pdf" @change="selectFiles($event.target.files)">
        </label>
      </div>
      <ul v-if="files.length" class="ocr-file-list" aria-label="已选择文件"><li v-for="f in files" :key="f.name+f.size"><span>{{purpose==='question_paper'?compactPaperName(f.name):f.name}}</span><small>{{(f.size/1024).toFixed(0)}} KB</small></li></ul>
      <div class="ocr-upload-footer"><p class="muted small">每批最多 10 个文件，单文件 10 MiB；单个 PDF 最多 20 页。</p><button class="primary" :disabled="!files.length||!classId" @click="upload">{{uploading?'正在上传…':'上传并准备预览'}}</button></div>
      <details class="ocr-upload-options"><summary>重复材料处理选项</summary><label class="check-row"><input v-model="reprocess" type="checkbox">我需要明确重新处理已上传的同一材料</label></details>
    </fieldset>
    <template v-if="batch">
      <section v-if="isPaperBatch" :key="batch.batch_id" class="ocr-card ocr-batch-summary">
        <div class="ocr-row">
          <div><h2>{{batchName(batch)}} <span class="tag">{{statuses[batch.status]}}</span></h2><p class="muted">上传于 {{uploadTime(batch.created_at)}}</p></div>
          <div class="ocr-actions">
            <button v-if="showPaperStart" class="primary" :disabled="busy||hasEdits||!canRecognize" @click="runCommand('recognize')">开始识别</button>
            <button v-if="canExtractPaper||canConfirmSplit" :class="showPaperStart?'secondary':'primary'" :disabled="busy||hasEdits||!!groupEdit" @click="beginPaperExtraction">{{canConfirmSplit?'核对分卷并提取':paperProgress?.stale_evidence_pages?'更新图文并提取':'提取已识别题目'}}</button>
            <button v-if="canRetryPaper" :class="showPaperStart||canExtractPaper?'secondary':'primary'" :disabled="busy||hasEdits" @click="runCommand('retry')">重试失败页</button>
          </div>
        </div>
        <div v-if="paperProgress" class="paper-progress" aria-live="polite">
          <p>已识别 {{pageCounts.succeeded||0}} / {{paperPages.length}} 页
            <span v-if="pageCounts.failed" class="paper-error"> · 失败 {{pageCounts.failed}} 页</span>
            <span v-if="pageCounts.waiting"> · 等待重试 {{pageCounts.waiting}} 页</span>
            <span v-if="batch.active&&!paperPages.some(page=>page.preview_ready)"> · 正在准备预览</span>
          </p>
          <p><span v-if="paperProgress.expected_questions!=null">预计 {{paperProgress.expected_questions}} 题 · </span>已提取 {{questionCounts.extracted||0}} 题 · 已入库 {{questionCounts.saved||0}} 题
            <span v-if="waitingQuestions"> · 待补页 {{waitingQuestions}} 题</span>
            <span v-if="questionCounts.extracting"> · 正在提取 {{questionCounts.extracting}} 题</span>
            <span v-if="questionCounts.failed" class="paper-error"> · 提取失败 {{questionCounts.failed}} 题</span>
          </p>
        </div>
        <div class="paper-summary-tools">
          <details class="paper-details">
            <summary>处理详情</summary>
            <ul v-if="extractionNotes.length" class="paper-progress-items">
              <li v-for="note in extractionNotes" :key="note.page_id+note.text">
                <button type="button" class="text-button" :disabled="busy" @click="showSourcePage(note.page_id)">{{pageLabelById(note.page_id)}}</button>
                <span>{{note.text}}</span>
              </li>
            </ul>
            <template v-if="paperProgress">
              <p v-if="questionCounts.ready||questionCounts.pending>waitingQuestions" class="muted">
                <span v-if="questionCounts.ready">可提取 {{questionCounts.ready}} 题</span>
                <span v-if="questionCounts.ready&&questionCounts.pending>waitingQuestions"> · </span>
                <span v-if="questionCounts.pending>waitingQuestions">需确认来源 {{questionCounts.pending-waitingQuestions}} 题</span>
              </p>
              <p v-if="paperProgress.missing_labels?.length" class="paper-detail-note">未提取的原卷题号 {{paperProgress.missing_labels.join('、')}}</p>
              <ul v-if="paperProgress.pending_questions?.length" class="paper-progress-items">
                <li v-for="(item,index) in paperProgress.pending_questions" :key="index">
                  <span>{{item.label?'第'+item.label+'题':'未确认题号'}} · {{progressIssue(item.reason)}}</span>
                  <button v-if="item.needed_page_id||item.page_id" type="button" class="text-button" :disabled="busy" @click="showSourcePage(item.needed_page_id||item.page_id)">{{pageLabelById(item.needed_page_id||item.page_id)}}</button>
                  <button v-for="id in item.conflict_pages?.filter(id=>id!==item.page_id)||[]" :key="id" type="button" class="text-button" :disabled="busy" @click="showSourcePage(id)">{{pageLabelById(id)}}</button>
                </li>
              </ul>
              <details class="ocr-job-details">
                <summary>逐页状态</summary>
                <ul class="paper-progress-items"><li v-for="p in paperPages" :key="p.page_id">
                  <button type="button" class="text-button" :disabled="busy" @click="showSourcePage(p.page_id)">{{pageLabel(p)}}</button>
                  <span>{{pageStates[p.state]||jobStates[p.state]}}</span>
                  <span v-if="p.error" class="paper-error">{{progressIssue(p.error)}}</span>
                </li></ul>
              </details>
            </template>
            <details class="ocr-job-details" @toggle="showHistoricalJobs">
              <summary>历史尝试与识别服务详情</summary>
              <ul class="paper-progress-items"><li v-for="job in historicalJobs||batch.jobs" :key="job.job_id">
                <span>{{stages[job.kind]}} {{jobPlace(job)}} · {{jobStates[job.state]}}</span>
                <span v-if="job.attempts>1">尝试 {{job.attempts}} 次</span>
                <span v-if="job.error" class="paper-error">{{progressIssue(job.error)}}</span>
              </li></ul>
            </details>
            <button class="text-button" v-if="batch.active" :disabled="busy||hasEdits||batch.cancelled" @click="runCommand('cancel')">取消剩余处理</button>
          </details>
          <div v-if="batch.files.length>1" class="paper-groups">
            <button type="button" class="text-button" :disabled="busy||batch.active||hasEdits||batch.cancelled" @click="openGroupEditor()">确认分卷顺序</button>
            <span v-if="suggestedPaperGroups.length" class="muted">发现连续页码</span>
            <span v-else-if="batch.paper_groups?.length" class="muted">已确认 {{batch.paper_groups.length}} 组分卷</span>
          </div>
        </div>
        <fieldset v-if="groupEdit" class="ocr-inset paper-group-editor" :disabled="busy||batch.cancelled">
          <legend>确认属于同一试卷的连续文件</legend>
          <p v-if="groupEdit.extractAfter" class="muted">检测到连续页码，小问可能跨文件。确认属于同一试卷后即可合并提取。</p>
          <p v-else-if="suggestedPaperGroups.length" class="muted">已按连续页码预选文件。请核对是否为同一试卷，再保存。</p>
          <p v-else class="muted">未加入分卷组的文件各自处理。</p>
          <div v-for="(group,index) in groupEdit.groups" :key="index" class="paper-group">
            <div class="ocr-row"><strong>分卷组 {{index+1}}</strong><button type="button" class="text-button" @click="groupEdit.groups.splice(index,1)">取消此分卷组</button></div>
            <ol><li v-for="(file,position) in group" :key="file">
              <span>{{groupFileLabel(file)}}</span>
              <button type="button" class="text-button" :aria-label="'上移 '+fileLabel(file)" :disabled="position===0" @click="moveGroupedFile(index,position,-1)">上移</button>
              <button type="button" class="text-button" :aria-label="'下移 '+fileLabel(file)" :disabled="position+1===group.length" @click="moveGroupedFile(index,position,1)">下移</button>
            </li></ol>
          </div>
          <template v-if="freeGroupFiles.length>=2">
            <label v-for="file in freeGroupFiles" :key="file.file_id" class="check-row"><input v-model="groupSelection" type="checkbox" :value="file.file_id" :aria-label="fileLabel(file.file_id)">{{groupFileLabel(file.file_id)}}</label>
            <button type="button" class="secondary" :disabled="groupSelection.length<2" @click="addPaperGroup">将选中文件编为同一卷</button>
          </template>
          <div class="ocr-actions">
            <button type="button" class="primary" :disabled="!groupChanged" @click="savePaperGroups">{{groupEdit.extractAfter?'确认分卷并提取':'保存分卷顺序'}}</button>
            <button v-if="groupEdit.extractAfter&&canExtractPaper" type="button" class="secondary" @click="extractWithoutSuggestedGroups">按现有分组提取</button>
            <button type="button" class="secondary" @click="closeGroupEditor">取消</button>
          </div>
        </fieldset>
      </section>
      <section v-else class="ocr-card ocr-batch-summary"><div class="ocr-row"><div><h2>批次 #{{batch.batch_id}} <span class="tag">{{statuses[batch.status]}}</span></h2><p class="muted">{{paperInGrading?'检测到试卷题目 · 待确认用途':'学生答题卡'}} · <template v-if="!batch.sheets.length">尚未建立学生批改记录</template><template v-else>已保存 {{batch.saved}} / {{batch.total}} 份</template></p></div><div class="ocr-actions"><button class="primary" :disabled="busy||!canRecognize" @click="runCommand('recognize')">开始识别</button></div></div><details class="ocr-job-details"><summary>处理进度与失败原因</summary><div class="ocr-actions"><button class="secondary" :disabled="busy||batch.cancelled" @click="runCommand('retry')">重试失败项</button><button class="text-button" :disabled="busy||batch.cancelled" @click="runCommand('cancel')">取消剩余处理</button></div><ul><li v-for="job in batch.jobs" :key="job.job_id">{{stages[job.kind]}} #{{job.page_id||job.file_id||job.sheet_id}} · {{jobStates[job.state]}} <span v-if="job.error" class="error">{{contentErrors[job.error]||job.error}}</span></li></ul></details></section>
      <template v-if="!isPaperBatch"><p v-for="note in extractionNotes" :key="note.page_id+note.text" class="ocr-hint">{{pageLabelById(note.page_id)}}：{{note.text}} <button type="button" class="text-button" @click="showSourcePage(note.page_id)">查看该页</button></p></template>
      <nav class="ocr-tabs" aria-label="OCR处理步骤"><button :class="{selected:section==='pages'}" @click="chooseSection('pages')">{{batch.purpose==='question_paper'?'原页与修正工具':'1 · 原页与识别核对'}}</button><button v-if="batch.purpose==='answer_sheet'" :class="{selected:section==='review'}" @click="chooseSection('review')">2 · 试卷、学生与批改</button><button v-else :class="{selected:section==='import'}" @click="chooseSection('import')">逐题核对与入库</button></nav>
      <div v-if="section==='pages'" class="ocr-grid source-review">
       <section class="ocr-card source-original">
        <h2>原始页面</h2>
        <nav v-if="isPaperBatch&&paperPages.length" class="source-page-picker" aria-label="原页导航">
          <button type="button" class="secondary" :disabled="busy||chatBusy||sourcePageIndex<=0" @click="stepSourcePage(-1)">上一页</button>
          <select aria-label="选择原页" :value="pageId" :disabled="busy||chatBusy" @change="selectSourcePage">
            <option v-for="p in paperPages" :key="p.page_id" :value="p.page_id">{{pageLabel(p)}}</option>
          </select>
          <button type="button" class="secondary" :disabled="busy||chatBusy||sourcePageIndex<0||sourcePageIndex>=paperPages.length-1" @click="stepSourcePage(1)">下一页</button>
        </nav>
        <div v-else-if="!isPaperBatch" class="ocr-page-buttons"><button v-for="p in paperPages" :key="p.page_id" class="secondary" :aria-pressed="p.page_id===pageId" :disabled="busy" @click="choosePage(p.page_id)">{{pageLabel(p)}}</button></div>
        <OCRPagePreview v-if="previewUrl" :src="previewUrl" :document="previewDocument" :geometry="selectedPage?.geometry" :page-id="pageId"/>
        <p v-else class="muted">{{previewError||'原页正在加载…'}}</p>
       </section>
       <section v-if="selectedPage" class="ocr-card source-content">
        <div class="ocr-row"><h2>{{batch.purpose==='answer_sheet'?'作答与题目核对':'原页识别核对'}}</h2><button v-if="!textEditing" class="secondary" :disabled="busy||regionDirty||batch.cancelled" @click="editSourceText">编辑识别文字</button></div>
        <p v-if="!isPaperBatch" class="muted small">对照左侧原页检查。<span v-if="selectedPage.needs_review" class="tag">需人工核对</span></p>
        <div v-else class="ocr-actions source-paper-tools"><span v-if="selectedPage.needs_review" class="tag">需人工核对</span><button type="button" class="text-button" :disabled="busy||chatBusy||!canRefreshDraftContent" @click="refreshDraftContent">修复本页公式与图表</button></div>
        <div v-if="paperInGrading" class="purpose-notice" role="status"><b>识别到了试卷题目，尚未识别到学生作答</b><p v-if="batchHasAnswers">本批次其他页面已识别到学生作答，请继续核对并批改。需要导入试卷题目时，请在考试工作台单独上传。</p><p v-else>如果上传的是未作答试卷，请转到考试工作台导入题目；如果是学生答题卡，请核对原页及识别文字，不能把未识别当作未作答。</p><button v-if="canConvertPaper" type="button" class="text-button" :disabled="busy||dirty" @click="conversionOpen=true">转为试卷导入</button></div>
        <div v-if="conversionOpen" class="ocr-inset" role="dialog" aria-label="转为试卷导入"><h3>转为试卷导入？</h3><p class="small">保留本批次的原文件和识别文字，使用 AI 重新提取题目。处理后进入考试工作台，核对题干、选项与标准答案，不生成学生成绩。</p><div class="ocr-actions"><button class="primary" :disabled="busy||dirty||!canConvertPaper" @click="convertToPaper">确认转换并提取题目</button><button class="secondary" :disabled="busy" @click="conversionOpen=false">取消转换</button></div></div>
        <p v-if="!paperInGrading&&batch.purpose==='answer_sheet'&&!pageReview.hasStructuredContent" class="ocr-hint">{{batch.active?'正在识别学生作答，请等待处理完成。':'尚未提取到可核对的学生作答。请展开原始识别文字检查漏识别情况；这不代表学生未作答。'}}</p>
        <template v-if="textEditing"><p class="ocr-hint">直接修改下方文字，完成后保存。公式使用 $H_{2}O$ 这样的写法。<span v-if="isPaperBatch">保存后可选择“提取已识别题目”更新题目草稿。</span></p><label>识别内容<textarea v-model="pageText" @select="selectFormulaText" rows="14" maxlength="60000" :disabled="busy||batch.cancelled" @input="touch"></textarea></label><details v-if="formulaIssues.length"><summary>{{formulaIssues.length}}处公式不确定，可选用原识别候选</summary><p class="muted small">先在上方选中要改的文字，再点击对应候选。</p><div v-for="f in formulaIssues" :key="f.id" class="formula-candidate"><span v-html="render('$'+f.latex+'$')"></span><button type="button" class="text-button" :disabled="busy||batch.cancelled" @click="useFormula(f)">用此候选替换选中文本</button><details><summary>查看来源与原因</summary><p>{{f.source}} · {{f.reason}}</p></details></div></details><div class="ocr-actions"><button class="primary" :disabled="busy||batch.cancelled" @click="savePage">保存文本修正</button><button class="secondary" :disabled="busy" @click="cancelSourceText">取消文字修改</button></div></template>
        <template v-else-if="!imageToolsOpen"><OCRRecognizedContent :page="selectedPage" :sheets="batch.sheets" :api="api"/><button v-if="batch.purpose==='answer_sheet'&&(pageReview.linkedAnswers.length||pageReview.unverifiedAnswers.length)" type="button" class="text-button review-next" @click="chooseSection('review')">关联试卷与学生，继续批改 →</button><details class="ocr-raw-text" :open="!pageReview.hasStructuredContent"><summary>原始识别文字 <span class="muted small">仅供对照，不是批改结果</span></summary><div class="formula-text source-reading" v-html="renderOCR(pageText,selectedPage.content_document)"></div></details></template>
        <details ref="imageTools" class="ocr-tool" tabindex="-1" :open="imageToolsOpen" @toggle="imageToolsOpen=$event.target.open"><summary>图片缺失或位置不对？调整图片</summary><OCRRegionEditor :key="selectedPage.page_id" :page="selectedPage" :preview="previewUrl" :question-label="draft?.label||''" :api="api" :disabled="busy||batch.cancelled||textEditing" :source-dirty="pageText!==selectedPage.text" @dirty="()=>{regionDirty=true;touch()}" @saved="contentSaved" @permission-check="act(()=>loadBatch(batch.batch_id,false))" @cancelled="()=>{regionDirty=false;dirty=pageText!==selectedPage.text}"/></details>
        <details v-if="batch.purpose==='answer_sheet'" class="ocr-tool"><summary>同页多名学生与识别详情</summary><label class="check-row"><input v-model="pageMultiple" type="checkbox" :disabled="busy||batch.cancelled" @change="()=>{textEditing=true;touch()}">此页包含多名学生，需拆分页面</label><p class="muted small">{{selectedPage.provider}} · {{selectedPage.fallback_reason||'原始识别证据已保留'}}</p></details>
        <p v-if="isPaperBatch&&imageToolsOpen" class="muted small">图片修改保存后，返回题目并点击“使用已确认的新图片”。<button type="button" class="text-button" @click="chooseSection('import')">返回逐题核对</button></p>
       </section>
      </div>

      <template v-if="section==='review'&&batch.purpose==='answer_sheet'">
        <details class="ocr-card" :open="!batch.sheets.length"><summary>试卷配置与学生页面分组</summary><div class="ocr-grid"><div><h3>关联试卷</h3><label>已有考试<select v-model="paperId" :disabled="busy" @change="choosePaper"><option value="">请选择</option><option v-for="p in papers" :key="p.paper_id" :value="p.paper_id">{{p.name}}</option></select></label><div class="ocr-actions"><button class="secondary" :disabled="busy" @click="newPaper(false)">配置 / 新建试卷</button><button v-if="paper" class="secondary" :disabled="busy" @click="newPaper(true)">复制为新试卷版本</button></div><template v-if="paper"><p>{{paper.items.length}}题 · {{paper.frozen?'参考依据已冻结':paper.configured?'已配置':'尚未配置OCR题号'}}</p><details><summary>核对现有题目及参考答案</summary><article v-for="item in paper.items" :key="item.item_id"><b>第{{item.label}}题 · {{item.max_score}}分</b><QuestionVisuals :stem="item.snapshot.content" stem-class="" :content="item.snapshot.visual_content" :api="api" slot="content"/><QuestionOptions :options="item.snapshot.options" :content="item.snapshot.visual_content" :api="api"/><p>标准答案：<span v-html="render(item.snapshot.answer)"></span></p></article></details><template v-if="!paper.configured&&paper.items.length"><label class="check-row"><input v-model="paperReviewed" type="checkbox">我已核对题目、答案、分值与知识点</label><button class="secondary" :disabled="busy" @click="enablePaper">确认采用现有题目</button></template></template></div><div><h3>确认学生与页组</h3><label>页组<select v-model="groupSheet" @change="editGroup"><option value="">新增学生作答</option><option v-for="s in batch.sheets.filter(s=>!s.record_id)" :key="s.sheet_id" :value="s.sheet_id">调整：{{s.student_name}}</option></select></label><label>本班学生<select v-model="studentId" :disabled="busy"><option value="">必须明确选择</option><option v-for="s in students" :key="s.student_id" :value="s.student_id">{{s.student_number}} · {{s.display_name}}</option></select></label><label>实际考试时间<input v-model="takenAt" type="datetime-local" :disabled="busy"></label><p class="muted small">补录按实际考试日期进入学情；同一页只能属于一名学生，同页多人请先拆分。</p><label v-for="p in batch.pages" :key="p.page_id" class="check-row"><input v-model="selectedPages" type="checkbox" :value="p.page_id" :disabled="busy||!p.preview_ready">{{batch.files.find(f=>f.file_id===p.file_id)?.name}} · {{p.number+1}}页 <span v-if="p.extracted?.student_number">（识别学号 {{p.extracted.student_number}}，仍需核对）</span></label><button class="primary" :disabled="busy||batch.cancelled||!paper?.configured" @click="group">已核对，确认此学生页组</button></div></div>
          <fieldset v-if="paperForm" class="ocr-paper-form" :disabled="busy" @input="touch"><h3>最小试卷配置</h3><label>考试名称<input v-model="paperForm.name" maxlength="200"></label><label>考试类型<select v-model="paperForm.type"><option value="monthly">正式考试</option><option value="practice">练习</option><option value="homework">作业</option></select></label><article v-for="(item,i) in paperForm.items" :key="i" class="ocr-inset"><div class="ocr-row"><label>题号<input v-model="item.label" maxlength="50"></label><label>满分<input v-model="item.max_score" type="number" min="0.01" step="0.01"></label><button class="text-button danger" @click="paperForm.items.splice(i,1)">移除此题</button></div><OCRQuestionFields :api="api" v-model="item.question" @dirty="touch"/><label class="check-row"><input v-model="item.confirm_review" type="checkbox">已人工核对本题及审核警告</label></article><div class="ocr-actions"><button class="secondary" @click="addPaperItem">＋ 添加一道题</button><button class="primary" @click="savePaper">保存试卷配置</button></div></fieldset>
        </details>
        <div v-if="batch.sheets.length" class="ocr-review"><section class="ocr-card ocr-students"><h2>学生作答</h2><div v-for="s in batch.sheets" :key="s.sheet_id" class="ocr-student-row"><input v-model="selectedSheets" type="checkbox" :value="s.sheet_id" :aria-label="'选择'+s.student_name+'供OCR助手操作'"><button class="secondary" :aria-pressed="s.sheet_id===sheetId" @click="chooseSheet(s.sheet_id)">{{s.student_name}}<small>{{s.state==='published'?'已入库':s.answers.filter(a=>a.confirmed).length+'/'+s.answers.length+'题已确认'}}</small></button></div></section><section class="ocr-card" v-if="sheet"><h2>{{sheet.student_name}} · {{sheet.paper_name}}</h2><p>汇总：{{totalScore}} / {{totalMaximum}} 分 · 待复核 {{pendingConfirmations}} 题</p><p v-if="!sheet.grouping_confirmed" class="error">原文已变化，请展开上方分组重新核对。</p><div v-if="sheet.issues.length" class="error"><p v-for="issue in sheet.issues" :key="issue">{{issue}}</p><button class="secondary" :disabled="busy" @click="resolveIssues">已人工合并 / 处理这些题号</button></div><div class="ocr-page-buttons"><button v-for="(a,i) in sheet.answers" :key="a.draft_id" class="secondary" :aria-pressed="i===answerIndex" @click="chooseAnswer(i)">{{a.label}} {{a.confirmed?'✓':''}}</button></div><fieldset v-if="answer&&answerEdit" :disabled="busy||batch.cancelled"><p><span class="tag">{{types[answer.question.question_type]}}</span> 第{{answer.label}}题 · 满分{{answer.max_score}}</p><QuestionVisuals :stem="answer.question.content" :content="answer.question.visual_content" :api="api" slot="content"/><QuestionOptions :options="answer.question.options" :content="answer.question.visual_content" :api="api"/><p><b>标准答案：</b><span v-html="render(answer.question.answer)"></span></p><div v-if="answer.suggestion" class="ocr-suggestion"><template v-if="answer.suggestion.state==='manual_required'">AI未能可靠判分，请人工复核：{{answer.suggestion.error}}</template><template v-else>AI建议：{{answer.suggestion.score}} / {{answer.max_score}}分 · <span v-html="render(answer.suggestion.reason)"></span></template></div><label>学生作答<textarea v-model="answerEdit.answer" rows="4" maxlength="20000" @input="touch"></textarea></label><label class="check-row"><input v-model="answerEdit.blank_confirmed" type="checkbox" @change="touch">我已对照原页确认本题确实空白（漏识别不能勾选）</label><label>教师最终分数<input v-model="answerEdit.final_score" type="number" min="0" :max="answer.max_score" step="0.01" @input="touch"></label><label>复核理由<textarea v-model="answerEdit.reason" rows="2" maxlength="4000" @input="touch"></textarea></label><div class="ocr-actions"><button class="secondary" @click="saveAnswer(false)">保存修正，稍后复核</button><button class="primary" @click="saveAnswer(true)">确认本题最终结果</button></div></fieldset><details class="ocr-inset"><summary>查看本学生原页</summary><button v-for="id in sheet.page_ids" :key="id" class="text-button" @click="async()=>{await choosePage(id);section='pages'}">原页 #{{id}}</button></details><div class="ocr-actions"><button class="secondary" :disabled="busy||dirty||batch.cancelled" @click="grade">AI建议批改本份</button></div><div v-if="sheet.attempts.length" class="ocr-inset"><p>该学生已有此考试记录，请明确处理方式。</p><label>处理方式<select v-model="publishMode"><option value="">请选择</option><option value="new" :disabled="!!sheet.record_id">新增考试尝试</option><option value="revise">修订已有尝试</option></select></label><template v-if="publishMode==='revise'"><label>原考试尝试<select v-model="targetRecord"><option value="">请选择</option><option v-for="r in sheet.attempts" :key="r.record_id" :value="r.record_id">第{{r.attempt_number}}次 · {{new Date(r.taken_at).toLocaleString()}}</option></select></label><label>修订原因<input v-model="revisionReason" maxlength="4000"></label></template></div><button class="primary" :disabled="busy||dirty||pendingConfirmations>0||!sheet.grouping_confirmed||sheet.issues.length>0||batch.cancelled" @click="publish">{{sheet.record_id?'确认修订并保存考试记录':'教师确认，录入考试记录'}}</button><p v-if="sheet.record_id" class="ocr-notice">考试记录 #{{sheet.record_id}} 已保存 · 诊断：{{sheet.diagnosis?.state||'等待'}} <span v-if="sheet.diagnosis?.error">{{sheet.diagnosis.error}}</span></p></section></div><p v-else class="empty">先配置试卷并确认学生页组，再开始逐题复核。</p>
      </template>
      <div v-if="section==='import'&&batch.purpose==='question_paper'" class="ocr-question-review">
       <aside class="ocr-card question-picker">
        <h2>题目 <span class="ocr-count">{{paperDrafts.length}}</span></h2>
        <div v-if="paperDrafts.length" class="question-picks">
          <button v-for="d in paperDrafts" :key="d.draft_id" class="secondary" :aria-pressed="d.draft_id===draftId" :disabled="busy" @click="chooseDraft(d.draft_id)">
            <b>第{{d.label||'？'}}题</b>
            <small>{{draftStatuses[d.review_state]}}<span v-if="batch.files.length>1&&d.page_id" class="paper-question-source">{{pageLabelById(d.page_id)}}</span></small>
          </button>
        </div>
        <button class="text-button" :disabled="busy||batch.cancelled" @click="newDraft">＋ 手动补充题目</button>
        <details v-if="draft" class="ocr-tool"><summary>查看原卷</summary><button v-for="source in draft.sources" :key="source.page_id" class="text-button" @click="showSourcePage(source.page_id)">查看{{pageLabelById(source.page_id)}}原图与修正工具</button></details>
       </aside>
       <section v-if="draftEdit" class="ocr-card question-review-card"><div class="ocr-row"><h2>第{{draftLabel||'？'}}题</h2><span v-if="dirty" class="muted small">有未保存的修改</span><span v-else-if="importedCurrent" class="ocr-saved-label">本版本已入库</span></div>
        <p v-if="draftMissing.length" class="ocr-hint" role="status">还需补齐：{{draftMissing.join('、')}}。</p>
        <label v-if="!draftId">新题题号<input v-model="draftLabel" maxlength="50" @input="touch"></label><OCRQuestionFields :key="draftId||'new'" :api="api" :field-origins="draft?.field_origins" :saved-stem="draft?.data.content" v-model="draftEdit" :disabled="busy||batch.cancelled" image-editable @dirty="touch" @edit-images="openDraftImages"/>
        <div v-if="updatedImageDraft===draftId" class="ocr-hint"><p>来源页的图片已修改。采用后会替换本题插图，并需要重新检查。</p><button type="button" class="secondary" :disabled="busy||batch.cancelled" @click="useUpdatedImages">使用已确认的新图片</button></div>
        <details class="ocr-tool"><summary>题号、图片关联与来源（需要时调整）</summary><label v-if="draftId">题号<input v-model="draftLabel" maxlength="50" @input="touch"></label><p class="muted small">图片需要重新框选时，打开左侧“查看原卷”。</p><label class="check-row"><input v-model="replaceVisuals" type="checkbox" @change="touch">使用来源页已确认的图片，替换本题当前插图</label><label v-for="p in paperPages" :key="p.page_id" class="check-row"><input v-model="draftSources" type="checkbox" :value="p.page_id" @change="touch">{{pageLabel(p)}}</label></details>
        <section class="import-actions"><h3>保存与入库</h3><p v-if="draft?.audit?.overall==='blocked'" class="error">检查发现需要修改的问题，请先展开检查详情。</p><p v-else-if="importReady&&!importedCurrent" class="muted small">{{draft.audit.overall==='warning'?'自动检查有覆盖限制，请对照原卷人工确认后入库。':'检查已完成，请确认题目内容后入库。'}}</p>
         <div class="ocr-actions"><button v-if="dirty||!draftId" class="primary" :disabled="busy||batch.cancelled" @click="saveDraft">保存草稿</button><button v-else-if="!importedCurrent&&!importReady" class="primary" :disabled="busy||draftMissing.length>0||batch.cancelled" @click="auditDraft">{{draft?.audit?'重新检查题目':'检查题目，准备入库'}}</button><p v-else-if="importedCurrent" class="muted small">当前题目已在题库中。修改后保存并重新检查，可另存新版本。</p></div>
         <div v-if="importReady&&!importedCurrent" class="import-confirmation"><label>保存到题库<select v-model="bankId"><option value="">请选择本人题库</option><option v-for="b in banks" :key="b.bank_id" :value="b.bank_id">{{b.name}}</option></select></label><label class="check-row"><input v-model="importReviewed" type="checkbox">题目、图片和标准答案已核对，确认入库</label><label v-if="draft?.imports.length" class="check-row"><input v-model="newVersion" type="checkbox">保留原题，明确创建一个新版本</label><button class="primary" :disabled="busy||!bankId||!importReviewed||batch.cancelled||(draft.imports.length&&!newVersion)" @click="importDraft">确认导入本人题库</button></div>
        </section>
        <details v-if="draft?.audit" class="ocr-tool"><summary>查看检查详情</summary><p v-for="(label,dimension) in {coefficient:'方程式配平',condition:'反应条件',product:'产物',structure:'化学结构与格式'}" :key="dimension"><b>{{label}}：</b><span v-html="render(draft.audit[dimension]?.detail)"></span></p></details>
        <details v-if="draft?.field_origins" class="ocr-tool"><summary>查看识别来源记录</summary><p class="muted small">{{Object.entries(draft.field_origins).map(([name,origin])=>({visual_content:'图文',content:'题干',answer:'答案',analysis:'解析',options:'选项',knowledge_points:'知识点',difficulty:'难度',question_type:'题型'}[name]||name)+'（'+({extracted:'原文提取',inferred:'自动补全',teacher:'教师修改'}[origin]||'待核对')+'）').join('、')}}</p><p v-for="source in draft.sources" :key="source.page_id" class="muted small source-snippet"><span v-html="render(source.snippet)"></span></p></details>
       </section><section v-else class="ocr-card"><h2>还没有题目草稿</h2><p class="muted">可提取时，点击“提取已识别题目”，也可以手动补充。</p></section>
      </div>

      <section v-if="resultItems.length" class="ocr-card" aria-live="polite"><h2>保存结果</h2><p v-for="(result,i) in resultItems" :key="i" :class="result.status==='failed'?'error':'ocr-notice'">#{{result.sheet_id||result.draft_id}} · {{result.status==='saved'?'保存成功':'未保存'}} {{result.error?.message||result.error||''}} <span v-if="result.record_id">考试记录 #{{result.record_id}}</span><span v-if="result.question_id">题目 #{{result.question_id}}</span></p></section>
      <section v-if="chatOpen" class="ocr-card ocr-chat"><h2>OCR助手</h2><p class="muted">勾选左侧学生作答限定范围。开始批改和保存均需点击确认卡；助手不能代替教师逐题复核。</p><p>当前明确选中 {{selectedSheets.length}} 份作答</p><div v-for="message in conversation?.messages||[]" :key="message.message_id" class="ocr-message"><b>你：</b><span v-html="render(message.content)"></span><p>{{message.response?.message||'消息处理中或已中断，可重新发送'}}</p></div><article v-for="card in conversation?.actions||[]" :key="card.action_id" class="ocr-inset"><b>{{card.kind==='grade'?'开始建议批改':'正式保存已复核作答'}}</b><p>批次 #{{card.scope.batch_id}} · {{card.scope.sheets.length}}份 · {{card.state}}</p><ul><li v-for="s in card.scope.sheets" :key="s.sheet_id">{{batch.sheets.find(x=>x.sheet_id===s.sheet_id)?.student_name}} · {{batch.sheets.find(x=>x.sheet_id===s.sheet_id)?.paper_name}} · 作答版本{{s.revision}}</li></ul><p class="muted small">有效至 {{new Date(card.expires_at).toLocaleTimeString()}}。{{card.kind==='save'?'将写入正式考试并同步错题/诊断。':'将调用AI生成建议，仍需教师复核。'}}</p><div v-if="card.state==='pending'" class="ocr-actions"><button class="primary" :disabled="busy||chatBusy" @click="action(card)">核对范围，确认执行</button><button class="secondary" :disabled="busy||chatBusy" @click="action(card,true)">取消此动作</button></div><p v-if="card.result">{{card.result.error|| (card.result.saved!==undefined?'已保存 '+card.result.saved+' 份':'已建立批改任务')}}</p><p v-for="(result,i) in card.result?.items||[]" :key="i" :class="result.status==='failed'?'error':'muted'">作答 #{{result.sheet_id}} · {{result.status==='saved'?'已保存':result.error?.message||result.error||'未保存'}}</p></article><form @submit.prevent="sendChat"><label>对话<textarea v-model="chatText" rows="2" maxlength="4000" placeholder="查询当前批次进度，或为选中的作答提出批改 / 保存动作" :disabled="chatBusy||busy"></textarea></label><button class="primary" :disabled="chatBusy||busy||!chatText.trim()||!conversation">{{chatBusy?'正在处理…':'发送'}}</button></form></section>
    </template>
    <p v-if="deletedBatch" class="ocr-notice" role="status">{{batchName(deletedBatch)}} 已删除。<button class="text-button" :disabled="busy" @click="undoDelete">撤销删除</button></p><section v-if="deleteTarget" class="ocr-card delete-confirmation" role="alertdialog" aria-label="删除历史批次"><h2>删除{{deleteTarget.purpose==='question_paper'?' ':''}}{{batchName(deleteTarget)}}？</h2><p>该记录将从历史列表移除，尚未完成的处理会停止。已入库的题目、插图和成绩会保留，删除后可以撤销。</p><p v-if="hasEdits&&batch?.batch_id===deleteTarget.batch_id" class="ocr-hint">确认删除也会放弃尚未保存的修改。取消删除会保留当前编辑。</p><div class="ocr-actions"><button class="secondary" :disabled="busy" @click="deleteTarget=null">取消</button><button class="danger-button" :disabled="busy" @click="deleteHistory">确认删除批次</button></div></section>
    <details class="ocr-card ocr-history-panel"><summary>{{purpose==='question_paper'?'试卷导入记录':'上传与批改记录'}} <span class="ocr-count">{{historyTotal}}</span></summary><div class="ocr-row"><button class="secondary" :disabled="busy" @click="act(loadHistory)">刷新历史</button></div><p v-if="!historyRows.length" class="muted">还没有上传记录。</p><div v-for="item in historyRows" :key="item.batch_id" class="ocr-history-row"><button class="ocr-history secondary" :disabled="busy" @click="chooseBatch(item.batch_id)"><b>{{batchName(item)}}</b><span>{{item.purpose==='answer_sheet'?'批改材料 · ':'上传于 '}}{{uploadTime(item.created_at)}}</span></button><button class="text-button danger" :disabled="busy" :aria-label="'删除'+batchName(item)" @click="prepareDelete(item)">删除</button></div><div class="ocr-actions"><button class="secondary" :disabled="busy||historyPage===0" @click="act(async()=>{historyPage--;await loadHistory()})">上一页批次</button><span>共{{historyTotal}}批</span><button class="secondary" :disabled="busy||(historyPage+1)*20>=historyTotal" @click="act(async()=>{historyPage++;await loadHistory()})">下一页批次</button></div></details>
    <details v-if="capabilities" class="ocr-capabilities"><summary>识别服务状态</summary><div><span>百度OCR：{{capabilities.baidu.configured?'已配置':'未配置'}}</span><span>MinerU：{{capabilities.mineru.configured?'CLI可用，解析时校验模型':'未配置（PDF走百度兜底）'}}</span><span>AI：{{capabilities.llm.configured?'已配置':'未配置，可人工录入/判分'}}</span></div></details>
  </section>
</template>

<style scoped>
.ocr-workbench{display:grid;align-content:start;gap:12px;min-width:0;color:#1a1a2e}
.ocr-card{background:#fff;border:1px solid #0021471c;border-radius:10px;padding:14px;min-width:0}
.ocr-card h2{margin:0 0 8px;font-size:17px;font-weight:600;color:#002147}
.ocr-card h3{margin:12px 0 8px;font-size:15px}
.ocr-workbench label{display:flex;flex-direction:column;gap:6px;margin:8px 0;font-size:13px}
.ocr-workbench input,.ocr-workbench select,.ocr-workbench textarea{max-width:100%;box-sizing:border-box}
.ocr-workbench textarea{width:100%;resize:vertical}
.ocr-workbench fieldset{min-width:0;border:0;margin:0;padding:0}
.ocr-workbench fieldset.ocr-card{padding:14px}
.ocr-toolbar,.ocr-row,.ocr-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.ocr-row{justify-content:space-between}
.ocr-toolbar{align-items:center}
.ocr-toolbar label{min-width:0;margin:0;flex:0 1 360px;flex-direction:row;align-items:center;gap:12px;white-space:nowrap}
.ocr-toolbar select{min-width:0;flex:1}
.ocr-toolbar .ocr-actions{margin-left:auto}
.ocr-upload{display:grid;align-content:start;gap:10px}
.ocr-drop{position:relative;border:1px dashed #00214740;background:#fff;border-radius:10px;text-align:center;transition:border-color .15s,background .15s}
.ocr-drop:hover,.ocr-drop:focus-within{border-color:#002147;background:#faf8f5}
.ocr-drop:focus-within{outline:2px solid #002147;outline-offset:3px}
.ocr-workbench .ocr-drop-label{display:grid;grid-template-columns:28px minmax(0,auto);align-content:center;align-items:center;justify-content:center;column-gap:14px;row-gap:4px;min-height:112px;box-sizing:border-box;padding:18px 20px;margin:0;cursor:pointer;text-align:left}
.ocr-drop-label svg{color:#002147;width:28px;height:28px;grid-row:span 2}
.ocr-drop-label strong{font-size:15px;font-weight:500;color:#002147}
.ocr-drop-label span{font-size:12px;color:#6b7280;line-height:1.6}
.ocr-drop input{position:absolute;width:1px;height:1px;opacity:0;overflow:hidden}
.ocr-upload-footer{display:flex;justify-content:space-between;align-items:center;gap:12px}
.ocr-upload-footer p{margin:0}
.ocr-upload-footer button{flex-shrink:0}
.ocr-file-list{margin:0;padding:0;list-style:none;border:1px solid #0021471c;border-radius:8px;background:#fff}
.ocr-file-list li{display:flex;align-items:center;gap:12px;justify-content:space-between;padding:8px 12px;font-size:13px}
.ocr-file-list li+li{border-top:1px solid #00214712}
.ocr-file-list span{min-width:0;overflow-wrap:anywhere}
.ocr-file-list small{color:#6b7280;flex-shrink:0}
.ocr-upload-options{font-size:12px;color:#6b7280}
.ocr-upload-options summary{font-weight:400}
.ocr-batch-summary h2{display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;margin:0 0 6px}
.ocr-batch-summary .muted{font-size:12px;margin:0}
.ocr-batch-summary h2,.ocr-history b,.paper-group ol span{overflow-wrap:anywhere;min-width:0}
.paper-progress{display:flex;flex-wrap:wrap;gap:4px 20px;margin-top:12px;font-size:13px}
.paper-summary-tools{display:flex;align-items:start;gap:4px 14px;flex-wrap:wrap;border-top:1px solid #00214712;margin-top:10px;padding-top:8px}
.paper-details{flex:1 1 180px;min-width:0;font-size:13px}
.paper-details>summary{color:#0d7377;padding:4px 0}
.paper-detail-note{margin:6px 0;font-size:13px}
.paper-error{color:#b43c28}
.paper-progress-items{list-style:none;padding:0;margin:6px 0;max-height:224px;overflow-y:auto}
.paper-progress-items li{display:flex;align-items:baseline;flex-wrap:wrap;gap:0 8px;padding:4px 0;overflow-wrap:anywhere}
.paper-progress-items li+li{border-top:1px solid #00214712}
.paper-progress-items .text-button,.paper-groups .text-button{padding:4px 6px;text-align:left}
.paper-groups{display:flex;align-items:center;flex-wrap:wrap;gap:4px 8px}
.paper-group-editor .ocr-actions{margin-top:10px}
.paper-group{margin:12px 0}
.paper-group ol{margin:8px 0;padding-left:26px}
.paper-group li button{margin-left:8px}
.paper-question-source{display:block;overflow-wrap:anywhere}
.ocr-job-details{margin-top:10px;padding-top:8px;border-top:1px solid #00214712;font-size:12px;color:#6b7280}
.ocr-job-details .ocr-actions{margin-top:12px}
.ocr-capabilities{font-size:12px;color:#6b7280;padding:0 4px}
.ocr-capabilities>div{display:flex;gap:16px;flex-wrap:wrap;padding-top:12px}
.ocr-capabilities summary{font-weight:400}
.ocr-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}
.ocr-review{display:grid;grid-template-columns:200px minmax(0,1fr);gap:14px;align-items:start}
.ocr-preview{display:block;width:100%;max-height:800px;object-fit:contain;background:#faf8f5;margin-top:16px;border:1px solid #00214712;border-radius:4px}
.ocr-page-buttons{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.ocr-page-buttons button{overflow-wrap:anywhere;max-width:100%}
.source-page-picker{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:8px;align-items:stretch;max-width:440px;margin:10px 0}
.source-page-picker select{min-width:0}
.source-page-picker button{padding-inline:10px}
.source-paper-tools{gap:4px 8px;margin:8px 0}
[aria-pressed=true]{outline:2px solid #002147;outline-offset:1px;background:#00214708}
.ocr-tabs{display:flex;gap:24px;border-bottom:1px solid #0021471c;overflow-x:auto}
.ocr-tabs button{border:0;border-bottom:2px solid transparent;background:transparent;padding:8px 2px;color:#6b7280;white-space:nowrap}
.ocr-tabs .selected{border-bottom-color:#002147;font-weight:600;color:#002147}
.ocr-inset{background:#faf8f5;border:1px solid #00214712;border-radius:8px;padding:12px;margin:12px 0}
.ocr-paper-form{border-top:1px solid #0021471c!important;margin-top:24px!important}
.ocr-suggestion{background:#0d73770a;padding:14px;border-left:3px solid #0d7377;margin:16px 0}
.ocr-student-row{display:flex;gap:10px;align-items:center;margin:12px 0}
.ocr-student-row button{flex:1;text-align:left;min-width:0}
.ocr-student-row>input{width:auto;flex-shrink:0}
.ocr-student-row small{display:block;font-size:12px;margin-top:5px}
.ocr-notice{color:#2c6e49;background:#2c6e4909;padding:12px 16px;border-radius:8px;font-size:13px}
.ocr-history-panel>summary{color:#002147;font-size:14px;display:list-item}
.ocr-history-panel>.ocr-row{margin-top:10px;justify-content:flex-end}
.ocr-count{font-size:12px;color:#6b7280;font-weight:400;margin-left:6px}
.ocr-history{display:flex;width:100%;justify-content:space-between;gap:16px;text-align:left;margin:8px 0;flex-wrap:wrap}
.ocr-history-row{display:flex;align-items:center;gap:12px}
.ocr-history-row>.ocr-history{flex:1;min-width:0;border-color:transparent;border-bottom-color:#00214712;border-radius:0}
.ocr-history span{color:#6b7280;font-size:12px}
.ocr-workbench .check-row{flex-direction:row;align-items:flex-start;gap:8px}
.ocr-workbench .check-row input{width:auto;flex-shrink:0;margin-top:3px}
.ocr-message{padding:12px 0;border-bottom:1px solid #00214712;white-space:pre-wrap;overflow-wrap:anywhere}
.ocr-chat{border-top:2px solid #0d7377}
.ocr-workbench summary{cursor:pointer;font-weight:500;line-height:1.7}
.ocr-workbench article{overflow-wrap:anywhere;min-width:0}
.ocr-workbench button:focus-visible,.ocr-workbench summary:focus-visible{outline:2px solid #002147;outline-offset:3px}
.delete-confirmation{border-color:#b43c2840}
.ocr-question-review{display:grid;grid-template-columns:minmax(0,200px) minmax(0,1fr);gap:14px;align-items:start}
.question-picker{position:sticky;top:20px}
.question-picks{display:grid;grid-template-columns:minmax(0,1fr);gap:6px;max-height:48vh;overflow-y:auto;margin:8px -4px;padding:5px}
.question-picks button{display:flex;width:100%;min-width:0;align-items:center;justify-content:space-between;gap:6px;text-align:left;padding:7px 8px;white-space:normal;overflow-wrap:anywhere}
.question-picks b,.question-picks small{min-width:0}
.question-picks small{color:#6b7280;font-weight:400}
.question-picker>.ocr-tool button{max-width:100%;white-space:normal;overflow-wrap:anywhere;text-align:left}
.ocr-tool{border-top:1px solid #0021471c;margin-top:14px;padding-top:10px}
.ocr-tool>summary{color:#6b7280;font-size:13px}
.ocr-hint{background:#faf8f5;padding:8px 12px;margin:8px 0;border-radius:8px;color:#002147;font-size:13px;line-height:1.7}
.ocr-saved-label{color:#2c6e49;font-size:13px}
.import-actions{border-top:1px solid #0021471c;margin-top:14px;padding-top:4px}
.import-actions h3{font-size:16px}
.import-confirmation{margin-top:16px}
.source-reading{line-height:1.9;max-height:480px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;padding-top:12px;font-size:13px}
.source-review{grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);align-items:start}.source-original{position:sticky;top:20px;align-self:start}.source-content>.ocr-row h2{margin:0}.source-content>.ocr-row button{padding:8px 12px;font-size:12px}.source-content>.small{margin:12px 0 18px}.purpose-notice{padding:12px 14px;background:#faf8f5;border-left:3px solid #d4a574;margin:14px 0 18px;border-radius:4px;font-size:13px;line-height:1.7}.purpose-notice p{margin:6px 0;color:#6b7280}.purpose-notice button{padding:0;margin-top:4px}.ocr-raw-text{border-top:1px solid #0021471c;padding-top:14px;margin-top:20px}.ocr-raw-text summary{font-size:13px}.ocr-raw-text summary span{margin-left:8px}.review-next{margin-top:16px}
.source-snippet{white-space:pre-wrap;max-height:240px;overflow:auto}
.formula-candidate{padding:12px 0;border-bottom:1px solid #0021471c}
.ocr-workbench :deep(.katex-display){max-width:100%;overflow-x:auto;overflow-y:hidden;padding:4px 0}
@media(max-width:1000px){
 .ocr-grid,.ocr-review,.ocr-question-review{grid-template-columns:1fr}
 .ocr-students{display:flex;gap:12px;flex-wrap:wrap}
 .ocr-students h2{width:100%}
 .question-picker,.source-original{position:static}
 .question-picks{display:flex;max-height:none;overflow-x:auto;gap:8px;margin:8px -4px}
 .question-picks button{width:auto;flex:0 0 auto;align-items:flex-start;min-width:85px;max-width:160px;flex-direction:column}
 .source-reading{max-height:450px}
}
@media(max-width:600px){
 .ocr-workbench{gap:12px}
 .ocr-card,.ocr-workbench fieldset.ocr-card{padding:12px}
 .ocr-toolbar label{min-width:0;flex:1 1 100%}
 .ocr-tabs{gap:18px}
 .ocr-tabs button{font-size:12px}
 .ocr-actions{align-items:stretch}
 .ocr-actions button{flex:1}
 .ocr-upload-footer{align-items:stretch;flex-direction:column;gap:12px}
 .ocr-workbench .ocr-drop-label{min-height:112px;padding:16px 12px;column-gap:10px}
 .ocr-drop-label strong{font-size:14px}
 .ocr-preview{max-height:480px}
 .ocr-history-row{gap:4px}
}
</style>
