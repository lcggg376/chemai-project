import {questionOptionsComponent,questionVisualsStub} from './question-options-harness.js'
import {render} from '../src/formula.js'
import {formulaFieldComponent} from './formula-field-harness.js'
import {workbenchTab,workbenchURL} from '../src/workbenchRoutes.js'
import {createApiClient} from '../src/apiClient.js'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'

// Mount the real SFC with Vue's in-memory renderer. DOM directives and network
// are replaced so component state transitions run without a browser or server.
export async function mountWorkbench(request=async()=>({}),path='/workbench',role='teacher',initialState=null){
  const entries=[{path,state:initialState}];let index=0
  const location={pathname:path},listeners={}
  const history={
    get state(){return entries[index].state},
    pushState(state,unused,path){entries.splice(index+1);entries.push({state,path});index++;location.pathname=path},
    replaceState(state,unused,path){entries[index]={state,path};location.pathname=path},
    go(delta){const next=index+delta;if(next<0||next>=entries.length)return;index=next;location.pathname=entries[index].path;listeners.popstate?.({state:entries[index].state})},
    get length(){return entries.length},
  }
  const storage=new Map([['chemai_token','test-token']])
  const sessionStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)}
  let navigationAllowed=true
  const window={addEventListener:(name,fn)=>{listeners[name]=fn},dispatchEvent:()=>navigationAllowed}
  const fetch=async(path,options)=>{
    let data
    if(path==='/api/auth/me')data={role,username:'QA',account_id:1}
    else if(path.startsWith('/api/banks'))data={items:[{bank_id:1,name:'QA'}],total:1}
    else data=await request(path,options)
    return {ok:true,status:200,json:async()=>data}
  }
  const {descriptor}=parse(readFileSync(new URL('../src/App.vue',import.meta.url),'utf8'))
  let code=compileScript(descriptor,{id:'qa',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
  code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,names)=>`const {${names.replace(/\s+as\s+/g,':')}}=Vue`)
    .replace(/import[^\n]+from[^\n]+/g,'').replace(/import\s+['"][^'"\n]+['"]/g,'').replace('export default','const QuestionOptions=questionOptionsComponent(Vue,QuestionVisuals);return')
  const ocrStub={props:['initialPurpose','embedded'],render(){return Vue.h('div',{class:'ocr-stub','data-purpose':this.initialPurpose,'data-embedded':this.embedded})}}
  const component=new Function('questionOptionsComponent','QuestionVisuals','workbenchTab','workbenchURL','createApiClient','Vue','FormulaField','render','BankManager','DiagnosisWorkbench','PracticeWorkbench','ReviewWorkbench','ExamList','sessionStorage','location','history','window','fetch',code)(
    questionOptionsComponent,questionVisualsStub(Vue),workbenchTab,workbenchURL,createApiClient,{...Vue,defineAsyncComponent:()=>ocrStub,vModelText:{beforeMount:(el,{value})=>el.props.value=value,beforeUpdate:(el,{value})=>el.props.value=value},vModelSelect:{},vModelCheckbox:{}},formulaFieldComponent(Vue),render,{render:()=>Vue.h('div',{class:'bank-stub'})},{render:()=>Vue.h('div',{class:'diagnosis-stub'})},{render:()=>Vue.h('div',{class:'practice-stub'})},{render:()=>Vue.h('div',{class:'review-stub'})},{render:()=>Vue.h('div',{class:'exam-list-stub'})},sessionStorage,location,history,window,fetch)
  const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
  const detach=el=>{if(el.parent){const siblings=el.parent.children;siblings.splice(siblings.indexOf(el),1);el.parent=null}}
  const renderer=Vue.createRenderer({
    createElement:type=>node(type),createText:text=>node('#text',text),createComment:text=>node('#comment',text),
    setText:(el,text)=>el.text=text,setElementText:(el,text)=>{el.text=text;el.children=[]},
    patchProp:(el,key,prev,next)=>el.props[key]=next,
    insert:(el,parent,anchor=null)=>{detach(el);el.parent=parent;const i=anchor?parent.children.indexOf(anchor):-1;if(i<0)parent.children.push(el);else parent.children.splice(i,0,el)},
    remove:detach,parentNode:el=>el.parent,nextSibling:el=>el.parent?.children[el.parent.children.indexOf(el)+1]||null,
  })
  const root=node('root'),app=renderer.createApp(component)
  app.mount(root)
  const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();await Vue.nextTick()}
  await flush()
  const all=(predicate,el=root)=>[...(predicate(el)?[el]:[]),...el.children.flatMap(child=>all(predicate,child))]
  const text=el=>el.text+(el.props.innerHTML||'')+el.children.map(text).join('')
  const button=label=>all(el=>el.type==='button'&&text(el).includes(label))[0]
  return {root,all,text,button,history,location,flush,allowNavigation:value=>navigationAllowed=value,unmount:()=>app.unmount()}
}
