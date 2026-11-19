import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import {render} from '../src/formula.js'

export function questionOptionsComponent(Vue,QuestionVisuals={render:()=>null}){
 const {descriptor}=parse(readFileSync(new URL('../src/QuestionOptions.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'option-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','return')
 return new Function('Vue','render','QuestionVisuals',code)(Vue,render,QuestionVisuals)
}
