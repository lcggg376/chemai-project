import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

// Regression: ISSUE-P002 — a stale preview could publish unreviewed new parameters.
// Found by /qa on 2026-11-08
// Report: .gstack/qa-reports/qa-report-localhost-practice-2026-11-08.md
test('editing assignment parameters in flight discards stale preview and requires a new confirmation',async()=>{
 let resolve,requested,published
 const ui=await mountPractice(async(path,options)=>{
  if(path==='/practice/contexts')return {teachers:[{teacher_id:2,name:'教师',knowledge_points:['化学式']}],students:[{student_id:1,class_id:1,name:'学生'}]}
  if(path==='/practice/assignments/preview'){requested=JSON.parse(options.body);return new Promise(done=>resolve=done)}
  if(path==='/practice/assignments'){published=JSON.parse(options.body);return {assignment_id:1}}
  if(path.startsWith('/practice/assignments?')||path.startsWith('/practice/sessions?'))return {items:[],total:0}
  throw Error(path)
 },'teacher','')
 try{
  const topic=ui.all(e=>e.type==='input'&&e.props.placeholder?.includes('例如'))[0]
  const count=ui.all(e=>e.type==='input'&&e.props.type==='number')[0]
  const recipient=ui.all(e=>e.type==='input'&&e.props.type==='checkbox'&&e.props.value===1)[0]
  topic.props['onUpdate:modelValue']('化学式')
  recipient.props['onUpdate:modelValue']([1])
  count.props['onUpdate:modelValue'](1);await ui.flush()
  const form=ui.all(e=>e.type==='form')[0]
  const pending=form.props.onSubmit({preventDefault(){}});await ui.flush()
  assert.equal(requested.target_count,1)
  count.props['onUpdate:modelValue'](5);await ui.flush()
  resolve({config:{...requested},students:[]});await pending;await ui.flush()
  assert.equal(ui.button('确认发布给'),undefined)
  assert.match(ui.text(ui.root),/布置参数已变化，请重新预览/)
  const fresh=form.props.onSubmit({preventDefault(){}});await ui.flush()
  assert.equal(requested.target_count,5)
  resolve({config:{...requested},students:[]});await fresh;await ui.flush()
  assert.match(ui.text(ui.root),/目标5题/)
  await ui.button('确认发布给').props.onClick();await ui.flush()
  assert.equal(published.target_count,5)
  assert.deepEqual(published.student_ids,[1])
 }finally{ui.unmount()}
})
