const id=value=>/^[1-9][0-9]*$/.test(value||'')&&Number.isSafeInteger(Number(value))
const pages={overview:'概览',report:'学习报告',messages:'消息',bindings:'家庭授权',login:'家长登录',register:'邀请码注册'}
export function parentRoute(input='/parent/overview'){
 let u;try{u=new URL(input,'https://parent.local')}catch{return parentRoute()}
 if(u.origin!=='https://parent.local')return parentRoute()
 const page=u.pathname.replace(/\/$/,'').split('/')[2]||'overview'
 if(!pages[page]||!/^\/parent(?:\/[a-z]+)?\/?$/.test(u.pathname))return parentRoute()
 const q=new URLSearchParams()
 for(const [k,v] of u.searchParams){
  if(['child_id','message_id','conversation_id','assistant_child_id'].includes(k)&&id(v))q.set(k,v)
  else if(k==='week_start'&&/^20\d{2}-\d{2}-\d{2}$/.test(v))q.set(k,v)
  else if(k==='panel'&&v==='assistant')q.set(k,v)
  else if(k==='unread'&&v==='1')q.set(k,v)
 }
 return {page,title:pages[page],query:q,url:'/parent/'+page+(q.size?'?'+q:'')}
}
export function parentNext(input){
 if(typeof input!=='string'||!input.startsWith('/parent/')||input.startsWith('//'))return '/parent/overview'
 const r=parentRoute(input)
 return ['login','register'].includes(r.page)?'/parent/overview':r.url
}
