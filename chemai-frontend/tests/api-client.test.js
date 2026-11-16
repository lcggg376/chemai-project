import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createApiClient} from '../src/apiClient.js'

function fixture(send,extras={}){
 let session={token:'fixture-token',version:1},cleared=0
 const api=createApiClient({fetch:send,getSession:()=>session,
  isCurrent:old=>old===session,onUnauthorized:()=>{cleared++;session={token:'',version:session.version+1}},...extras})
 return {api,switch:()=>session={token:'other',version:2},cleared:()=>cleared}
}
const response=(status,data)=>({ok:status<400,status,json:async()=>data})

test('JSON, pre-encoded JSON and browser forms preserve their wire format and credentials',async()=>{
 const sent=[],f=fixture(async(path,options)=>{sent.push({path,...options});return response(200,{ok:true})})
 const form=new FormData();form.set('file','fixture')
 const params=new URLSearchParams({username:'fixture'})
 for(const body of [{value:1},'{"value":2}',form,params])await f.api('/example',{method:'POST',body})
 assert.equal(sent[0].body,'{"value":1}');assert.equal(sent[1].body,'{"value":2}')
 assert.equal(sent[2].body,form);assert.equal(sent[3].body,params)
 for(const item of sent)assert.equal(item.headers.Authorization,'Bearer fixture-token')
 assert.equal(sent[0].headers['Content-Type'],'application/json')
 assert.equal(sent[2].headers['Content-Type'],undefined);assert.equal(sent[3].headers['Content-Type'],undefined)
})
test('non-JSON 401 still clears the current session and exposes the HTTP status',async()=>{
 const f=fixture(async()=>({ok:false,status:401,json:async()=>{throw Error('HTML')}}))
 await assert.rejects(f.api('/auth/me'),error=>error.status===401)
 assert.equal(f.cleared(),1)
})
test('a delayed old-account 401 cannot clear the new account',async()=>{
 let release
 const f=fixture(async()=>({ok:false,status:401,json:()=>new Promise(resolve=>release=resolve)}))
 const pending=f.api('/auth/me');await Promise.resolve();f.switch();release({detail:'expired'})
 await assert.rejects(pending,/账号或页面已变化/);assert.equal(f.cleared(),0)
})
test('account changes during successful JSON or blob decoding discard the old result',async()=>{
 for(const type of ['json','blob']){
  let release
  const f=fixture(async()=>({ok:true,status:200,[type]:()=>new Promise(resolve=>release=resolve)}))
  const pending=f.api('/private',type==='blob'?{responseType:'blob'}:{});await Promise.resolve()
  f.switch();release({private:true});await assert.rejects(pending,/账号或页面已变化/)
 }
})
test('streams and 204 responses do not attempt JSON decoding',async()=>{
 const stream={fixture:true},f=fixture(async()=>({ok:true,status:200,body:stream}))
 assert.equal(await f.api('/events',{responseType:'stream'}),stream)
 assert.equal(await fixture(async()=>response(204)).api('/deleted'),null)
})
test('structured audit errors and role-specific validation messages remain available',async()=>{
 let report
 const f=fixture(async()=>response(409,{detail:{message:'审核阻止',audit_report:{overall:'blocked'}}}),
  {onDetail:detail=>report=detail.audit_report})
 await assert.rejects(f.api('/save'),e=>e.message==='审核阻止'&&e.detail.audit_report.overall==='blocked')
 assert.equal(report.overall,'blocked')
 const custom=fixture(async()=>response(422,{}),{errorMessage:()=> '请核对邀请码'})
 await assert.rejects(custom.api('/register'),/请核对邀请码/)
})
test('malformed successful JSON fails visibly instead of returning a fake empty result',async()=>{
 const f=fixture(async()=>({ok:true,status:200,json:async()=>{throw Error('invalid JSON')}}))
 await assert.rejects(f.api('/private'),/响应内容无法读取/)
})
