import {test} from 'node:test'
import assert from 'node:assert/strict'
import {render} from '../src/formula.js'
test('mhchem and LaTeX both render chemical subscripts',()=>{
  for(const source of ['$\\ce{H2O}$','$H_2O$']){
    const html=render(source)
    assert.match(html,/<msub>/)
    assert.doesNotMatch(html,/katex-error|color:#cc0000/)
  }
})
test('untrusted HTML and links cannot execute',()=>{
  const html=render('<img src=x onerror=alert(1)> $\\href{javascript:alert(1)}{x}$')
  assert.match(html,/&lt;img/)
  assert.doesNotMatch(html,/<img|<a\s/)
})
test('invalid formulas retain surrounding content without throwing',()=>{
  const html=render('before $\\unknowncommand$ after')
  assert.match(html,/before/);assert.match(html,/after/)
  assert.match(html,/公式格式有误/)
  assert.doesNotMatch(html,/<code|unknowncommand/)
})
