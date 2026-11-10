/* Explicit synthetic launcher only; no real provider or normal business database. */
const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.MANAGEMENT_QA_URL||'http://127.0.0.1:18764'
const out=path.resolve('qa-artifacts/student/management-tools');fs.mkdirSync(out,{recursive:true})
;(async()=>{
 const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:375,height:850}}),page=await context.newPage()
 const errors=[],log=[],observed={};page.on('pageerror',e=>errors.push(e.message))
 const api=async(token,route,body,method)=>{
  const r=await context.request.fetch(base+'/api'+route,{method:method||(body?'POST':'GET'),headers:{Authorization:'Bearer '+token},...(body?{data:body}:{})})
  assert.ok(r.ok(),route+' '+r.status()+' '+await r.text());return r.status()===204?null:r.json()
 }
 const login=async name=>{
  const r=await context.request.post(base+'/api/auth/login',{form:{username:name,password:'Student-QA-2026!'}})
  assert.equal(r.status(),200);return (await r.json()).access_token
 }
 try{
  const first=await page.goto(base+'/student/login');assert.equal(first.headers()['x-student-demo'],'fixture')
  const teacher=await login('teacher-demo'),student=await login('student-demo')
  const sid=(await api(student,'/auth/me')).profile_id
  const cid=(await api(teacher,'/diagnosis/classes')).items[0].class_id
  // Establish an active personal plan before receiving a teacher plan.
  const personal=await api(student,'/student/plans',{teacher_id:(await api(teacher,'/auth/me')).profile_id,
    knowledge_points:['化学式'],request_key:crypto.randomUUID()})
  let current
  for(let n=0;n<40;n++){current=await api(student,'/student/plans/'+personal.plan_id);if(current.state==='draft')break;await page.waitForTimeout(250)}
  assert.equal(current.state,'draft')
  await api(student,'/student/plans/'+personal.plan_id+'/activate',{expected_revision:current.revision,replace_current:false})
  const rid=(await api(teacher,'/agent/tool-runs',{})).run_id
  const tool=async(name,args)=>{
   const result=await api(teacher,'/agent/tool-runs/'+rid+'/calls',{call_id:crypto.randomUUID(),tool:name,arguments:args})
   observed[name]=result;return result
  }
  assert.equal((await tool('show_students',{})).data.mode,'classes')
  assert.equal((await tool('diagnose_barrier',{class_id:cid})).data.mode,'class')
  assert.equal((await tool('show_diagnosis',{student_id:sid})).data.component,'diagnosis_panel')
  const weekly=await tool('weekly_report',{student_id:sid});assert.ok(['ok','not_found'].includes(weekly.status))
  const practice=await tool('assign_adaptive_practice',{class_id:cid,knowledge_points:['化学式'],question_count:2})
  assert.equal(practice.status,'pending_approval')
  const published=await api(teacher,'/agent/tool-actions/'+practice.data.action_id+'/confirm',{approve:true})
  assert.equal(published.receipt.recipient_count,practice.data.recipient_count)
  assert.equal(published.receipt.questions_generated,false)
  const generated=await tool('generate_learning_plan',{student_id:sid,knowledge_points:['化学式']})
  assert.equal(generated.status,'ok')
  const edited=await api(teacher,'/agent/plan-drafts/'+generated.data.plan_draft_id,
    {expected_revision:generated.data.revision,plan_data:{...generated.data.plan_data,title:'教师核对 · 七日巩固计划'}},'PUT')
  const sent=await tool('send_learning_plan',{student_id:sid,plan_draft_id:edited.plan_draft_id,expected_revision:edited.revision})
  assert.equal(sent.status,'ok');assert.equal(sent.data.state,'draft')
  const pid=sent.data.plan_id
  assert.equal((await api(student,'/student/plans/'+personal.plan_id)).state,'active')
  assert.equal((await api(student,'/student/plans/'+pid)).state,'draft')
  await page.getByLabel('账号',{exact:true}).fill('student-demo');await page.getByLabel('密码',{exact:true}).fill('Student-QA-2026!')
  await page.getByRole('button',{name:'进入学习空间',exact:true}).click();await page.locator('.student-tabs').waitFor()
  if(await page.getByRole('button',{name:'跳过介绍',exact:true}).count())await page.getByRole('button',{name:'跳过介绍',exact:true}).click()
  await page.goto(base+'/student/messages')
  for(let n=0;n<30;n++){
   if(await page.locator('.notification-row').filter({hasText:'老师发来了新的学习计划'}).count())break
   await page.getByRole('button',{name:'刷新',exact:true}).click();await page.waitForTimeout(300)
  }
  await page.locator('.notification-row').filter({hasText:'老师发来了新的学习计划'}).click()
  await page.getByRole('heading',{name:'老师发来了新的学习计划',exact:true}).waitFor()
  await page.getByRole('button',{name:'查看学习计划',exact:true}).click()
  await page.waitForURL(new RegExp('view=plan.*plan_id='+pid))
  const card=page.locator('#student-plan-'+pid)
  await card.getByText('教师推送 · 待你启用',{exact:true}).waitFor()
  assert.equal((await api(student,'/student/plans/'+pid)).state,'draft')
  await page.screenshot({path:path.join(out,'student-pending-375.png'),fullPage:true})
  await page.reload();await card.getByRole('button',{name:'确认启用老师的计划',exact:true}).waitFor()
  // Student inbox currently restores its list, unlike the parent's URL-bound detail.
  await page.goBack();await page.locator('.notification-row').filter({hasText:'老师发来了新的学习计划'}).waitFor()
  await page.goForward();await card.getByRole('button',{name:'确认启用老师的计划',exact:true}).waitFor()
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth))
  page.once('dialog',d=>d.dismiss())
  const activation=card.getByRole('button',{name:'确认启用老师的计划',exact:true})
  await activation.focus();await activation.press('Enter')
  assert.equal((await api(student,'/student/plans/'+pid)).state,'draft')
  assert.equal((await api(student,'/student/plans/'+personal.plan_id)).state,'active')
  page.once('dialog',d=>d.accept())
  await card.getByRole('button',{name:'确认启用老师的计划',exact:true}).click()
  await card.getByText('正在执行',{exact:true}).waitFor()
  assert.equal((await api(student,'/student/plans/'+personal.plan_id)).state,'archived')
  await page.setViewportSize({width:1280,height:900})
  await page.screenshot({path:path.join(out,'student-active-desktop.png'),fullPage:true})
  await card.getByRole('button',{name:'开始这一步',exact:true}).first().click()
  await page.waitForURL(/student\/practice\/sessions\/\d+/)
  const sessionId=Number(new URL(page.url()).pathname.split('/').at(-1))
  for(let n=0;n<40;n++){
   if(await page.getByRole('button',{name:'提交本题',exact:true}).isVisible())break
   const current=await api(student,'/practice/sessions/'+sessionId)
   for(const job of current.jobs.filter(j=>j.kind==='generate'&&j.state==='awaiting_review')){
    await api(teacher,'/practice/jobs/'+job.job_id+'/approve',{confirm:true,reason:'合成验收：教师已核对题干、答案与解析'})
   }
   await page.getByRole('button',{name:'刷新',exact:true}).click();await page.waitForTimeout(300)
  }
  await page.getByRole('button',{name:'提交本题',exact:true}).waitFor()
  assert.ok(await page.locator('.practice-option').count())
  await page.locator('input[type=radio][value=B]').check()
  await page.getByRole('button',{name:'提交本题',exact:true}).click()
  for(let n=0;n<30;n++){
   if((await api(student,'/student/plans/'+pid)).tasks.d1.confirmed_count===1)break
   await page.waitForTimeout(200)
  }
  assert.equal((await api(student,'/student/plans/'+pid)).tasks.d1.confirmed_count,1)
  // A different role must not retain the former student's plan in the page.
  await page.evaluate(token=>sessionStorage.setItem('chemai_token',token),teacher)
  await page.goto(base+'/student/report?view=plan&plan_id='+pid)
  await page.getByText('当前账号不属于学生角色，请使用对应入口。',{exact:true}).waitFor()
  assert.equal(await page.locator('#student-plan-'+pid).count(),0)
  log.push('seven tools, scoped diagnosis/list/report, approved assignment, edited versioned plan, durable student notification, pending activation, reload/Back/Forward, replace cancel/confirm, real task entry')
  assert.deepEqual(errors,[])
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({log,observed,errors,plan_id:pid,personal_plan_id:personal.plan_id},null,2))
  console.log(JSON.stringify({passed:log.length,tools:Object.keys(observed),errors,output:out}))
 }catch(error){
  await page.screenshot({path:path.join(out,'failure.png'),fullPage:true})
  fs.writeFileSync(path.join(out,'failure.json'),JSON.stringify({url:page.url(),body:await page.locator('body').innerText(),errors,error:String(error)},null,2))
  throw error
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
