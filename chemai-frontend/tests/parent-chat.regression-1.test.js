// Regression: PAR-QA-001 - Selecting a new chat kept the old conversation in the URL.
// Found by /qa on 2026-11-10
// Report: .gstack/qa-reports/qa-report-localhost-parent-2026-11-10.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'

async function mountChat(initialConversation,onConversation){
 const {descriptor}=parse(readFileSync(new URL('../src/ParentChat.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'parent-chat-test',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace('export default','return')
 const component=new Function('Vue','render','vDialogFocus',code)({...Vue,vModelText:{},vModelSelect:{}},s=>s,{})
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const api=async path=>path.includes('/children/')?{items:[{conversation_id:7,title:'旧对话'}]}:{messages:[{role:'user',text:'旧问题'}],next_before:10,run:null}
 const root=node('root'),app=renderer.createApp(component,{api,studentId:1,childName:'合成学生',initialConversation,onConversation})
 app.mount(root)
 const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))]
 const text=e=>e.text+(e.props.innerHTML||'')+e.children.map(text).join('')
 return {root,all,text,flush,unmount:()=>app.unmount()}
}

test('new chat selection clears route and old pagination, and stays new after reload',async()=>{
 const url=new URL('http://fixture/parent/report?child_id=1&panel=assistant&conversation_id=7')
 const route=id=>id?url.searchParams.set('conversation_id',id):url.searchParams.delete('conversation_id')
 const ui=await mountChat(7,route)
 try{
  assert.match(ui.text(ui.root),/旧问题/)
  assert.equal(ui.all(e=>e.type==='button'&&ui.text(e)==='更早消息').length,1)
  await ui.all(e=>e.type==='select')[0].props.onChange({target:{value:''}});await ui.flush()
  assert.equal(url.searchParams.has('conversation_id'),false)
  assert.doesNotMatch(ui.text(ui.root),/旧问题|更早消息/)
  const fresh=await mountChat(Number(url.searchParams.get('conversation_id'))||undefined,route)
  try{assert.match(fresh.text(fresh.root),/从一个小问题开始/);assert.doesNotMatch(fresh.text(fresh.root),/旧问题/)}finally{fresh.unmount()}
 }finally{ui.unmount()}
})

test('switching to a saved conversation still emits its ID and loads its history',async()=>{
 const selected=[],ui=await mountChat(undefined,id=>selected.push(id))
 try{
  await ui.all(e=>e.type==='select')[0].props.onChange({target:{value:'7'}});await ui.flush()
  assert.deepEqual(selected,[null,7]);assert.match(ui.text(ui.root),/旧问题/)
 }finally{ui.unmount()}
})
