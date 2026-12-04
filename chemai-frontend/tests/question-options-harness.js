import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import {render} from '../src/formula.js'

export function questionVisualsStub(Vue){
 return {inheritAttrs:false,props:['content','stem','stemClass','slot'],setup:p=>()=>[
  p.stem===undefined?null:Vue.h('div',{class:p.stemClass??'formula-text',innerHTML:render(p.stem)}),
  p.content?Vue.h('span',{'data-visual':JSON.stringify(p.content),slot:p.slot}):null,
 ]}
}

export function questionOptionsComponent(Vue,QuestionVisuals={render:()=>null}){
 const {descriptor}=parse(readFileSync(new URL('../src/QuestionOptions.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'option-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','return')
 return new Function('Vue','render','QuestionVisuals',code)(Vue,render,QuestionVisuals)
}
