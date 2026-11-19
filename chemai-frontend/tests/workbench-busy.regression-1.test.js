import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountWorkbench} from './workbench-harness.js'

// Regression: ISSUE-002 — AI completion silently overwrote edits made in flight.
// Found by /qa on 2026-11-07
// Report: .gstack/qa-reports/qa-report-localhost-2026-11-07.md
test('draft controls stay locked until generation settles, then become editable',async()=>{
  let resolve
  const response=new Promise(done=>resolve=done)
  const ui=await mountWorkbench(()=>response)
  try{
    const panel=ui.all(e=>e.props.class==='ai-panel')[0]
    const input=ui.all(e=>e.type==='input',panel)[0]
    input.props['onUpdate:modelValue']('氧化还原反应')
    const form=ui.all(e=>e.type==='form',panel)[0]
    const pending=form.props.onSubmit({preventDefault(){},stopPropagation(){}})
    await ui.flush()
    assert.equal(ui.all(e=>e.type==='fieldset')[0].props.disabled,true)
    const fields=ui.all(e=>['input','textarea','select'].includes(e.type))
    for(const field of fields){
      let ancestor=field.parent
      while(ancestor&&ancestor.type!=='fieldset')ancestor=ancestor.parent
      assert.equal(ancestor?.props.disabled,true,'every editable field must inherit the request lock')
    }
    resolve({draft:{content:'AI草稿',question_type:'choice',options:['1','2','3','4'],answer:'A',analysis:'解析',difficulty:'medium',knowledge_points:['氧化还原反应']},draft_token:'test',audit_report:null})
    await pending;await ui.flush()
    assert.equal(ui.all(e=>e.type==='fieldset')[0].props.disabled,false)
    assert.equal(ui.all(e=>e.type==='textarea').length,0,'completed AI drafts open as rendered questions')
    ui.button('修改题目').props.onClick();await ui.flush()
    ui.button('编辑文字 / 公式').props.onClick();await ui.flush()
    assert.equal(ui.all(e=>e.type==='textarea')[0].props.value,'AI草稿')
  }finally{ui.unmount()}
})

test('failed generation unlocks controls and retains the previous draft',async()=>{
  let reject
  const ui=await mountWorkbench(()=>new Promise((resolve,fail)=>reject=fail))
  try{
    const panel=ui.all(e=>e.props.class==='ai-panel')[0]
    ui.all(e=>e.type==='input',panel)[0].props['onUpdate:modelValue']('离子反应')
    const pending=ui.all(e=>e.type==='form',panel)[0].props.onSubmit({preventDefault(){}})
    await ui.flush()
    assert.equal(ui.all(e=>e.type==='fieldset')[0].props.disabled,true)
    reject(new Error('暂时不可用'));await pending;await ui.flush()
    assert.equal(ui.all(e=>e.type==='fieldset')[0].props.disabled,false)
    assert.equal(ui.all(e=>e.type==='textarea').length,0,'an unsuccessful first generation keeps the empty editor collapsed')
    assert.equal(ui.all(e=>e.type==='input',panel)[0].props.value,'离子反应')
    assert.match(ui.text(ui.root),/暂时不可用/)
  }finally{ui.unmount()}
})
