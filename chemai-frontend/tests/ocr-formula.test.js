import {test} from 'node:test'
import assert from 'node:assert/strict'
import {renderOCR,ocrBlockText} from '../src/formula.js'

test('OCR preview renders only evidence-backed bare formula spans',()=>{
 const source=String.raw`B a ^ { 2 + } + S O _ { 4 } ^ { 2 - } = B a S O _ { 4 } \downarrow`
 const doc={blocks:[{id:'line_1',text:source}],formulas:[{line_id:'line_1',source,latex:source.replace(/\s/g,''),status:'complete'}]}
 const html=renderOCR(source,doc)
 assert.match(html,/katex/)
 assert.match(html,/<msub>/)
 assert.doesNotMatch(html,/math-fallback/)
 assert.doesNotMatch(renderOCR('手工改过HO',doc),/katex/)
 assert.equal(renderOCR('<img onerror=alert(1)>',null),'&lt;img onerror=alert(1)&gt;')
})

test('formula rendering uses the saved character range rather than the first matching prefix',()=>{
 const block={id:'line',text:'M o S _ { 2 } 中Mo的化合价为+6'}
 const start=block.text.indexOf('Mo')
 const formulas=[{line_id:'line',source:'M o',latex:'Mo',status:'complete',text_range:[start,start+2]}]
 assert.equal(ocrBlockText(block,formulas),'M o S _ { 2 } 中$Mo$的化合价为+6')
})
