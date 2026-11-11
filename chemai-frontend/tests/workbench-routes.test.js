import {test} from 'node:test'
import assert from 'node:assert/strict'
import {workbenchTab,workbenchURL} from '../src/workbenchRoutes.js'
import {mountWorkbench} from './workbench-harness.js'

test('canonical workbench routes round-trip and keep role-specific practice destinations',()=>{
 for(const tab of ['create','bank','diagnosis','practice','wrong','review','dashboard','warnings','ocr','notifications'])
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
