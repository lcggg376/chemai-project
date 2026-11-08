import {test} from 'node:test'
import assert from 'node:assert/strict'
import {dialogFocus} from '../src/dialogFocus.js'

// Regression: ISSUE-003 — bank dialogs left keyboard focus on the background.
// Found by /qa on 2026-11-07
// Report: .gstack/qa-reports/qa-report-localhost-exam-banks-2026-11-07.md
function fixture(){
  const listeners=new Map(),observers=[]
  const doc={documentElement:{},addEventListener:(name,fn)=>listeners.set(name,fn),removeEventListener:name=>listeners.delete(name)}
  const node=(name,disabled=false,visible=true)=>({
    name,disabled,isConnected:true,tabIndex:0,
    matches(){return this.disabled},getClientRects:()=>visible?[{}]:[],
    focus(){doc.activeElement=this;listeners.get('focusin')?.({target:this})},
  })
  const opener=node('create'),first=node('name'),hidden=node('hidden',false,false),disabled=node('disabled',true),last=node('save')
  const controls=[first,hidden,disabled,last],keys=new Map()
  const dialog={ownerDocument:doc,tabIndex:0,querySelectorAll:()=>controls,contains:el=>el===dialog||controls.includes(el),
    addEventListener:(name,fn)=>keys.set(name,fn),removeEventListener:name=>keys.delete(name),
    focus(){doc.activeElement=this;listeners.get('focusin')?.({target:this})},
  }
  doc.activeElement=opener
  doc.defaultView={MutationObserver:class{
    constructor(callback){this.callback=callback;this.disconnected=false;observers.push(this)}
    observe(target,options){this.target=target;this.options=options}
    disconnect(){this.disconnected=true}
  }}
  const tab=shiftKey=>{let prevented=false;keys.get('keydown')({key:'Tab',shiftKey,preventDefault(){prevented=true}});return prevented}
  return {doc,dialog,opener,first,last,controls,listeners,keys,observers,tab}
}

test('opening a dialog moves focus inside; Tab wraps and closing restores the trigger',()=>{
  const f=fixture()
  dialogFocus.mounted(f.dialog)
  assert.equal(f.doc.activeElement,f.first)
  assert.equal(f.tab(true),true)
  assert.equal(f.doc.activeElement,f.last)
  assert.equal(f.tab(false),true)
  assert.equal(f.doc.activeElement,f.first)
  f.opener.focus()
  assert.equal(f.doc.activeElement,f.first,'background focus must return to the active dialog')
  dialogFocus.beforeUnmount(f.dialog)
  assert.equal(f.doc.activeElement,f.opener)
  assert.equal(f.listeners.size,0)
  assert.equal(f.keys.size,0)
})

test('an in-flight save keeps focus contained with every control disabled, then restores it',()=>{
  const f=fixture()
  f.controls.forEach(el=>el.disabled=true)
  dialogFocus.mounted(f.dialog)
  assert.equal(f.doc.activeElement,f.dialog)
  assert.equal(f.tab(false),true)
  assert.equal(f.doc.activeElement,f.dialog)
  f.opener.disabled=true
  dialogFocus.beforeUnmount(f.dialog)
  assert.equal(f.observers.length,1)
  assert.equal(f.observers[0].options.attributeFilter[0],'disabled')
  f.opener.disabled=false
  f.observers[0].callback()
  assert.equal(f.doc.activeElement,f.opener)
  assert.equal(f.observers[0].disconnected,true)
})

test('restoration stops when navigation removes a disabled trigger',()=>{
  const f=fixture()
  dialogFocus.mounted(f.dialog)
  f.opener.disabled=true
  dialogFocus.beforeUnmount(f.dialog)
  f.opener.isConnected=false
  f.observers[0].callback()
  assert.equal(f.observers[0].disconnected,true)
  assert.notEqual(f.doc.activeElement,f.opener)
})

test('async dialog restores the explicit trigger even after disabling it blurred focus',()=>{
  const f=fixture()
  f.doc.activeElement={name:'body'}
  dialogFocus.mounted(f.dialog,{value:f.opener})
  assert.equal(f.doc.activeElement,f.first)
  dialogFocus.beforeUnmount(f.dialog)
  assert.equal(f.doc.activeElement,f.opener)
})
