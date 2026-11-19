import {test} from 'node:test'
import assert from 'node:assert/strict'
import {render,renderChat} from '../src/formula.js'

const annotation=html=>[...html.matchAll(/<annotation encoding="application\/x-tex">(.*?)<\/annotation>/gs)].map(m=>m[1])

test('bare OCR scripts become upright formulas while the original comparison direction remains',()=>{
 const source='盐的热稳定性：N a H C O _ { 3 } > N a _ { 2 } C O _ { 3 }'
 for(const renderer of [render,renderChat]){
  const html=renderer(source)
  assert.deepEqual(annotation(html),['\\mathrm{NaHCO_{3}}','\\mathrm{Na_{2}CO_{3}}'])
  assert.equal((html.match(/<msub>/g)||[]).length,3)
  assert.match(html,/&gt;/)
  assert.doesNotMatch(html,/&lt;|math-unavailable/)
 }
})

test('inline LaTeX chemistry is upright but ordinary algebra and explicit typography stay unchanged',()=>{
 assert.deepEqual(annotation(render('$NaHCO_{3}>Na_{2}CO_{3}$')),['\\mathrm{NaHCO_{3}}&gt;\\mathrm{Na_{2}CO_{3}}'])
 for(const body of ['10g','x_2+y^2','A_2+B_n','B_2+C_3','\\mathrm{Na_2CO_3}','\\text{MnO2 is a label}','\\mathit{CO_2}']){
  assert.deepEqual(annotation(render('$'+body+'$')),[body])
 }
})

test('stored chat mhchem arrows retain upper catalyst, lower heat and gas notation',()=>{
 for(const separator of ['', ' ']){
  const body='\\ce'+separator+'{2KClO3 \\xrightarrow[\\Delta]{MnO2} 2KCl + 3O2 ^}'
  const html=renderChat('$$'+body+'$$')
  assert.deepEqual(annotation(html),[body.replace('{MnO2}','{\\mathrm{MnO_{2}}}')])
  assert.match(html,/<munderover>/)
  assert.match(html,/<mi mathvariant="normal">Δ<\/mi>/)
  assert.match(html,/<msub><mi mathvariant="normal">O<\/mi><mn>2<\/mn><\/msub>/)
  assert.match(html,/<mo>↑<\/mo>/)
  assert.doesNotMatch(html,/math-unavailable/)
 }
 const unchanged='\\ce{H2O2 ->[MnO2][\\Delta] H2O + O2 ^}'
 assert.deepEqual(annotation(render('$'+unchanged+'$')),[unchanged.replace('>','&gt;')])
})

test('arrow conditions retain both annotations and format catalyst subscripts without changing reactants',()=>{
 const body='2H2O2 \\xrightarrow[\\Delta]{MnO2} 2H2O + O2 \\uparrow'
 const html=render('$'+body+'$')
 assert.deepEqual(annotation(html),['2\\mathrm{H_{2}O_{2}} \\xrightarrow[\\Delta]{\\mathrm{MnO_{2}}} 2\\mathrm{H_{2}O} + \\mathrm{O_{2}} \\uparrow'])
 assert.match(html,/<munderover>/)
 assert.match(html,/math-inline/)
 assert.doesNotMatch(html,/math-unavailable/)
})

test('mhchem, ordinary mathematics and incomplete source arrows are never repaired semantically',()=>{
 const source='单质$X_{2}$ )氧化物1 氧化物2 酸(或碱)NH(或H )盐'
 assert.equal(annotation(render(source)).length,1)
 assert.doesNotMatch(render(source),/rightarrow|xrightarrow|2192|→/)
 const mhchem='\\ce{2H2O2 ->[MnO2][\\Delta] 2H2O + O2 ^}'
 assert.deepEqual(annotation(render('$'+mhchem+'$')),[mhchem.replace('>','&gt;')])
 assert.deepEqual(annotation(render('$\\frac{a+b}{c}+x^2$')),['\\frac{a+b}{c}+x^2'])
})

test('plain English, variable names and incomplete formula fragments remain literal',()=>{
 for(const source of ['API_2 NASA_3 score_1 x_2 A_2 abc123','H2O_buffer','H_{2','N a H C O _ {','Normal words and CSS2']){
  assert.equal(annotation(render(source)).length,0,source)
 }
 const html=render('H2O in water; O2 In English')
 assert.deepEqual(annotation(html),['\\mathrm{H_{2}O}','\\mathrm{O_{2}}'])
 assert.match(html,/In English/)
 const spaced=render('N a H C O _ { 3 } In English')
 assert.deepEqual(annotation(spaced),['\\mathrm{NaHCO_{3}}'])
 assert.match(spaced,/In English/)
})

test('Markdown code, HTML and links cannot become executable through chemical normalization',()=>{
 const html=renderChat('`NaHCO_3`\n\n```latex\nN a H C O _ { 3 }\n```\n\n<img src=x onerror=alert(1)> NaHCO_3 [x](javascript:alert(1))')
 assert.equal(annotation(html).length,1)
 assert.match(html,/<code>NaHCO_3<\/code>/)
 assert.match(html,/N a H C O _ \{ 3 \}/)
 assert.doesNotMatch(html,/<img|<a\s|<script/)
})

test('charge and grouped subscripts are typeset, without balancing or correcting wrong chemistry',()=>{
 const html=render('Ca(OH)_2 + SO_4^{2-}，NaCl_2 是原题选项。')
 assert.deepEqual(annotation(html),['\\mathrm{Ca(OH)_{2}}','\\mathrm{SO_{4}^{2-}}','\\mathrm{NaCl_{2}}'])
 assert.doesNotMatch(html,/math-unavailable/)
})

test('historical OCR spaces within ionic charges and coordination brackets normalize only typography',()=>{
 for(const renderer of [render,renderChat]){
  const html=renderer('F e ^ { 2 + }，F e ^ { 3 + }；K _ { 3 } [ F e ( C N ) _ { 6 } ]')
  assert.deepEqual(annotation(html),['\\mathrm{Fe^{2+}}','\\mathrm{Fe^{3+}}','\\mathrm{K_{3}[Fe(CN)_{6}]}'])
  assert.equal((html.match(/<msup>/g)||[]).length,2)
  assert.equal((html.match(/<msub>/g)||[]).length,2)
  assert.doesNotMatch(html,/math-unavailable/)
 }
})

test('stored batch 7 question 8 option D includes its spaced coefficient and HCl product',()=>{
 const source='M n O _ { 2 } 与浓盐酸共热,生成黄绿色气体；C l _ { 2 } + S O _ { 2 } + 2 H _ { 2 } O = H _ { 2 } S O _ { 4 } + 2 H C l'
 for(const renderer of [render,renderChat]){
  const html=renderer(source)
  assert.deepEqual(annotation(html),['\\mathrm{MnO_{2}}','\\mathrm{Cl_{2}}','\\mathrm{SO_{2}}','2\\mathrm{H_{2}O}','\\mathrm{H_{2}SO_{4}}','2\\mathrm{HCl}'])
  assert.doesNotMatch(html,/2 H C l|math-unavailable/)
  assert.match(html,/与浓盐酸共热,生成黄绿色气体/)
 }
 for(const source of ['2 In English','2 H In English','2 H C','2 He Is Good','2 React Applications','10 g'])assert.equal(annotation(render(source)).length,0,source)
 assert.deepEqual(annotation(render('2 H C l In English')),['2\\mathrm{HCl}'])
 assert.match(render('2 H C l In English'),/In English/)
})
