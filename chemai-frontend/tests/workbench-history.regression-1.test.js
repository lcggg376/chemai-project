import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountWorkbench} from './workbench-harness.js'

// Regression: ISSUE-001 — popstate pushed a new entry and destroyed Forward.
// Found by /qa on 2026-11-07
// Report: .gstack/qa-reports/qa-report-localhost-2026-11-07.md
test('Back and Forward restore both routes without changing the history length',async()=>{
  const ui=await mountWorkbench()
  try{
    ui.button('题库管理').props.onClick();await ui.flush()
    assert.equal(ui.location.pathname,'/exam-banks')
    assert.equal(ui.history.length,2)
    ui.history.go(-1);await ui.flush()
    assert.equal(ui.location.pathname,'/workbench')
    assert.ok(ui.all(e=>e.type==='fieldset').length)
    assert.equal(ui.history.length,2)
    ui.history.go(1);await ui.flush()
    assert.equal(ui.location.pathname,'/exam-banks')
    assert.ok(ui.all(e=>e.props.class==='bank-stub').length)
    assert.equal(ui.history.length,2)
  }finally{ui.unmount()}
})

test('history tab is restored independently from the authoring tab at the same URL',async()=>{
  const ui=await mountWorkbench(async()=>({items:[],total:0}),'/exam-banks')
  try{
    ui.button('出题历史').props.onClick();await ui.flush()
    assert.equal(ui.location.pathname,'/workbench')
    assert.equal(ui.history.state.tab,'history')
    ui.button('出题工作台').props.onClick();await ui.flush()
    assert.equal(ui.history.length,3)
    ui.history.go(-1);await ui.flush()
    assert.equal(ui.history.state.tab,'history')
    assert.ok(ui.all(e=>e.props.class==='library-card').length,'history list is restored')
    assert.equal(ui.all(e=>e.type==='fieldset').length,0)
    ui.history.go(-1);await ui.flush()
    assert.equal(ui.location.pathname,'/exam-banks')
    ui.history.go(1);await ui.flush()
    assert.ok(ui.all(e=>e.props.class==='library-card').length,'history list is restored')
    ui.history.go(1);await ui.flush()
    assert.ok(ui.all(e=>e.type==='fieldset').length)
    assert.equal(ui.history.length,3)
  }finally{ui.unmount()}
})
