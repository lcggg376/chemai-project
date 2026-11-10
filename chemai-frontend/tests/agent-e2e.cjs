const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.AGENT_QA_URL||'http://127.0.0.1:18763',out=path.resolve('qa-artifacts/student/agent-react')
fs.mkdirSync(out,{recursive:true})
;(async()=>{
 const browser=await chromium.launch({headless:true}),ctx=await browser.newContext({viewport:{width:375,height:850}}),page=await ctx.newPage()
 const errors=[],log=[],sent=[];page.on('pageerror',e=>errors.push(e.message))
 page.on('request',r=>{if(r.method()==='POST'&&r.url().match(/conversations\/\d+\/messages$/))sent.push(r.postDataJSON())})
 const btn=(name)=>page.getByRole('button',{name,exact:true})
 const api=(endpoint,body,method)=>page.evaluate(async({endpoint,body,method})=>{const r=await fetch('/api'+endpoint,{method:method||(body?'POST':'GET'),headers:{Authorization:'Bearer '+sessionStorage.getItem('chemai_token'),'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});if(!r.ok)throw Error(r.status+' '+await r.text());return r.status===204?null:r.json()},{endpoint,body,method})
 async function ready(s){for(let n=0;n<30;n++){s=await api('/practice/sessions/'+s.session_id);if(s.items.length)return s;for(const j of s.jobs.filter(j=>j.state==='awaiting_review'&&j.kind==='generate')){const r=await ctx.request.post(base+'/api/practice/jobs/'+j.job_id+'/approve',{headers:{Authorization:'Bearer '+teacher},data:{confirm:true,reason:'合成Agent验收，教师核对题干答案解析'}});assert.equal(r.status(),200)}await page.waitForTimeout(350)}throw Error('no question')}
 let teacher
 try{
  const response=await page.goto(base+'/student/login');assert.equal(response.headers()['x-student-demo'],'fixture')
  await page.getByLabel('账号',{exact:true}).fill('student-demo');await page.getByLabel('密码',{exact:true}).fill('Student-QA-2026!');await btn('进入学习空间').click();await page.locator('.student-tabs').waitFor();if(await btn('跳过介绍').count())await btn('跳过介绍').click()
  teacher=(await (await ctx.request.post(base+'/api/auth/login',{form:{username:'teacher-demo',password:'Student-QA-2026!'}})).json()).access_token
  const contexts=await api('/practice/contexts')
  const adaptive=await ready(await api('/practice/sessions',{teacher_id:contexts.teachers[0].teacher_id,knowledge_points:['化学式'],question_types:['choice'],target_count:1,request_key:crypto.randomUUID()}))
  const due=(await api('/review/due')).items
  const review=await ready(await api('/review/plans/'+due[0].plan_id+'/start',{expected_revision:due[0].revision,request_key:crypto.randomUUID()}))
  const wrong=(await api('/wrong-questions')).items.find(r=>r.wrong_id!==due[0].wrong_id)
  const training=await ready(await api('/wrong-questions/'+wrong.wrong_id+'/training',{expected_revision:wrong.revision,request_key:crypto.randomUUID()}))
  let cid
  for(const [mode,s,url] of [['adaptive',adaptive,'/student/practice/sessions/'+adaptive.session_id],['review',review,'/student/review?session='+review.session_id],['reinforcement',training,'/student/wrong/training/'+training.session_id]]){
   await page.goto(base+url);await btn('问问助教').waitFor()
   const radios=page.locator('input[type=radio]');if(await radios.count())await radios.first().check();else await page.getByLabel('答案',{exact:true}).fill('我的草稿')
   await btn('问问助教').click();const dialog=page.getByRole('dialog',{name:'当前题目助教'});await dialog.waitFor()
   await dialog.getByLabel('你的问题').fill('看看我的薄弱点，再推荐练习。');await dialog.getByRole('button',{name:'发送',exact:true}).click()
   await dialog.getByText('本轮已完成',{exact:true}).waitFor({timeout:25000})
   assert.equal(sent.at(-1).learning_context.mode,mode)
   assert.ok(await dialog.locator('.agent-tool').count()>=2)
   const all=(await api('/student/conversations')).items;cid=all[0].conversation_id
   const history=await api('/student/conversations/'+cid);assert.equal(history.messages.length,2);assert.equal(history.tool_invocations.length,2)
   assert.ok(!history.messages[1].text.includes('PRIVATE'))
   if(mode==='review')await page.screenshot({path:path.join(out,'review-tutor-mobile.png'),fullPage:true})
   if(mode==='adaptive'){
    await dialog.getByLabel('你的问题').fill('检查我的答案步骤，不要写成绩。');await dialog.getByRole('button',{name:'发送',exact:true}).click()
    await dialog.getByText('学习反馈 · 不计入正式成绩',{exact:true}).waitFor();await dialog.getByText('本轮已完成',{exact:true}).waitFor()
    assert.equal((await api('/practice/sessions/'+s.session_id)).submitted_count,0);log.push('answer feedback is informal, no formal submission')
   }
   await dialog.getByRole('button',{name:'返回答题',exact:true}).click();assert.equal(await dialog.count(),0)
   const restored=await api('/practice/sessions/'+s.session_id);assert.equal(restored.submitted_count,0);assert.ok(restored.items[0].response.answer)
   log.push(mode+' context and draft restored, no submission')
  }
  await page.goto(base+'/student/chat?conversation='+cid);await page.locator('.agent-tool').first().waitFor();assert.equal(await page.locator('.agent-tool').count(),2)
  const text=await page.locator('.chat-bubble.assistant').innerText();assert.equal(text.split('题目里有哪些已知条件').length,2)
  await page.reload();await page.locator('.agent-tool').first().waitFor();assert.equal(await page.locator('.agent-tool').count(),2);log.push('refresh restores text and tools once')
  await page.evaluate(()=>sessionStorage.removeItem('chemai_token'));await page.goto(base+'/student/login')
  await page.getByLabel('账号',{exact:true}).fill('student-demo');await page.getByLabel('密码',{exact:true}).fill('Student-QA-2026!');await btn('进入学习空间').click();await page.locator('.student-tabs').waitFor()
  await page.goto(base+'/student/chat?conversation='+cid);await page.locator('.agent-tool').first().waitFor();assert.equal(await page.locator('.agent-tool').count(),2);log.push('new login restores private conversation')
  await page.setViewportSize({width:1280,height:900});await page.screenshot({path:path.join(out,'history-desktop.png'),fullPage:true})
  // Real backend run, intentionally truncated browser transport; reconnect must not resend.
  await page.getByLabel('你的问题').fill('再看看学习建议。')
  await page.route('**/api/student/chat-runs/*/events?*',r=>r.fulfill({status:200,contentType:'text/event-stream',body:'event: phase\ndata: {"message":"正在处理"}\n\n'}))
  await btn('发送').click();await btn('重新连接').waitFor();await page.unroute('**/api/student/chat-runs/*/events?*');await btn('重新连接').click();await page.getByText('本轮已完成',{exact:true}).waitFor()
  assert.equal((await api('/student/conversations/'+cid)).messages.length,4);log.push('disconnect reconnects same run')
  await page.getByLabel('你的问题').fill('再来一轮。');await btn('发送').click();await btn('停止回答').click();await page.getByText('回答已停止，已有文字保留为未完成',{exact:true}).waitFor();log.push('stop preserves incomplete state')
  assert.deepEqual(errors,[])
  fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({log,errors,conversations:cid},null,2));console.log(JSON.stringify({log,errors}))
 }catch(e){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true});fs.writeFileSync(path.join(out,'failure.txt'),String(e)+'\n'+page.url()+'\n'+await page.locator('body').innerText());throw e}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
