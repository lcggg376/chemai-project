import {formulaFieldComponent} from './formula-field-harness.js'
import {questionOptionsComponent} from './question-options-harness.js'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'
import {render,ocrBlockText} from '../src/formula.js'

export async function mountVisual(name,props,options={}){
 const revoked=[],urls={createObjectURL:()=>`blob:test-${++urls.count}`,revokeObjectURL:u=>revoked.push(u),count:0}
 const v={...Vue,vModelText:{beforeMount:(e,{value})=>e.props.value=value,beforeUpdate:(e,{value})=>e.props.value=value},vModelSelect:{},vModelCheckbox:{}}
 const visualStub={props:['content'],setup:p=>()=>p.content?Vue.h('span',{'data-visual':JSON.stringify(p.content)}):null}
 function compile(name,visual=visualStub){
  const {descriptor}=parse(readFileSync(new URL(`../src/${name}.vue`,import.meta.url),'utf8'))
  let code=compileScript(descriptor,{id:'visual-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
  code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','return')
  return new Function('Vue','render','ocrBlockText','QuestionVisuals','QuestionOptions','FormulaField','URL','crypto','vDialogFocus',code)(v,render,ocrBlockText,visual,questionOptionsComponent(v,visual),formulaFieldComponent(v),urls,{randomUUID:()=>`${++urls.count}`},{})
 }
 const component=compile(name,options.realVisuals?compile('QuestionVisuals'):visualStub)
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const root=node('root'),state=Vue.reactive(props),events=[]
 const app=renderer.createApp({render:()=>Vue.h(component,{...state,'onUpdate:modelValue':value=>{state.modelValue=value;events.push(['update:modelValue',value])},onSaved:r=>events.push(['saved',r]),onDirty:()=>events.push(['dirty']),onCancelled:()=>events.push(['cancelled']),onEditImages:()=>events.push(['edit-images'])})})
 app.mount(root)
 const flush=async()=>{for(let i=0;i<80;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))]
 const text=e=>e.text+e.children.map(text).join('')
 const button=s=>all(e=>e.type==='button'&&text(e).includes(s))[0]
 return {all,text,button,events,state,revoked,flush,unmount:()=>app.unmount()}
}
