import {test} from 'node:test'
import assert from 'node:assert/strict'
import {reactive} from 'vue'
import {buildOCRPageReview} from '../src/ocrReview.js'

test('raw OCR stays verbatim when extraction is missing, even with question and answer-looking lines',()=>{
 const raw='1. 下列说法正确的是？\nA. 水\nB. 氧气\n答案：B\n\n2. 学生作答 A'
 const review=buildOCRPageReview({page_id:1,text:raw,extracted:null})
 assert.equal(review.rawText,raw)
 assert.deepEqual(review.questions,[])
 assert.deepEqual(review.linkedAnswers,[])
 assert.deepEqual(review.unverifiedAnswers,[])
 assert.equal(review.hasStructuredContent,false)
})

test('legacy extracted questions with complete labeled option lines stay reviewable without inventing an answer',()=>{
 const options='A. 纸张\nB. 石印画\nC. 木雕\nD. 釉面陶器'
 const page={page_id:1,text:'原始整页\n内容',extracted:{questions:[{label:'1',data:{
  content:'哪项材料与所学知识相关？',question_type:'choice',options,answer:'',analysis:'',knowledge_points:'',difficulty:null,
 }}],answers:[]}}
 const [question]=buildOCRPageReview(page).questions
 assert.equal(question.label,'1')
 assert.equal(question.content,'哪项材料与所学知识相关？')
 assert.equal(question.standardAnswer,'')
 assert.equal(question.optionsFormat,'labeled_lines')
 assert.equal(question.optionsText,options)
 assert.deepEqual(question.options,[{label:'A',text:'纸张'},{label:'B',text:'石印画'},{label:'C',text:'木雕'},{label:'D',text:'釉面陶器'}])
})

test('incomplete, duplicate, reordered or ambiguous option text is never guessed into four options',()=>{
 for(const options of ['A.甲\nB.乙\nD.丁','A.甲\nB.乙\nB.丙\nD.丁','B.乙\nA.甲\nC.丙\nD.丁',
  'A.甲 B.乙 C.丙 D.丁','A.甲\n后续说明\nB.乙\nC.丙\nD.丁']){
  const [question]=buildOCRPageReview({extracted:{questions:[{label:'1',data:{content:'题干',options}}]}}).questions
  assert.deepEqual(question.options,[])
  assert.equal(question.optionsFormat,'text')
  assert.equal(question.optionsText,options)
  assert.equal(question.standardAnswer,'')
 }
})

test('structured option arrays and explicit standard answers are retained separately',()=>{
 const review=buildOCRPageReview({page_id:1,extracted:{questions:[{label:'2',data:{content:'题干',
  options:['水','氧气','氢气','氮气'],answer:'B',analysis:'原文解析'}}],answers:[{label:'2',answer:'D'}]}})
 assert.equal(review.questions[0].standardAnswer,'B')
 assert.equal(review.questions[0].standardAnswerStatus,'unverified')
 assert.equal(review.questions[0].source,'extracted')
 assert.equal(review.questions[0].analysis,'原文解析')
 assert.deepEqual(review.questions[0].options[3],{label:'D',text:'氮气'})
 assert.equal(review.unverifiedAnswers[0].studentAnswer,'D')
 assert.equal(review.linkedAnswers.length,0)
})

test('linked student answer and paper standard answer keep distinct provenance',()=>{
 const page={page_id:5,text:'学生写了 A',extracted:{answers:[{label:'1',answer:'A'}]}}
 const sheets=[{sheet_id:9,page_ids:[5,6],student_name:'学生甲',answers:[{draft_id:12,label:'1',answer:'C',
  observed:true,confirmed:false,source:[{page_id:5,origin:'extracted'}],
  question:{content:'标准试卷题干',options:[{label:'A',text:'甲'},{label:'B',text:'乙'}],answer:'B',analysis:'标准解析'}}]}]
 const review=buildOCRPageReview(page,sheets),answer=review.linkedAnswers[0]
 assert.equal(answer.studentName,'学生甲')
 assert.equal(answer.studentAnswer,'C')
 assert.equal(answer.question.standardAnswer,'B')
 assert.equal(answer.question.standardAnswerStatus,'configured')
 assert.equal(answer.question.source,'paper_snapshot')
 assert.equal(answer.question.content,'标准试卷题干')
 assert.equal(answer.sourceScope,'page')
 assert.equal(answer.confirmed,false)
 assert.equal(review.unverifiedAnswers[0].studentAnswer,'A')
})

