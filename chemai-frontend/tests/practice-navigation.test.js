import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountWorkbench} from './workbench-harness.js'

test('student practice deep link survives login, Back and Forward alongside diagnosis',async()=>{
 const ui=await mountWorkbench(undefined,'/practice','student')
 try{
  assert.equal(ui.location.pathname,'/practice')
  assert.equal(ui.all(e=>e.props.class==='practice-stub').length,1)
  ui.button('障碍诊断').props.onClick();await ui.flush()
  assert.equal(ui.location.pathname,'/diagnosis')
  ui.history.go(-1);await ui.flush()
  assert.equal(ui.location.pathname,'/practice')
  assert.equal(ui.all(e=>e.props.class==='practice-stub').length,1)
  ui.history.go(1);await ui.flush()
  assert.equal(ui.location.pathname,'/diagnosis')
  assert.equal(ui.button('出题工作台'),undefined)
 }finally{ui.unmount()}
})
