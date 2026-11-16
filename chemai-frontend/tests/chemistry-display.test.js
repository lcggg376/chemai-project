import test from 'node:test'
import assert from 'node:assert/strict'
import {mountWorkbench} from './workbench-harness.js'
import {mountVisual} from './visual-harness.js'
import {render} from '../src/formula.js'

test('generated fill-blank question, correct answer and analysis immediately render as formulas',async()=>{
 const chemical='$\\mathrm{Na_2CO_3}$',answer='$\\mathrm{CO_3^{2-}+H_2O} \\rightleftharpoons \\mathrm{HCO_3^-+OH^-}$'
 const ui=await mountWorkbench(async()=>({draft:{content:'向'+chemical+'溶液中滴加盐酸。',question_type:'fill_blank',answer,analysis:'水解反应为'+answer,options:null,difficulty:'medium',knowledge_points:['盐类水解']},draft_token:'chemistry-draft',audit_report:null}))
 try{
  const panel=ui.all(n=>n.props.class==='ai-panel')[0]
  ui.all(n=>n.type==='input',panel)[0].props['onUpdate:modelValue']('盐类水解')
  ui.all(n=>n.type==='select',panel)[0].props['onUpdate:modelValue']('fill_blank')
  await ui.all(n=>n.type==='form',panel)[0].props.onSubmit({preventDefault(){}});await ui.flush()
  assert.equal(ui.all(n=>n.type==='textarea').length,0)
  const formatted=ui.all(n=>n.props.innerHTML?.includes('katex'))
  assert.ok(formatted.length>=3,'stem, answer and analysis are all rendered')
  assert.ok(formatted.every(n=>!n.props.innerHTML.includes('math-fallback')))
  ui.button('修改题目').props.onClick();await ui.flush()
  assert.equal(ui.all(n=>n.type==='textarea').length,0,'populated fields stay readable until explicitly edited')
 }finally{ui.unmount()}
})

test('tool card hints, reasons and source snippets render chemistry safely',async()=>{
 const ui=await mountVisual('StudentToolCard',{card:{title:'提示',result:{next_hint:'考虑$H_2O$',error_location:'$Na^+$浓度',items:[{reason:'$CO_3^{2-}$水解'}],sources:{items:[{title:'材料',url:'https://example.org',snippet:'<img src=x onerror=alert(1)> $H_2O$'}]}}}})
 try{
  assert.ok(ui.all(n=>n.props.innerHTML?.includes('katex')).length>=4)
  assert.equal(ui.all(n=>n.type==='img').length,0)
  assert.ok(ui.all(n=>n.props.innerHTML?.includes('&lt;img')).length)
 }finally{ui.unmount()}
})

test('screenshot-style formulas render charges, units and equilibrium arrows',()=>{
 for(const text of ['$0.1\\mathrm{mol\\cdot L^{-1}}$','$\\mathrm{Na_2CO_3}$','$\\mathrm{CO_3^{2-}+H_2O}\\rightleftharpoons\\mathrm{HCO_3^-+OH^-}$']){
  const html=render(text);assert.match(html,/katex/);assert.doesNotMatch(html,/math-fallback/)
 }
})
