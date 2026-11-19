import {test} from 'node:test'
import assert from 'node:assert/strict'
import {workbenchTab,workbenchURL} from '../src/workbenchRoutes.js'
import {mountWorkbench} from './workbench-harness.js'

test('canonical workbench routes round-trip and keep role-specific practice destinations',()=>{
 for(const tab of ['create','bank','past','exams','diagnosis','practice','wrong','review','dashboard','warnings','ocr','notifications'])
  assert.equal(workbenchTab(workbenchURL(tab)),tab)
 assert.equal(workbenchURL('practice','student'),'/practice')
 for(const path of ['/ocr','/ocr/grading','/ocr-grading'])assert.equal(workbenchTab(path),'ocr')
 assert.equal(workbenchTab('/wrong/training/12?from=me'),'wrong')
 assert.equal(workbenchTab('/workbench',{tab:'history'}),'history')
 assert.equal(workbenchURL('history'),'/workbench')
 assert.equal(workbenchTab('/dashboard',{tab:'history'}),'dashboard')
})
test('cancelled browser navigation restores the previous practice path and full query',async()=>{
 const path='/practice/manage?session=7&kp=redox'
 const ui=await mountWorkbench(async()=>({items:[],total:0}),path)
 try{
  ui.button('障碍诊断').props.onClick();await ui.flush()
  ui.history.go(-1);await ui.flush()
  assert.equal(ui.location.pathname,path)
  ui.allowNavigation(false);ui.history.go(1);await ui.flush()
  assert.equal(ui.location.pathname,path)
  assert.equal(ui.all(e=>e.props.class==='practice-stub').length,1)
 }finally{ui.unmount()}
})
test('refreshing authoring history restores its tab and loads its data after identity',async()=>{
 let reads=0
 const ui=await mountWorkbench(async path=>{if(path.startsWith('/api/workbench/questions'))reads++;return {items:[],total:0}},
  '/workbench','teacher',{tab:'history'})
 try{await ui.flush();assert.equal(ui.history.state.tab,'history');assert.equal(reads,1)}finally{ui.unmount()}
})

test('exam workspace sections restore from their URLs without history state',async()=>{
 for(const [tab,label] of [['past','历史真题库'],['exams','考试列表']]){
  const ui=await mountWorkbench(async()=>({items:[],total:0}),'/workbench?view='+tab)
  try{
   assert.equal(ui.history.state.tab,tab)
   assert.equal(ui.button(label).props['aria-current'],'page')
   if(tab==='exams')assert.equal(ui.all(e=>e.props.class==='exam-list-stub').length,1)
   else assert.match(ui.text(ui.root),/历史真题资源尚未接入/)
  }finally{ui.unmount()}
 }
})

test('returning to OCR authoring keeps a refreshable mode URL and embedded paper import',async()=>{
 const ui=await mountWorkbench()
 let url
 try{
  await ui.button('OCR 上传').props.onClick();await ui.flush()
  ui.button('题库管理').props.onClick();await ui.flush()
  ui.button('出题工作台').props.onClick();await ui.flush()
  url=ui.location.pathname
  assert.equal(url,'/workbench?mode=ocr')
  const ocr=ui.all(e=>e.props.class==='ocr-stub')
  assert.equal(ocr.length,1)
  assert.equal(ocr[0].props['data-purpose'],'question_paper')
  assert.equal(ocr[0].props['data-embedded'],true)
 }finally{ui.unmount()}
 const refreshed=await mountWorkbench(undefined,url)
 try{assert.equal(refreshed.all(e=>e.props.class==='ocr-stub').length,1)}finally{refreshed.unmount()}
})

test('Back and Forward restore authoring modes after switching away from OCR',async()=>{
 const ui=await mountWorkbench()
 try{
  await ui.button('OCR 上传').props.onClick();await ui.flush()
  ui.button('题库管理').props.onClick();await ui.flush()
  ui.button('出题工作台').props.onClick();await ui.flush()
  await ui.button('AI 生成').props.onClick();await ui.flush()
  const length=ui.history.length
  ui.history.go(-1);await ui.flush()
  assert.equal(ui.all(e=>e.props.class==='bank-stub').length,1)
  ui.history.go(-1);await ui.flush()
  assert.equal(ui.location.pathname,'/workbench?mode=ocr')
  assert.equal(ui.all(e=>e.props.class==='ocr-stub').length,1)
  ui.history.go(1);await ui.flush()
  ui.history.go(1);await ui.flush()
  assert.equal(ui.location.pathname,'/workbench')
  assert.equal(ui.all(e=>e.props.class==='ocr-stub').length,0)
  assert.equal(ui.all(e=>e.props.class==='ai-panel').length,1)
  assert.equal(ui.history.length,length)
 }finally{ui.unmount()}
})

test('manual creation after OCR writes the manual URL before refreshing',async()=>{
 const ui=await mountWorkbench()
 let url
 try{
  await ui.button('OCR 上传').props.onClick();await ui.flush()
  ui.button('题库管理').props.onClick();await ui.flush()
  await ui.button('手动创建题目').props.onClick();await ui.flush()
  url=ui.location.pathname
  assert.equal(url,'/workbench?mode=manual')
  assert.equal(ui.all(e=>e.props.class==='ocr-stub').length,0)
  assert.equal(ui.all(e=>e.props.class==='question-form').length,1)
 }finally{ui.unmount()}
 const refreshed=await mountWorkbench(undefined,url)
 try{assert.equal(refreshed.all(e=>e.props.class==='question-form').length,1)}finally{refreshed.unmount()}
})

test('OCR draft navigation veto preserves the embedded mode and URL',async()=>{
 const ui=await mountWorkbench(undefined,'/workbench?mode=ocr')
 try{
  ui.allowNavigation(false)
  ui.button('考试列表').props.onClick();await ui.flush()
  assert.equal(ui.location.pathname,'/workbench?mode=ocr')
  assert.equal(ui.all(e=>e.props.class==='ocr-stub').length,1)
  await ui.button('手动录入').props.onClick();await ui.flush()
  assert.equal(ui.location.pathname,'/workbench?mode=ocr')
  assert.equal(ui.all(e=>e.props.class==='ocr-stub').length,1)
 }finally{ui.unmount()}
})
