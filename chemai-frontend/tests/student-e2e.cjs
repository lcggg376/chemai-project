// Synthetic scripts/student_demo.py server only. No production or business data.
const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const base=process.env.STUDENT_QA_URL||'http://127.0.0.1:8021'
const output=path.resolve('qa-artifacts/student/browser');fs.mkdirSync(output,{recursive:true})
;(async()=>{
 const browser=await chromium.launch({headless:true})
 const context=await browser.newContext({viewport:{width:1280,height:900}})
 const page=await context.newPage(),errors=[],log=[]
 page.on('pageerror',e=>errors.push(e.message))
 const button=(name,p=page)=>p.getByRole('button',{name,exact:true})
 async function login(p,name){await p.getByLabel('账号',{exact:true}).fill(name);await p.getByLabel('密码',{exact:true}).fill('Student-QA-2026!');await p.getByRole('button',{name:'进入学习空间'}).click()}
 async function api(endpoint,body,method){return page.evaluate(async({endpoint,body,method})=>{const response=await fetch('/api'+endpoint,{method:method||(body?'POST':'GET'),headers:{Authorization:'Bearer '+sessionStorage.getItem('chemai_token'),'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});const text=await response.text();if(!response.ok)throw Error(response.status+' '+text);return text?JSON.parse(text):null},{endpoint,body,method})}
 try{
  const response=await page.goto(base+'/student/login');assert.equal(response.headers()['x-student-demo'],'fixture')
  await login(page,'student-demo');await page.getByText('最近考试').first().waitFor()
  if(await button('跳过介绍').count())await button('跳过介绍').click()
  await page.screenshot({path:path.join(output,'home-desktop.png'),fullPage:true});log.push('student login and home')
  for(const url of ['/student/exams','/student/report?range=all','/student/settings','/student/wrong','/student/review?from=me','/student/practice']){
   await page.goto(base+url);await page.locator('.student-tabs').waitFor();await page.waitForTimeout(350)
   assert.ok(!(await page.locator('body').innerText()).includes('出题工作台'))
   await page.reload();await page.locator('.student-tabs').waitFor();log.push('refresh '+url)
  }
  await page.goto(base+'/student/exams');await button('下一页').click();await page.waitForURL(/page=2/);await page.locator('.student-link').first().click();await page.reload();await page.locator('.student-card details').first().waitFor();await button('返回考试列表').click();await page.waitForURL(/page=2/);await page.locator('.student-link').first().click();await page.locator('.student-card details').first().waitFor();await page.locator('summary').first().click();await page.screenshot({path:path.join(output,'exam-detail.png'),fullPage:true});log.push('frozen exam detail and analysis')
  await page.goto(base+'/student/chat');await page.getByRole('button',{name:'如何计算物质的量？',exact:true}).click();await button('发送').click();await page.getByText('本轮已完成',{exact:true}).waitFor();assert.ok((await page.locator('.chat-bubble.assistant').last().innerText()).includes('已知条件'))
  await page.reload();await page.getByText('本轮已完成',{exact:true}).waitFor();assert.equal(await page.locator('.chat-bubble.assistant').count(),1);log.push('SSE replay after refresh')
  await page.getByLabel('上传题目照片').setInputFiles(path.resolve(process.env.STUDENT_QA_ASSETS||'qa-artifacts/student/browser-v2.assets','question.png'))
  await button('我已核对，确认文字').waitFor();await page.getByLabel('照片文字').fill('H2O');await button('我已核对，确认文字').click();await button('文字已确认').waitFor();log.push('photo explicit correction and confirmation')
  await button('移除本次附件').click()
  await page.getByLabel('你的问题').fill('解释离子方程式');await button('发送').click();await button('停止回答').waitFor();await button('停止回答').click();await page.getByText(/回答已停止/).first().waitFor();log.push('stop retains unfinished answer')
  await page.goto(base+'/student/report?view=plan&range=all');await page.getByRole('button',{name:'生成七日计划',exact:true}).click();await page.getByRole('button',{name:'确认启用此个人计划',exact:true}).first().click();await page.getByRole('button',{name:'开始这一步',exact:true}).first().click();await page.waitForURL(/student\/practice\/sessions/);await page.locator('.practice-card').first().waitFor();log.push('plan starts real practice session')
  await page.screenshot({path:path.join(output,'plan-practice.png'),fullPage:true})
  await page.goto(base+'/student/settings');await button('生成一次性邀请码').click();const code=await page.locator('input[readonly]').inputValue();assert.equal(code.length,6)
  const parentContext=await browser.newContext({viewport:{width:430,height:900}}),parent=await parentContext.newPage();parent.on('pageerror',e=>errors.push(e.message));await parent.goto(base+'/family/connect');await login(parent,'parent-demo');await parent.getByLabel('学生分享的邀请码').fill(code);await button('确认绑定',parent).click();await button('查看学习摘要',parent).first().click();await parent.getByText('正式学习摘要').waitFor();log.push('parent authenticated redemption and summary')
  page.on('dialog',dialog=>dialog.accept());await page.reload();await button('解除授权').first().click();await page.getByText('已解除授权，历史记录保留').waitFor();await button('查看学习摘要',parent).first().click();await parent.getByRole('alert').waitFor();log.push('revocation removes parent access')
  for(const width of [375,430,900,1280]){
   await page.setViewportSize({width,height:900});for(const url of ['/student/home','/student/practice','/student/wrong','/student/report?range=all','/student/settings','/student/chat']){await page.goto(base+url);await page.locator('.student-tabs').waitFor();await page.waitForTimeout(150);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),width+' overflow '+url)}
   await page.screenshot({path:path.join(output,'chat-'+width+'.png'),fullPage:true})
  }log.push('375/430/900/1280 responsive six routes')
  const old=await context.newPage();await old.goto(base+'/student/home');await old.evaluate(t=>sessionStorage.setItem('chemai_token',t),await page.evaluate(()=>sessionStorage.getItem('chemai_token')));await old.reload();await old.locator('.student-tabs').waitFor()
  await page.goto(base+'/student/settings');await page.getByLabel('当前密码').fill('Student-QA-2026!');await page.getByLabel('新密码',{exact:true}).fill('Changed-QA-2026!');await page.getByLabel('确认新密码').fill('Changed-QA-2026!');await button('修改密码并重新登录').click();await page.getByLabel('账号',{exact:true}).waitFor();await old.reload();await old.getByLabel('账号',{exact:true}).waitFor();log.push('password revokes other window token')
  assert.deepEqual(errors,[]);fs.writeFileSync(path.join(output,'results.json'),JSON.stringify({log,errors},null,2));console.log(JSON.stringify({log,errors}));await parentContext.close()
 }catch(e){await page.screenshot({path:path.join(output,'failure.png'),fullPage:true});fs.writeFileSync(path.join(output,'failure.txt'),String(e)+'\n'+await page.locator('body').innerText());throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
