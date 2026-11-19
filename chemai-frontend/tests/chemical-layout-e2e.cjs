const {chromium}=require('../../.tools/sources/gstack-main/node_modules/playwright')
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const root=path.resolve(__dirname,'../..'),katexRoot=path.join(root,'chemai-frontend/node_modules/katex/dist')
const out=path.join(root,'qa-artifacts/chemical-display')

;(async()=>{
 const {render,renderChat}=await import('../src/formula.js')
 const css=fs.readFileSync(path.join(root,'chemai-frontend/src/style.css'),'utf8')
 const html=`<!doctype html><html><meta charset="utf-8"><link rel="stylesheet" href="/katex/katex.min.css"><style>${css}
 body{padding:20px}.sample{width:100%;max-width:800px;margin-bottom:20px;padding:16px;background:white;border:1px solid #ddd;min-width:0}
 </style><body>
 <section id="short" class="sample formula-text">${render('水 $H_2O$，氧气 $O_2$，盐的热稳定性：N a H C O _ { 3 } > N a _ { 2 } C O _ { 3 }')}</section>
 <section id="reaction" class="sample formula-text">${renderChat('$$\\ce{2KClO3 \\xrightarrow[\\Delta]{MnO2} 2KCl + 3O2 ^}$$')}</section>
 <section id="long" class="sample formula-text">${render('$$'+Array(12).fill('NaHCO_3').join(' + ')+'$$')}</section>
 </body></html>`
 const browser=await chromium.launch({headless:true}),page=await browser.newPage()
 try{
  await page.route('http://formula.local/**',async route=>{
   const pathname=new URL(route.request().url()).pathname
   if(pathname==='/')return route.fulfill({contentType:'text/html',body:html})
   const relative=pathname.replace(/^\/katex\//,''),file=path.resolve(katexRoot,relative)
   if(!pathname.startsWith('/katex/')||!file.startsWith(katexRoot+path.sep))return route.abort()
   return route.fulfill({path:file})
  })
  const results=[]
  for(const width of [1280,390]){
   await page.setViewportSize({width,height:800});await page.goto('http://formula.local/')
   await page.evaluate(()=>document.fonts.ready)
   const measures=await page.evaluate(()=>{
    const short=[...document.querySelectorAll('#short .math-inline')].map(n=>({client:n.clientWidth,scroll:n.scrollWidth,overflow:getComputedStyle(n.querySelector('.katex')).overflowX}))
    const reaction=document.querySelector('#reaction .math-block'),rect=reaction.getBoundingClientRect()
    const glyphs=[...reaction.querySelectorAll('.katex-html span')].filter(n=>n.children.length===0&&n.textContent.trim()&&!n.classList.contains('vlist-s')).map(n=>n.getBoundingClientRect()).filter(r=>r.width>0&&r.height>0)
    const long=document.querySelector('#long .math-block')
    return {width:innerWidth,pageWidth:document.documentElement.scrollWidth,short,reaction:{top:rect.top,bottom:rect.bottom,glyphTop:Math.min(...glyphs.map(r=>r.top)),glyphBottom:Math.max(...glyphs.map(r=>r.bottom))},long:{client:long.clientWidth,scroll:long.scrollWidth}}
   })
   assert.equal(measures.pageWidth,width,'formulas must not widen the viewport')
   assert.ok(measures.short.length>=4)
   assert.ok(measures.short.every(n=>n.scroll<=n.client&&n.overflow==='visible'),'short formulas must have no internal scrollbar')
   assert.ok(measures.reaction.glyphTop>=measures.reaction.top&&measures.reaction.glyphBottom<=measures.reaction.bottom,'arrow conditions must fit within the scroll container')
   assert.ok(measures.long.scroll>measures.long.client,'long equations remain horizontally accessible')
   results.push(measures)
   fs.mkdirSync(out,{recursive:true});await page.screenshot({path:path.join(out,`formula-${width}.png`),fullPage:true})
  }
  fs.writeFileSync(path.join(out,'layout.json'),JSON.stringify(results,null,2));console.log('Chemical layout passed at 1280px and 390px')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
