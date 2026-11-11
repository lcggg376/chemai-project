// Regression: ISSUE-002 — failed or cancelled messages stayed in a thinking state.
// Found by /qa on 2026-11-11. Report: qa-artifacts/agent-qa-20261111/report.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'

async function mountChat(state, stream){
 const win={addEventListener(){},removeEventListener(){},dispatchEvent(){},confirm:()=>true}
 const location={search:'?conversation=1',pathname:'/student/chat'},history={replaceState(){}}
 win.history=history
 const {descriptor}=parse(readFileSync(new URL('../src/StudentChat.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'chat-qa',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','return')
 const component=new Function('Vue','vDialogFocus','render','readStudentStream','StudentToolCard','window','location','history',code)(
  {...Vue,vModelText:{}},{},x=>x,stream,{render:()=>null},win,location,history)
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const root=node('root')
 const api=async path=>{
  if(path.startsWith('/student/conversations?'))return {items:[],total:0}
  if(path==='/student/capabilities')return {llm:true}
  if(path==='/student/conversations/1')return {conversation_id:1,messages:[{message_id:1,run_id:7,role:'assistant',text:''}],runs:[{run_id:7,state}],event_cursors:{'7':0}}
  if(path.endsWith('/cancel'))return {}
  return {}
 }
 const app=renderer.createApp({render:()=>Vue.h(component,{api,route:{query:new URLSearchParams('conversation=1')}})})
 app.mount(root)
 const flush=async()=>{for(let i=0;i<100;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))]
 const text=e=>e.text+e.children.map(text).join('')
 return {root,all,text,flush,unmount:()=>app.unmount()}
}

test('failed history and live errors do not show an ongoing response',async()=>{
 for(const [state,stream] of [['failed',async()=>{}],['running',async(_,emit)=>emit('error',{event_id:1,state:'failed',message:'安全检查未完成'})]]){
  const ui=await mountChat(state,stream)
  try{assert.match(ui.text(ui.root),/回答未完成。/);assert.doesNotMatch(ui.text(ui.root),/正在思考/)}finally{ui.unmount()}
 }
})

test('cancelled history and a newly stopped run show the stopped state',async()=>{
 for(const state of ['cancelled','running']){
  const ui=await mountChat(state,()=>new Promise(()=>{}))
  try{
   if(state==='running'){
    const stop=ui.all(e=>e.type==='button'&&ui.text(e).includes('停止回答'))[0]
    assert.ok(stop);await stop.props.onClick();await ui.flush()
   }
   assert.match(ui.text(ui.root),/回答已停止。/);assert.doesNotMatch(ui.text(ui.root),/正在思考/)
  }finally{ui.unmount()}
 }
})
