const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.STUDENT_QA_URL||'http://127.0.0.1:8022',output=path.resolve('qa-artifacts/student/journeys')
fs.mkdirSync(output,{recursive:true})
;(async()=>{
 const browser=await chromium.launch({headless:true}),context=await browser.newContext({viewport:{width:430,height:930}})
 const page=await context.newPage(),errors=[],log=[];page.on('pageerror',e=>errors.push(e.message))
 let tp
 const button=(name,p=page)=>p.getByRole('button',{name,exact:true})
 const api=(endpoint,body,method)=>page.evaluate(async({endpoint,body,method})=>{const r=await fetch('/api'+endpoint,{method:method||(body?'POST':'GET'),headers:{Authorization:'Bearer '+sessionStorage.getItem('chemai_token'),'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});if(!r.ok)throw Error(r.status+' '+await r.text());return r.status===204?null:r.json()},{endpoint,body,method})
 async function teacherList(){
  await tp.goto(base+'/practice/manage')
  await tp.locator('.practice[aria-busy="false"]').waitFor()
  if(await button('← 练习列表',tp).isVisible()){
   await button('← 练习列表',tp).click()
   await tp.locator('.practice[aria-busy="false"]').waitFor()
  }
 }
 async function ready(){
  for(let attempt=0;attempt<8;attempt++){
   if(await button('提交本题').isVisible())return
   const match=new URL(page.url()).pathname.match(/(?:sessions|training)\/(\d+)/),sid=match?Number(match[1]):Number(new URL(page.url()).searchParams.get('session'))
   if(sid){const current=await api('/practice/sessions/'+sid);if(current.jobs.some(j=>j.kind==='generate'&&j.state==='awaiting_review')){
    await teacherList();const row=tp.locator('.practice-list-row').filter({hasText:new RegExp('#'+sid+' \u00b7')});await row.getByRole('button',{name:'查看 / 复核',exact:true}).click()
    for(let n=0;n<3;n++){const approve=button('确认已复核题干、答案和解析并交付',tp);if(!await approve.count())break;await tp.getByLabel('人工核对说明').first().fill('合成验收：已核对题干答案解析');await approve.first().click();await tp.waitForTimeout(250)}
   }}
   await button('刷新').click();await page.waitForTimeout(1800)
  }
  await button('提交本题').waitFor({timeout:1000})
 }
 async function answer(value){const radios=page.locator('input[type=radio]');if(await radios.count())await page.locator('input[type=radio][value='+value+']').check();else await page.getByLabel('答案',{exact:true}).fill(value);await button('提交本题').click()}
 try{
  const res=await page.goto(base+'/student/login');assert.equal(res.headers()['x-student-demo'],'fixture')
  await page.getByLabel('账号',{exact:true}).fill('student-demo');await page.getByLabel('密码',{exact:true}).fill('Student-QA-2026!');await button('进入学习空间').click();await button('跳过介绍').click()
  const teacher=await browser.newContext({viewport:{width:1280,height:950}});tp=await teacher.newPage();tp.on('pageerror',e=>errors.push(e.message))
  await tp.goto(base+'/practice/manage');await tp.waitForTimeout(350);if(await button('← 练习列表',tp).isVisible())await button('← 练习列表',tp).click();await tp.getByLabel('账号',{exact:true}).fill('teacher-demo');await tp.getByLabel('密码',{exact:true}).fill('Student-QA-2026!');await button('登录并进入工作台 →',tp).click();await tp.getByRole('heading',{name:'布置个性化练习'}).waitFor()
  await tp.locator('.practice-students input[type=checkbox]').first().check();await tp.getByLabel('知识点范围').fill('化学式');await tp.getByLabel('目标题量').fill('1');await button('预览布置范围',tp).click();await button('确认发布给 1 名学生',tp).click();log.push('teacher assignment publishing')
  await page.goto(base+'/student/practice');await button('开始').first().click();await ready();await answer('A');await page.getByText('正式得分 0 / 10',{exact:true}).waitFor();const wrongSession=Number(new URL(page.url()).pathname.split('/').at(-1));log.push('teacher assignment wrong answer formal result')
  await page.goto(base+'/student/practice');await page.getByLabel('知识点范围').fill('化学式');await page.getByLabel('目标题量').fill('1');await button('开始练习 →').click();await ready();await page.locator('input[type=radio][value=B]').check()
  await page.getByRole('navigation',{name:'学生主导航'}).getByRole('button',{name:'首页',exact:true}).click();await page.getByRole('dialog',{name:'离开练习前保存'}).waitFor();await button('继续编辑').click();assert.ok(await page.locator('input[value=B]').isChecked());const before=page.url()
  await page.getByRole('navigation',{name:'学生主导航'}).getByRole('button',{name:'首页',exact:true}).click();await button('保存草稿并离开').click();await page.waitForURL(/student\/home/);await page.goto(before);await button('提交本题').waitFor();assert.ok(await page.locator('input[value=B]').isChecked());await page.reload();await button('提交本题').waitFor();assert.ok(await page.locator('input[value=B]').isChecked());await answer('B');log.push('save/cancel navigation and draft refresh')
  for(const [type,label] of [['fill_blank','填空'],['calculation','计算'],['experiment','实验']]){
   await page.goto(base+'/student/practice');await page.getByLabel('知识点范围').fill('化学式');await page.getByLabel('目标题量').fill('1');await page.getByText(label,{exact:true}).click();await page.getByText('单选',{exact:true}).click();await button('开始练习 →').click();await ready();await page.getByLabel('答案',{exact:true}).waitFor();await answer('H2O');await page.getByText('已结束作答，等待教师复核。',{exact:false}).waitFor()
   const sid=Number(new URL(page.url()).pathname.split('/').at(-1));await teacherList();await tp.getByRole('button',{name:'查看 / 复核',exact:true}).first().click();await tp.getByRole('heading',{name:'教师复核',exact:true}).waitFor();await tp.getByLabel('正式分数（0–10）').fill('10');await tp.getByLabel('内部复核原因（学生不可见）').fill('合成材料教师核验');await button('确认分数 / 保存修订',tp).click();await tp.getByText('正式得分 10 / 10',{exact:true}).waitFor();await button('刷新').click();await page.getByText('正式得分 10 / 10',{exact:true}).waitFor();assert.ok(!(await page.locator('body').innerText()).includes('合成材料教师核验'));log.push(type+' subjective confirmed session '+sid)
  }
  await page.goto(base+'/student/wrong?page=1&mastered=false');await button('查看错题与解析').first().click();await page.waitForURL(/expanded=/);const wrongURL=page.url();await page.reload();await button('做3道变式题').waitFor();log.push('wrong expansion restored')
  await button('做3道变式题').click();await page.waitForURL(/wrong\/training/);await ready();await answer('B');for(let n=0;n<2;n++){await page.getByRole('button',{name:'获取下一题 →',exact:true}).click();await ready();await answer('B')}
  await page.getByText(/已掌握/).first().waitFor();await button('← 练习列表').click();await page.waitForURL(/student\/wrong\?/);await page.getByText('保留你的错题定位',{exact:true}).waitFor();assert.ok(new URL(page.url()).searchParams.has('expanded'));log.push('three variants formal mastery and source return')
  await page.goto(base+'/student/review?from=me');await button('遮住答案重新作答').first().click();await button('提交本题').waitFor();assert.equal(await page.getByText('标准答案：',{exact:false}).count(),0);const count=await page.locator('input[type=radio]').count();await answer(count?'B':'H2O');log.push('due review hides answer before submission')
  await page.goto(base+'/student/report?range=all');await page.getByText('知识掌握热力图',{exact:true}).waitFor();const report=await api('/student/report?range=all');assert.ok(report.by_source.adaptive.sample_count>=4);assert.ok(report.completed_sessions>=4);assert.ok(report.learning_days>=1);await page.screenshot({path:path.join(output,'report-mobile.png'),fullPage:true})
  await page.route('**/api/student/trend',r=>r.fulfill({status:503,contentType:'application/json',body:'{"detail":"曲线暂不可用"}'}));await page.reload();await button('重试考试曲线').waitFor();await page.getByText('知识掌握热力图',{exact:true}).waitFor();await page.unroute('**/api/student/trend');await button('重试考试曲线').click();await page.getByRole('img',{name:'最近五场考试得分率曲线'}).waitFor();log.push('trend failure isolated from mastery and retry')
  assert.deepEqual(errors,[]);fs.writeFileSync(path.join(output,'results.json'),JSON.stringify({log,errors,formal:report},null,2));console.log(JSON.stringify({log,errors}));await teacher.close()
 }catch(e){await page.screenshot({path:path.join(output,'failure.png'),fullPage:true});fs.writeFileSync(path.join(output,'failure.txt'),String(e)+'\n'+page.url()+'\n'+await page.locator('body').innerText());throw e}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
