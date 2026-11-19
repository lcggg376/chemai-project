import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'
import {render,renderOCR} from '../src/formula.js'
import {buildOCRPageReview} from '../src/ocrReview.js'

export async function mountOCR(api,options={}){
 const listeners={},win={addEventListener:(n,f)=>listeners[n]=f,removeEventListener:n=>delete listeners[n],confirm:()=>true}
 const location={search:options.search||'',pathname:options.pathname||'/ocr-grading'},history={replaceState(s,unused,url){const parts=url.split('?');location.pathname=parts[0];location.search=parts[1]?'?'+parts[1]:''}}
 const redirects=[];win.location={replace(url){redirects.push(url);const parts=url.split('?');location.pathname=parts[0];location.search=parts[1]?'?'+parts[1]:''}}
 const timers=new Map();let timerId=0
 const revoked=[],url={createObjectURL:()=>`blob:ocr-${++timerId}`,revokeObjectURL:value=>revoked.push(value)}
 const {descriptor}=parse(readFileSync(new URL('../src/OCRWorkbench.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'ocr-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','const QuestionVisuals={render:()=>null},QuestionOptions={render:()=>null},OCRRegionEditor={render:()=>null},OCRPagePreview={render:()=>null},OCRRecognizedContent={render:()=>null};return')
 const stub={render:()=>Vue.h('div',{class:'question-editor-stub'})}
 const component=new Function('Vue','OCRQuestionFields','render','renderOCR','buildOCRPageReview','window','location','history','URL','setTimeout','clearTimeout',code)(
  {...Vue,vModelText:{beforeMount:(e,{value})=>e.props.value=value,beforeUpdate:(e,{value})=>e.props.value=value},vModelSelect:{},vModelCheckbox:{}},stub,render,renderOCR,buildOCRPageReview,win,location,history,url,
  (fn,ms)=>{const id=++timerId;timers.set(id,{fn,ms});return id},id=>timers.delete(id))
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const root=node('root'),app=renderer.createApp({render:()=>Vue.h(component,{api,...options.props})})
 app.mount(root)
 const flush=async()=>{for(let i=0;i<100;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))]
 const text=e=>e.text+e.children.map(text).join('')
 const button=s=>all(e=>e.type==='button'&&text(e).includes(s))[0]
 return {root,all,text,button,flush,win,listeners,location,timers,revoked,redirects,unmount:()=>app.unmount()}
}
