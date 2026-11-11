import {createApiClient} from '../src/apiClient.js'
// Regression: PAR-QA-003 - Message details replaced the filtered list in history.
// Found by /qa on 2026-11-10
// Report: .gstack/qa-reports/qa-report-localhost-parent-2026-11-10.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {parse,compileScript} from '@vue/compiler-sfc'
import * as Vue from 'vue'
import {parentRoute,parentNext} from '../src/parentRoutes.js'

async function mountParent(){
 const path='/parent/messages?child_id=1&unread=1',entries=[path],listeners={};let index=0
 const location={pathname:'/parent/messages',search:'?child_id=1&unread=1'}
 const update=path=>{const u=new URL(path,'http://fixture');location.pathname=u.pathname;location.search=u.search}
 const history={pushState(s,t,path){entries.splice(index+1);entries.push(path);index++;update(path)},replaceState(s,t,path){entries[index]=path;update(path)},go(delta){index+=delta;update(entries[index]);listeners.popstate()},get length(){return entries.length}}
 const window={scrollTo(){},addEventListener:(k,f)=>listeners[k]=f,removeEventListener:k=>delete listeners[k]}
 const document={visibilityState:'visible',addEventListener(){},removeEventListener(){}}
 const storage={getItem:()=> 'test-token',setItem(){},removeItem(){}}
 const fetch=async path=>({ok:true,status:200,headers:{get:()=>null},json:async()=>path==='/api/auth/me'?{role:'parent',account_id:1}:path==='/api/parent/children'?{items:[{student_id:1,name:'合成学生',access_epoch:1}]}:{global_unread:1}})
 const {descriptor}=parse(readFileSync(new URL('../src/ParentApp.vue',import.meta.url),'utf8'))
 let code=compileScript(descriptor,{id:'parent-history',inlineTemplate:true,templateOptions:{compilerOptions:{hoistStatic:false}}}).content
 code=code.replace(/import\s*\{([^}]+)\}\s*from\s*['"]vue['"]/g,(_,s)=>`const {${s.replace(/\s+as\s+/g,':')}}=Vue`).replace(/import[^\n]+from[^\n]+/g,'').replace(/import\s+['"][^'"\n]+['"]/g,'').replace('export default','return')
 const stub={render:()=>Vue.h('div')}
 const notifications={props:['initialChild','initialUnread','initialMessage'],emits:['detail'],setup(p,{emit}){return ()=>Vue.h('div',{},[Vue.h('span',{},`${p.initialChild}:${p.initialUnread}:${p.initialMessage||''}`),Vue.h('button',{onClick:()=>emit('detail',7)},'打开消息'),Vue.h('button',{onClick:()=>emit('detail',null)},'返回列表')])}}
 const component=new Function('createApiClient','Vue','parentRoute','parentNext','ParentLearning','ParentChat','NotificationCenter','FamilyConnect','sessionStorage','location','history','window','document','fetch','setInterval','clearInterval',code)(createApiClient,{...Vue,vModelText:{},vModelSelect:{}},parentRoute,parentNext,stub,stub,notifications,stub,storage,location,history,window,document,fetch,()=>1,()=>{})
 const node=(type,text='')=>({type,text,props:{},children:[],parent:null})
 const detach=e=>{if(e.parent){const c=e.parent.children;c.splice(c.indexOf(e),1);e.parent=null}}
 const renderer=Vue.createRenderer({createElement:t=>node(t),createText:t=>node('#text',t),createComment:t=>node('#comment',t),setText:(e,t)=>e.text=t,setElementText:(e,t)=>{e.text=t;e.children=[]},patchProp:(e,k,p,n)=>e.props[k]=n,insert:(e,p,a)=>{detach(e);e.parent=p;const i=a?p.children.indexOf(a):-1;if(i<0)p.children.push(e);else p.children.splice(i,0,e)},remove:detach,parentNode:e=>e.parent,nextSibling:e=>e.parent?.children[e.parent.children.indexOf(e)+1]})
 const root=node('root'),app=renderer.createApp(component);app.mount(root)
 const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();await Vue.nextTick()};await flush()
 const all=(fn,e=root)=>[...(fn(e)?[e]:[]),...e.children.flatMap(c=>all(fn,c))],text=e=>e.text+e.children.map(text).join('')
 return {root,text,history,location,flush,button:s=>all(e=>e.type==='button'&&text(e)===s)[0],unmount:()=>app.unmount()}
}

test('opening a message preserves filtered list for Back and restores detail on Forward',async()=>{
 const ui=await mountParent()
 try{
  ui.button('打开消息').props.onClick();await ui.flush()
  assert.equal(ui.location.search,'?child_id=1&unread=1&message_id=7');assert.equal(ui.history.length,2)
  ui.button('打开消息').props.onClick();await ui.flush();assert.equal(ui.history.length,2)
  ui.history.go(-1);await ui.flush();assert.equal(ui.location.search,'?child_id=1&unread=1');assert.match(ui.text(ui.root),/1:true:/)
  ui.history.go(1);await ui.flush();assert.equal(ui.location.search,'?child_id=1&unread=1&message_id=7');assert.match(ui.text(ui.root),/1:true:7/)
  ui.button('返回列表').props.onClick();await ui.flush();assert.equal(ui.location.search,'?child_id=1&unread=1');assert.equal(ui.history.length,2)
 }finally{ui.unmount()}
})
