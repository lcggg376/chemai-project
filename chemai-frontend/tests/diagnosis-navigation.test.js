import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountWorkbench} from './workbench-harness.js'

test('teacher diagnosis navigation survives Back and Forward',async()=>{
 const ui=await mountWorkbench(async()=>({items:[],total:0}),'/exam-banks')
 try{ui.button('障碍诊断').props.onClick();await ui.flush();assert.equal(ui.location.pathname,'/diagnosis');assert.ok(ui.all(e=>e.props.class==='diagnosis-stub').length);ui.history.go(-1);await ui.flush();assert.equal(ui.location.pathname,'/exam-banks');ui.history.go(1);await ui.flush();assert.equal(ui.location.pathname,'/diagnosis')}
 finally{ui.unmount()}
})

test('student direct entry and history cannot expose teacher workbenches',async()=>{
 const ui=await mountWorkbench(async()=>({items:[],total:0}),'/workbench','student')
 try{assert.equal(ui.location.pathname,'/diagnosis');assert.equal(ui.button('出题工作台'),undefined);assert.equal(ui.button('题库管理'),undefined);ui.history.go(-1);await ui.flush();assert.equal(ui.location.pathname,'/diagnosis');assert.ok(ui.all(e=>e.props.class==='diagnosis-stub').length);assert.equal(ui.all(e=>e.type==='fieldset').length,0)}
 finally{ui.unmount()}
})
