// Transport and response rules shared by each role's independently owned session.
export function createApiClient({fetch:send=globalThis.fetch,getSession,isCurrent,onUnauthorized,
 onResponse=()=>{},onDetail=()=>{},errorMessage}){
 const check=session=>{if(!isCurrent(session))throw Error('账号或页面已变化，请重新打开页面')}
 return async(path,options={})=>{
  const session=getSession()
  const {responseType,...request}=options
  const body=request.body
  const form=body instanceof FormData||body instanceof URLSearchParams
  const headers={...(session.token?{Authorization:'Bearer '+session.token}:{}),
   ...(body!=null&&!form?{'Content-Type':'application/json'}:{}),
   ...(request.headers instanceof Headers?Object.fromEntries(request.headers):request.headers)}
  const response=await send('/api'+path,{...request,headers,
   body:body!=null&&typeof body==='object'&&!form?JSON.stringify(body):body})
  check(session)
  onResponse(response)
  if(!response.ok){
   let data
   try{data=await response.json()}catch{}
   check(session)
   if(response.status===401)onUnauthorized()
   const detail=data?.detail
   onDetail(detail)
   const message=errorMessage?.(path,response.status,detail)||
    (typeof detail==='string'?detail:detail?.message)||
    (response.status===422?'请检查填写内容':'请求失败，请重试')
   throw Object.assign(Error(message),{status:response.status,detail})
  }
  if(responseType==='stream')return response.body
  let result
  if(response.status===204)result=null
  else if(responseType==='blob')result=await response.blob()
  else{
   try{result=await response.json()}
   catch{check(session);throw Object.assign(Error('响应内容无法读取，请重试'),{status:response.status})}
  }
  check(session)
  return result
 }
}
