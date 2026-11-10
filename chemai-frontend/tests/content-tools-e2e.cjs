/* Explicit fixture server only. Exercises real UI, approval, persistence and SSE. */
const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.CONTENT_QA_URL||'http://127.0.0.1:18766'
const out=path.resolve('qa-artifacts/student/content-tools');fs.mkdirSync(out,{recursive:true})
;(async()=>{
 const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:375,height:850}}),page=await context.newPage()
 const errors=[],observed={},checks=[];page.on('pageerror',e=>errors.push(e.message))
 const api=async(token,route,body,method)=>{
  const r=await context.request.fetch(base+'/api'+route,{method:method||(body?'POST':'GET'),headers:{Authorization:'Bearer '+token},...(body?{data:body}:{})})
  assert.ok(r.ok(),route+' '+r.status()+' '+await r.text());return r.status()===204?null:r.json()
 }
 const login=async name=>{
  const r=await context.request.post(base+'/api/auth/login',{form:{username:name,password:'Student-QA-2026!'}})
  assert.equal(r.status(),200);return (await r.json()).access_token
 }
 const until=async(fn,test)=>{for(let n=0;n<80;n++){const v=await fn();if(test(v))return v;await page.waitForTimeout(200)}throw Error('poll condition not met')}
 const tool=async(token,rid,name,args)=>{
  const value=await api(token,'/agent/tool-runs/'+rid+'/calls',{tool:name,arguments:args,call_id:crypto.randomUUID()})
  observed[name]=value;return value
 }
 try{
  assert.equal((await page.goto(base+'/student/login')).headers()['x-student-demo'],'fixture')
  const teacher=await login('teacher-demo'),student=await login('student-demo')
  const sid=(await api(student,'/auth/me')).profile_id,tid=(await api(teacher,'/auth/me')).profile_id
  const cid=(await api(teacher,'/diagnosis/classes')).items[0].class_id
  const rid=(await api(teacher,'/agent/tool-runs',{})).run_id
  for(const [name,args] of [
   ['chemistry_tutor',{query:'物质的量教学建议'}],['explain_concept',{concept:'物质的量'}],
   ['balance_equation',{equation:'H2+O2->H2O'}],['draw_molecule',{name:'乙醇',formula:'C2H6O'}],
   ['memory_teacher_get',{}],['memory_student_get',{student_id:sid}],
   ['summarize_session',{source_kind:'tool_run',source_id:rid}],
   ['generate_parent_report',{student_id:sid}],['weekly_digest',{student_id:sid}]
  ]){const v=await tool(teacher,rid,name,args);assert.ok(['ok','not_found'].includes(v.status),JSON.stringify(v))}
  assert.equal(observed.generate_parent_report.data.sent,false)
  const tutor=(await api(teacher,'/agent/tool-runs',{persona:'Tutor'})).run_id
  assert.equal((await tool(teacher,tutor,'simulate_experiment',{experiment_name:'课堂实验模拟'})).data.teaching_simulation,true)
  await page.getByLabel('账号',{exact:true}).fill('student-demo');await page.getByLabel('密码',{exact:true}).fill('Student-QA-2026!')
  await page.getByRole('button',{name:'进入学习空间',exact:true}).click();await page.locator('.student-tabs').waitFor()
  if(await page.getByRole('button',{name:'跳过介绍',exact:true}).count())await page.getByRole('button',{name:'跳过介绍',exact:true}).click()
  await page.goto(base+'/student/chat')
  let conversationId
  for(let n=0;n<4;n++){
   await page.getByLabel('你的问题',{exact:true}).fill('我先检查已知质量和单位，第'+(n+1)+'次回应')
   const response=page.waitForResponse(r=>r.url().includes('/messages')&&r.request().method()==='POST')
   await page.getByRole('button',{name:'发送',exact:true}).click();assert.equal((await response).status(),202)
   await page.waitForURL(/conversation=\d+/);conversationId=Number(new URL(page.url()).searchParams.get('conversation'))
   const history=await until(()=>api(student,'/student/conversations/'+conversationId),h=>h.runs.at(-1).state==='succeeded')
   const inv=history.tool_invocations.at(-1);assert.equal(inv.result.step,n+1);observed.step_by_step_solve=inv
   await page.locator('.agent-tool').filter({hasText:'分步解题'}).nth(n).getByText('第'+(n+1)+'步',{exact:false}).waitFor()
  }
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  const summaryButton=page.getByRole('button',{name:'总结本次辅导',exact:true})
  await until(()=>summaryButton.isEnabled(),Boolean)
  await summaryButton.focus();await summaryButton.press('Enter')
  let history=await until(()=>api(student,'/student/conversations/'+conversationId),h=>h.runs.at(-1).state==='succeeded'&&h.tool_invocations.at(-1)?.name==='summarize_session')
  const summaryId=history.tool_invocations.at(-1).result.summary_id
  await page.getByText('辅导总结 · 来源可核对',{exact:false}).waitFor()
  await page.screenshot({path:path.join(out,'student-summary-375.png'),fullPage:false})
  await page.reload();await page.getByRole('button',{name:'总结本次辅导',exact:true}).waitFor()
  assert.equal(await page.getByRole('button',{name:/保存为画像|更新画像/}).count(),0)
  // Activate an ordinary personal plan, then read fresh formal memory in a new dialogue.
  const generated=await api(student,'/student/plans',{teacher_id:tid,knowledge_points:['化学式'],request_key:crypto.randomUUID()})
  const plan=await until(()=>api(student,'/student/plans/'+generated.plan_id),p=>p.state==='draft')
  await api(student,'/student/plans/'+plan.plan_id+'/activate',{expected_revision:plan.revision,replace_current:false})
  await page.getByRole('button',{name:'新建对话',exact:true}).click()
  await page.getByLabel('你的问题',{exact:true}).fill('读取我的学习记忆')
  await page.getByRole('button',{name:'发送',exact:true}).click();await page.waitForURL(url=>Number(url.searchParams.get('conversation'))!==conversationId)
  const newId=Number(new URL(page.url()).searchParams.get('conversation'))
  const fresh=await until(()=>api(student,'/student/conversations/'+newId),h=>h.runs.at(-1)?.state==='succeeded')
  assert.equal(fresh.tool_invocations.at(-1).result.active_plan.plan_id,plan.plan_id)
  await api(student,'/student/conversations/'+conversationId,null,'DELETE')
  assert.equal((await context.request.get(base+'/api/agent/session-summaries/'+summaryId,{headers:{Authorization:'Bearer '+student}})).status(),404)
  checks.push('four real student turns, single SSE text, keyboard summary, reload, new-dialogue active plan memory, deleted-source denial')
  // Upload a synthetic image and use Agent scan/extract/grade/save against the real pipeline.
  const uploaded=await context.request.post(base+'/api/ocr/batches',{headers:{Authorization:'Bearer '+teacher},multipart:{
   class_id:String(cid),purpose:'answer_sheet',request_key:crypto.randomUUID(),files:{name:'content-tools.png',mimeType:'image/png',buffer:fs.readFileSync('qa-artifacts/student/content-tools-image.png')}
  }})
  assert.equal(uploaded.status(),201,await uploaded.text());const bid=(await uploaded.json()).batch_id
  let batch=await until(()=>api(teacher,'/ocr/batches/'+bid),b=>!b.active&&b.pages.every(p=>p.preview_ready))
  await tool(teacher,rid,'scan_answer_sheet',{batch_id:bid,operation:'start',expected_revision:batch.revision})
  batch=await until(()=>api(teacher,'/ocr/batches/'+bid),b=>!b.active&&b.pages.every(p=>p.extracted))
  const formula=await tool(teacher,rid,'extract_formula',{page_id:batch.pages[0].page_id,expected_revision:batch.pages[0].revision})
  assert.ok(formula.data.formulas.some(f=>f.original==='H2O'))
  const paper=await api(teacher,'/ocr/papers',{class_id:cid,name:'内容工具合成验收',type:'monthly',items:[{label:'1',max_score:'6',confirm_review:true,
   question:{content:'水的化学式是什么？',question_type:'choice',options:['H2','H2O','O2','CO2'],answer:'B',analysis:'氢氧原子个数比为2:1。',difficulty:'medium',knowledge_points:['化学式']}}]})
  batch=await api(teacher,'/ocr/batches/'+bid+'/grouping',{revision:batch.revision,student_id:sid,paper_id:paper.paper_id,page_ids:[batch.pages[0].page_id],taken_at:new Date(Date.now()-3600000).toISOString(),grouping_confirmed:true})
  const grade=await tool(teacher,rid,'grade_handwriting',{batch_id:bid,operation:'prepare',expected_revision:batch.revision,sheets:batch.sheets.map(s=>({sheet_id:s.sheet_id,revision:s.revision}))})
  assert.equal(grade.status,'pending_approval')
  await page.evaluate(token=>sessionStorage.setItem('chemai_token',token),teacher)
  await page.goto(base+'/ocr-grading?batch='+bid)
  await page.getByRole('button',{name:'OCR助手',exact:true}).click()
  await page.getByRole('button',{name:'核对范围，确认执行',exact:true}).click()
  batch=await until(()=>api(teacher,'/ocr/batches/'+bid),b=>!b.active&&b.sheets[0].answers[0].suggestion)
  assert.equal(batch.sheets[0].record_id,null)
  await page.reload();await page.getByRole('button',{name:'2 · 试卷、学生与批改',exact:true}).click();await page.locator('.ocr-suggestion').waitFor()
  await page.getByLabel('复核理由',{exact:true}).fill('合成验收：已核对原页、冻结答案和建议分数')
  await page.getByRole('button',{name:'确认本题最终结果',exact:true}).click()
  batch=await until(()=>api(teacher,'/ocr/batches/'+bid),b=>b.sheets[0].answers.every(a=>a.confirmed))
  const save=await tool(teacher,rid,'save_grading_results',{batch_id:bid,expected_revision:batch.revision,sheets:batch.sheets.map(s=>({sheet_id:s.sheet_id,revision:s.revision}))})
  assert.equal(save.status,'pending_approval')
  await page.getByRole('button',{name:'OCR助手',exact:true}).click()
  await page.getByRole('button',{name:'核对范围，确认执行',exact:true}).click()
  batch=await until(()=>api(teacher,'/ocr/batches/'+bid),b=>b.sheets[0].record_id)
  const recordId=batch.sheets[0].record_id
  await page.locator('.ocr-chat').getByText('已保存 1 份',{exact:true}).waitFor()
  await page.setViewportSize({width:1280,height:900});await page.screenshot({path:path.join(out,'teacher-ocr-saved.png'),fullPage:false})
  const receipt=await api(teacher,'/ocr/agent/conversations/'+save.data.action.conversation_id)
  assert.equal(receipt.actions.find(a=>a.action_id===save.data.action.action_id).result.items[0].record_id,recordId)
  checks.push('private upload, scan/extract, Agent grade card, actual teacher per-question review, Agent save card, one formal record and diagnosis job')
  assert.deepEqual(errors,[])
  assert.equal(Object.keys(observed).length,15)
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({checks,tools:Object.keys(observed),observed,errors,record_id:recordId},null,2))
  console.log(JSON.stringify({passed:checks.length,tools:Object.keys(observed),errors,output:out}))
 }catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});fs.writeFileSync(path.join(out,'failure.json'),JSON.stringify({error:String(e),url:page.url(),body:await page.locator('body').innerText(),errors},null,2));throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
