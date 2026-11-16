import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import {render} from '../src/formula.js'
export function formulaFieldComponent(Vue){
 const {descriptor}=parse(readFileSync(new URL('../src/FormulaField.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'formula-field',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','return')
 return new Function('Vue','render',code)(Vue,render)
}
