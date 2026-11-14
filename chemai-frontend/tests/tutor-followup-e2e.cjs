/* Runs only against the explicitly marked synthetic student acceptance server. */
const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const base=process.env.TUTOR_QA_BASE||'http://127.0.0.1:18767'
const out=path.resolve('qa-artifacts/student/tutor-followup');fs.mkdirSync(out,{recursive:true})
;(async()=>{
 const browser=await chromium.launch({headless:true})
 const ctx=await browser.newContext({viewport:{width:910,height:1256}}),page=await ctx.newPage(),errors=[]
 page.on('pageerror',e=>errors.push(e.message))
 try{
  assert.equal((await page.goto(base+'/student/login')).headers()['x-student-demo'],'fixture')
  await page.getByLabel('账号',{exact:true}).fill('student-demo')
  await page.getByLabel('密码',{exact:true}).fill('Student-QA-2026!')
  await page.getByRole('button',{name:'进入学习空间',exact:true}).click()
  await page.locator('.student-tabs').waitFor()
  await page.goto(base+'/student/chat')
  for(const [text,expected] of [['氧化还原怎么分析？','先标注化合价'],['看不出','单质中元素'],['不知道','从0变为+2']]){
   await page.getByLabel('你的问题',{exact:true}).fill(text)
   await page.getByRole('button',{name:'发送',exact:true}).click()
   await page.locator('.chat-bubble.assistant').last().getByText(expected,{exact:false}).waitFor({timeout:30000})
   await page.getByText('本轮已完成',{exact:true}).waitFor()
   if(text==='氧化还原怎么分析？') await page.screenshot({path:path.join(out,'equation-desktop.png'),fullPage:true})
  }
  assert.equal(await page.getByText('暂时无法安全判断',{exact:false}).count(),0)
  assert.equal(await page.locator('.chat-bubble.assistant .katex-display .katex-html').count(),1)
  assert.ok(await page.locator('.chat-bubble.assistant strong').count()>=2)
  const visible=await page.locator('.chat-feed').innerText()
  assert.ok(!visible.includes('$$')&&!visible.includes('**'))
  const checks=await page.locator('.katex-mathml').evaluateAll(nodes=>nodes.map(n=>({position:getComputedStyle(n).position,width:n.getBoundingClientRect().width})))
  assert.ok(checks.every(n=>n.position==='absolute'&&n.width<=2))
  await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true})
  const before=await page.locator('.chat-feed').innerText()
  await page.reload();await page.getByText('从0到+2，是升高还是降低？',{exact:false}).waitFor()
  assert.equal(await page.locator('.chat-feed').innerText(),before)
  await page.setViewportSize({width:375,height:900})
  await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true})
  assert.ok(await page.evaluate(()=>Array.from(document.querySelectorAll('.chat-bubble .katex-display')).every(n=>n.getBoundingClientRect().right<=n.closest('.chat-bubble').getBoundingClientRect().right)))
  // Shared renderer smoke checks on the actual student exercise/review routes.
  for(const route of ['/student/practice','/student/wrong']){
   assert.ok((await page.goto(base+route)).ok());await page.locator('.student-tabs').waitFor()
  }
  // Controlled representative content exercises the shared renderer with the
  // actual built stylesheet. It does not claim real question authoring occurred.
  const {render}=await import(require('node:url').pathToFileURL(path.resolve('chemai-frontend/src/formula.js')))
  for(const [role,route] of [['teacher','/workbench'],['parent','/parent/login'],['practice','/student/practice'],['review','/student/wrong']]){
   await page.goto(base+route)
   await page.waitForLoadState('networkidle')
   const html=render('$\\ce{Fe + CuSO4 -> FeSO4 + Cu}$ 与 $\\frac{n}{V}$')
   assert.ok(html.includes('katex-html'),html)
   await page.evaluate(({html,role})=>{
    const el=document.createElement('article');el.className='formula-text question-preview';el.dataset.fixtureRole=role
    el.innerHTML=html;document.body.prepend(el)
   },{html,role})
   const sample=page.locator(`[data-fixture-role="${role}"]`)
   assert.equal(await sample.locator('.katex-html').count(),2)
   assert.ok(await sample.locator('.katex-mathml').evaluateAll(nodes=>nodes.every(n=>getComputedStyle(n).position==='absolute')))
   await sample.screenshot({path:path.join(out,role+'-shared-formula.png')})
  }
  assert.deepEqual(errors,[])
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({passed:true,viewports:[910,375],history_equal:true,mathml:checks,errors},null,2))
  console.log('tutor browser acceptance passed')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
