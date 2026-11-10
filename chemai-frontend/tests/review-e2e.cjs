// Only run against scripts/review_demo.py (NEW isolated synthetic database).
const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const base=process.env.REVIEW_QA_URL||'http://127.0.0.1:8004'
const evidence=path.resolve(__dirname,'../../openspec/changes/add-spaced-review-and-wrong-question-training/evidence')
fs.mkdirSync(evidence,{recursive:true})
let browser
async function login(page,name,route){
 await page.goto(base+route)
 await page.getByLabel('账号',{exact:true}).fill(name)
 await page.getByLabel('密码',{exact:true}).fill('Practice-QA-2026!')
 await page.getByRole('button',{name:'登录并进入工作台'}).click()
 if(name.includes('student'))await page.locator('.student-header').waitFor()
 else await page.getByRole('button',{name:'退出',exact:true}).waitFor()
}
async function api(page,url,method='GET',body){
 return page.evaluate(async({url,method,body})=>{
  const token=sessionStorage.getItem('chemai_token')
  const r=await fetch('/api'+url,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})})
  const data=await r.json();if(!r.ok)throw Error(JSON.stringify(data));return data
 },{url,method,body})
}
async function until(fn,predicate){for(let i=0;i<60;i++){const v=await fn();if(predicate(v))return v;await new Promise(r=>setTimeout(r,200))}throw Error('Timed out waiting for demo worker')}
;(async()=>{
 browser=await chromium.launch({headless:true})
 const context=await browser.newContext({viewport:{width:1280,height:900}})
 const student=await context.newPage(),teacher=await (await browser.newContext()).newPage()
 const errors=[];for(const p of [student,teacher]){p.on('pageerror',e=>errors.push(e.message));p.on('dialog',d=>d.accept())}
 await login(student,'practice-student','/review');await login(teacher,'practice-teacher','/practice/manage')
 // Seed one formal wrong answer using the real application APIs, not database writes.
 let session=await api(student,'/practice/sessions','POST',{teacher_id:1,knowledge_points:['化学式'],question_types:['choice'],target_count:1,request_key:crypto.randomUUID()})
 session=await until(()=>api(teacher,'/practice/sessions/'+session.session_id),s=>s.items.length||s.jobs.some(j=>j.state==='awaiting_review'))
 if(!session.items.length){const j=session.jobs.find(j=>j.state==='awaiting_review');await api(teacher,'/practice/jobs/'+j.job_id+'/approve','POST',{confirm:true,reason:'演示题目审核通过'})}
 session=await api(student,'/practice/sessions/'+session.session_id)
 let item=session.items[0]
 await api(student,'/practice/items/'+item.item_id+'/submit','POST',{answer:'B',process:'',expected_revision:session.revision,draft_revision:0,request_key:crypto.randomUUID()})
 await student.reload()
 await student.getByRole('button',{name:'遮住答案重新作答',exact:true}).click()
 await student.getByRole('button',{name:'提交本题',exact:true}).waitFor()
 assert.equal(await student.getByText('标准答案：',{exact:false}).count(),0)
 await student.locator('input[type=radio][value=A]').check()
 await student.getByRole('button',{name:'保存草稿',exact:true}).click()
 await student.reload()
 // The canonical student route restores the embedded session directly on reload.
 // The legacy due-list entry remains supported when no session is in the URL.
 const resume=student.getByRole('button',{name:'继续 / 查看待复核'})
 if(await resume.isVisible())await resume.click()
 await student.getByRole('button',{name:'提交本题',exact:true}).waitFor()
 assert(await student.locator('input[type=radio][value=A]').isChecked())
 await student.getByRole('button',{name:'提交本题',exact:true}).click()
 await student.getByText('连续正确 1 / 3',{exact:false}).waitFor()
 await student.screenshot({path:path.join(evidence,'review-result.png'),fullPage:true})
 await student.getByRole('navigation',{name:'学生主导航'}).getByRole('button',{name:/^错题/}).click()
 await student.getByRole('button',{name:'查看错题与解析'}).first().click()
 await student.getByRole('button',{name:'做3道变式题'}).click()
 await student.waitForURL(/wrong\/training\/\d+/)
 const trainingId=Number(new URL(student.url()).pathname.split('/').pop())
 await teacher.getByRole('button',{name:'刷新',exact:true}).click()
 await teacher.locator('article.practice-list-row').filter({hasText:'#'+trainingId+' ·'}).getByRole('button',{name:'查看 / 复核'}).click()
 for(let i=0;i<3;i++){
  const approve=teacher.getByRole('button',{name:'确认已复核题干、答案和解析并交付'})
  // Generic synthetic text may be warning and therefore needs the real teacher gate.
  const ready=await until(()=>api(teacher,'/practice/sessions/'+trainingId),d=>d.items.length>i||d.jobs.some(j=>j.state==='awaiting_review'))
  await teacher.getByRole('button',{name:'刷新',exact:true}).click()
  if(ready.jobs.some(j=>j.state==='awaiting_review')){
   await approve.waitFor()
   await teacher.getByLabel('人工核对说明').fill('核对演示变式的题干、数据、答案与解析')
   await approve.click()
  }
  await until(()=>api(teacher,'/practice/sessions/'+trainingId),d=>d.items.length>i)
  await student.getByRole('button',{name:'刷新',exact:true}).click()
  await student.getByRole('button',{name:'提交本题',exact:true}).waitFor()
  await student.locator('input[type=radio][value=A]').check()
  await student.getByRole('button',{name:'提交本题',exact:true}).click()
  if(i<2)await student.getByRole('button',{name:'获取下一题 →',exact:true}).click()
 }
 await student.getByText('3道变式全部正式答对，强化训练达标。',{exact:true}).waitFor()
 await student.screenshot({path:path.join(evidence,'training-mastered.png'),fullPage:true})
 await student.getByRole('button',{name:'← 练习列表',exact:true}).click()
 await student.getByLabel('掌握状态').selectOption('true')
 await student.getByText('强化训练达标 · 错误',{exact:false}).waitFor()
 await student.setViewportSize({width:375,height:812})
 await student.screenshot({path:path.join(evidence,'wrong-mastered-mobile.png'),fullPage:true})
 assert(await student.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
 assert.deepEqual(errors,[])
 console.log('PASS: hidden answers, draft restore, review result, teacher variant approval, 3/3 mastery, history and mobile layout; no page errors')
})().catch(async e=>{console.error(e);for(const c of browser?.contexts()||[])for(const p of c.pages()){console.log('FAILED PAGE',p.url(),(await p.locator('body').innerText()).slice(-3000));await p.screenshot({path:path.join(evidence,'failure-'+(p.url().includes('manage')?'teacher':'student')+'.png'),fullPage:true})}process.exitCode=1}).finally(async()=>{await browser?.close()})
