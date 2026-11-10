// Regression: PAR-QA-002 - Browser timer methods received the clock object as this.
// Found by /qa on 2026-11-10
// Report: .gstack/qa-reports/qa-report-localhost-parent-2026-11-10.md
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {startStudentActivity} from '../src/studentActivity.js'

test('default clock starts and cleans up with Web IDL timer receiver checks',async()=>{
 const originalSet=globalThis.setInterval,originalClear=globalThis.clearInterval
 const sent=[],listeners=new Map();let tick,cleared=false
 // Window timers accept undefined/global receivers, but reject an unrelated object.
 function checkReceiver(receiver){if(receiver!==undefined&&receiver!==globalThis)throw new TypeError('Illegal invocation')}
 globalThis.setInterval=function(fn,ms){checkReceiver(this);assert.equal(ms,30000);tick=fn;return 42}
 globalThis.clearInterval=function(id){checkReceiver(this);assert.equal(id,42);cleared=true}
 const win={addEventListener:(k,f)=>listeners.set(k,f),removeEventListener:k=>listeners.delete(k)}
 const doc={...win,visibilityState:'visible',hasFocus:()=>true}
 const flush=async()=>{for(let i=0;i<10;i++)await Promise.resolve()}
 let tracker
 try{
  tracker=startStudentActivity(async(path,options)=>{assert.equal(path,'/student/activity');sent.push(options.body.event)},doc,win)
  await flush();assert.deepEqual(sent,['start'])
  tick();await flush();assert.deepEqual(sent,['start','heartbeat'])
  doc.visibilityState='hidden';listeners.get('visibilitychange')();await flush()
  assert.deepEqual(sent,['start','heartbeat','pause'])
  tracker.stop();assert.equal(cleared,true);assert.equal(listeners.size,0)
  tick();await flush();assert.deepEqual(sent,['start','heartbeat','pause'])
 }finally{tracker?.stop();globalThis.setInterval=originalSet;globalThis.clearInterval=originalClear}
})
