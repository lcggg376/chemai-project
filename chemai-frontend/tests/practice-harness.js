import {questionOptionsComponent} from './question-options-harness.js'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'

export async function mountPractice(api,role='student',saved='7',componentName='PracticeWorkbench',extraProps={}){
 const {descriptor}=parse(readFileSync(new URL('../src/'+componentName+'.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'practice-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','const QuestionVisuals={props:["content"],setup:p=>()=>p.content?Vue.h("span",{"data-visual":JSON.stringify(p.content)}):null};const QuestionOptions=questionOptionsComponent(Vue,QuestionVisuals);return')
 let interval
 const storage=new Map(saved?[['chemai_practice_1',saved]]:[])
 const sessionStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}
 const window={addEventListener(){},removeEventListener(){},dispatchEvent(){return true},confirm:()=>true}
 const component=new Function('questionOptionsComponent','Vue','render','window','sessionStorage','location','setInterval','clearInterval','PracticeWorkbench','history','CustomEvent',code)(
  questionOptionsComponent,{...Vue,vModelText:{beforeMount:(e,{value})=>e.props.value=value,beforeUpdate:(e,{value})=>e.props.value=value},vModelSelect:{},vModelCheckbox:{},vModelRadio:{}},s=>s,window,sessionStorage,{search:'',pathname:extraProps.path||'/review'},fn=>{interval=fn;return 1},()=>{interval=null},{render:()=>Vue.h('div',{class:'practice-embedded-stub'})},{replaceState(){}},class {constructor(name,options){this.name=name;this.detail=options?.detail}})
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const root=node('root'),app=renderer.createApp(component,{api,user:{role,account_id:1,profile_id:1},...extraProps})
 app.mount(root)
 const flush=async()=>{for(let i=0;i<60;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))]
 const text=e=>e.text+(e.props.innerHTML||'')+e.children.map(text).join('')
 const button=s=>all(e=>e.type==='button'&&text(e).includes(s))[0]
 return {root,all,text,button,flush,tick:()=>interval?.(),unmount:()=>app.unmount()}
}

