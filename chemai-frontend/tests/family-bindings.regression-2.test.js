import {test} from 'node:test'
import assert from 'node:assert/strict'
import {mountPractice} from './practice-harness.js'

for(const component of ['FamilyConnect','StudentSettings']){
 test(`${component}: loading and failure do not claim an empty binding list; retry recovers`,async()=>{
  let reject,calls=0
  const pending=new Promise((_,fail)=>reject=fail)
  const api=async path=>{
   if(path==='/student/home')return {completed_sessions:0,learning_days:0}
   calls++
   if(calls===1)return pending
   return {items:[{binding_id:1,name:'验收家长',status:'active'}]}
  }
  const view=await mountPractice(api,'parent','',component)
  try{
   assert.match(view.text(view.root),/正在加载授权关系/)
   assert.doesNotMatch(view.text(view.root),/尚未绑定/)
   reject(Error('授权列表读取失败'));await view.flush()
   assert.match(view.text(view.root),/授权列表读取失败/)
   assert.doesNotMatch(view.text(view.root),/尚未绑定/)
   await view.button('重试加载授权关系').props.onClick();await view.flush()
   assert.match(view.text(view.root),/验收家长/)
   assert.doesNotMatch(view.text(view.root),/授权列表读取失败|正在加载授权关系|尚未绑定/)
  }finally{view.unmount()}
 })
 test(`${component}: a successful empty result alone shows the empty state`,async()=>{
  const view=await mountPractice(async path=>path==='/student/home'?{}:{items:[]},'parent','',component)
  try{assert.match(view.text(view.root),/尚未绑定/);assert.doesNotMatch(view.text(view.root),/正在加载授权关系/)}finally{view.unmount()}
 })
}
