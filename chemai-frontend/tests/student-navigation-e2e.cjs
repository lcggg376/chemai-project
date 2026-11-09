// Run after the student-e2e synthetic password-change suite.

const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs')
const base=process.env.STUDENT_QA_URL||'http://127.0.0.1:8023'
;(async()=>{
const b=await chromium.launch({headless:true}),c=await b.newContext({viewport:{width:1280,height:900}}),p=await c.newPage(),errors=[]
p.on('pageerror',e=>errors.push(e.message))
async function login(page,name,pw){await page.getByLabel('账号',{exact:true}).fill(name);await page.getByLabel('密码',{exact:true}).fill(pw);await page.getByRole('button',{name:'进入学习空间',exact:true}).click()}
try{
await p.goto(base+'/student/login');await login(p,'student-demo',(process.env.STUDENT_QA_PASSWORD||'Changed-QA-2026!'));await p.locator('.student-demo').waitFor();assert.ok((await p.locator('.student-demo').innerText()).includes('测试夹具'))
await p.screenshot({path:'qa-artifacts/student/browser/home-desktop.png',fullPage:true})
const records=await p.evaluate(async()=>{const r=await fetch('/api/student/exams?offset=10&limit=10',{headers:{Authorization:'Bearer '+sessionStorage.getItem('chemai_token')}});return r.json()})
const deep=await b.newContext(),q=await deep.newPage(),url=base+'/student/exams/'+records.items[0].record_id+'?page=2'
await q.goto(url);await login(q,'student-demo',(process.env.STUDENT_QA_PASSWORD||'Changed-QA-2026!'));await q.locator('details').first().waitFor();assert.equal(q.url(),url);await q.getByRole('button',{name:'返回考试列表',exact:true}).click();await q.waitForURL(u=>u.searchParams.get('page')==='2'&&u.searchParams.has('record_id'));await q.locator('#student-exam-'+records.items[0].record_id).waitFor()
await q.goto(base+'/student/login?next=https://evil.invalid/workbench');await q.waitForURL('**/student/home')
const wrong=await b.newContext(),t=await wrong.newPage();await t.goto(base+'/student/login');await login(t,'teacher-demo','Student-QA-2026!');await t.getByText('这是学生的学习空间',{exact:true}).waitFor()
const plans=await p.evaluate(async()=>{const r=await fetch('/api/student/plans',{headers:{Authorization:'Bearer '+sessionStorage.getItem('chemai_token')}});return r.json()});const plan=plans.items.find(x=>x.state==='active');await p.goto(base+'/student/report?view=plan&plan_id='+plan.plan_id+'&day=1');await p.getByRole('button',{name:'继续 / 查看任务',exact:true}).first().click();await p.waitForURL(/practice\/sessions/);await p.locator('.student-header .student-back').click();await p.locator('.plan-day-selected').waitFor();assert.ok((await p.locator('.plan-day-selected').innerText()).includes('第1天'));
await p.setViewportSize({width:375,height:430});await p.goto(base+'/student/chat');await p.getByLabel('你的问题').fill('先列出已知条件');await p.getByRole('button',{name:'发送',exact:true}).scrollIntoViewIfNeeded();assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await p.screenshot({path:'qa-artifacts/student/browser/chat-375-banner.png',fullPage:true})
assert.deepEqual(errors,[]);const result={passed:true,checks:['fixture banner','new session preserves authenticated exam deep link','malicious next rejected','teacher role rejected at student shell','exam detail returns to selected row on page two','practice returns to selected plan day','375px banner and input layout'],errors};fs.writeFileSync('qa-artifacts/student/final-smoke-results.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result));await deep.close();await wrong.close()
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