test('answers on unrelated pages or sheets do not leak into the current page review',()=>{
 const base={label:'1',answer:'A',question:{content:'题干',answer:'B'}}
 const sheets=[
  {sheet_id:1,page_ids:[1,2],answers:[{...base,draft_id:1,source:[{page_id:2}]}]},
  {sheet_id:2,page_ids:[3],answers:[{...base,draft_id:2,source:[{page_id:1}]}]},
  {sheet_id:3,page_ids:[1,2],answers:[{...base,draft_id:3,source:[{page_id:1}]}]},
 ]
 const review=buildOCRPageReview({page_id:1},sheets)
 assert.equal(review.linkedAnswers.length,1)
 assert.equal(review.linkedAnswers[0].sheetId,3)
})

test('missing OCR answer remains missing rather than copying the standard answer or inferring a blank',()=>{
 const sheets=[{sheet_id:1,page_ids:[1,2],answers:[{label:'4',answer:'',observed:false,blank_confirmed:false,
  confirmed:false,source:[],question:{content:'题目',answer:'D'}}]}]
 const [answer]=buildOCRPageReview({page_id:1},sheets).linkedAnswers
 assert.equal(answer.studentAnswer,'')
 assert.equal(answer.question.standardAnswer,'D')
 assert.equal(answer.observed,false)
 assert.equal(answer.blankConfirmed,false)
 assert.equal(answer.sourceScope,'sheet')
})

test('duplicate extracted labels are kept as separate evidence and not merged with guessed answers',()=>{
 const review=buildOCRPageReview({page_id:1,extracted:{
  questions:[{label:'1',data:{content:'第一处'}},{label:'1',data:{content:'第二处'}}],
  answers:[{label:'1',answer:'A'},{label:'1',answer:'B'}],notes:['重复题号，需核对'],
 }})
 assert.equal(new Set(review.questions.map(q=>q.id)).size,2)
 assert.equal(new Set(review.unverifiedAnswers.map(a=>a.id)).size,2)
 assert.deepEqual(review.questions.map(q=>q.standardAnswer),['',''])
 assert.deepEqual(review.notes,['重复题号，需核对'])
})

test('projection preserves formulas and cannot mutate input options or visual evidence',()=>{
 const page={page_id:1,extracted:{questions:[{label:'1',data:{content:'判断 $\\ce{H2O}$ 的组成。',
  options:[{label:'A',text:'$\\ce{H2}$'}],visual_content:{blocks:[{kind:'image',asset_id:'asset-1'}]}}}]}}
 const before=structuredClone(page),review=buildOCRPageReview(page)
 assert.deepEqual(page,before)
 assert.equal(review.questions[0].content,'判断 $\\ce{H2O}$ 的组成。')
 review.questions[0].options[0].text='modified'
 review.questions[0].visual_content.blocks[0].asset_id='modified'
 assert.deepEqual(page,before)
 assert.equal(buildOCRPageReview(null).hasStructuredContent,false)
})

test('reactive API data can be projected without cloning Vue proxies',()=>{
 const page=reactive({page_id:1,extracted:{questions:[{label:'1',data:{content:'带图题目',
  visual_content:{blocks:[{kind:'image',asset_id:'asset-1'}]}}}]}})
 const review=buildOCRPageReview(page)
 assert.equal(review.questions[0].visual_content.blocks[0].asset_id,'asset-1')
 review.questions[0].visual_content.blocks[0].asset_id='changed'
 assert.equal(page.extracted.questions[0].data.visual_content.blocks[0].asset_id,'asset-1')
})
