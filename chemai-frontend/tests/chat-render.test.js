import {test} from 'node:test'
import assert from 'node:assert/strict'
import * as formula from '../src/formula.js'

test('chat supports emphasis without changing question text semantics',()=>{
  assert.equal(typeof formula.renderChat,'function')
  assert.match(formula.renderChat('关键是**先标化合价**'),/<strong>先标化合价<\/strong>/)
  assert.match(formula.render('**题目**'),/\*\*题目\*\*/)
})
for (const source of ['$H_2O$', '$$H_2O$$', '\\(H_2O\\)', '\\[H_2O\\]', '$$\n\\ce{Fe + CuSO4 -> FeSO4 + Cu}\n$$']) {
  test('math renders once: '+source,()=>{
    const html=formula.renderChat(source)
    assert.equal((html.match(/class="katex-html"/g)||[]).length,1)
    assert.doesNotMatch(html,/katex-error/)
  })
}
test('HTML, links, images and code remain safe',()=>{
  const html=formula.renderChat('<img src=x onerror=alert(1)> [x](javascript:alert(1)) ![x](https://a) `$$x$$`\n\n```\n$H_2O$\n```')
  assert.doesNotMatch(html,/<img|<a\s|<script|class="katex"/)
  assert.match(html,/\$H_2O\$/)
})
test('every streaming prefix is safe and incomplete formulas preserve text',()=>{
  const source='先看**化合价**：\\[\\ce{Fe + CuSO4 -> FeSO4 + Cu}\\]然后想一想'
  for(let i=0;i<=source.length;i++) assert.doesNotThrow(()=>formula.renderChat(source.slice(0,i)))
  assert.match(formula.renderChat('之前 $\\unknown$ 之后'),/之前[\s\S]*之后/)
  assert.match(formula.renderChat('价格是 $5，未闭合'),/价格是/)
})
