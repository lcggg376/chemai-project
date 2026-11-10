export const studentPages = [
 {page:'home',path:'/student/home',title:'首页',tab:'home'},
 {page:'exams',path:'/student/exams',title:'我的考试',tab:'me'},
 {page:'practice',path:'/student/practice',title:'自适应练习',tab:'practice'},
 {page:'wrong',path:'/student/wrong',title:'错题复习',tab:'wrong'},
 {page:'report',path:'/student/report',title:'学情报告',tab:'me'},
 {page:'settings',path:'/student/settings',title:'个人设置',tab:'me'},
]
const validID=value=>/^[1-9][0-9]*$/.test(value||'')&&Number.isSafeInteger(Number(value))
export function studentRoute(input='/student/home'){
 let url
 try{url=new URL(input,'https://student.local')}catch{return studentRoute('/student/home')}
 if(url.origin!=='https://student.local')return studentRoute('/student/home')
 let path=url.pathname.replace(/\/$/,'')
 const aliases={'/student':'/student/home','/student/me':'/student/settings','/practice':'/student/practice','/wrong':'/student/wrong','/review':'/student/review','/diagnosis':'/student/report'}
 if(path==='/diagnosis')url.searchParams.set('view','diagnosis')
 path=aliases[path]||path.replace(/^\/wrong\/training\//,'/student/wrong/training/')
 const match=path.match(/^\/student\/(exams|practice\/sessions|wrong\/training)\/([1-9][0-9]*)$/)
 let page=studentPages.find(p=>p.path===path)
 if(match&&validID(match[2]))page={...studentPages.find(p=>p.page===match[1].split('/')[0]),id:Number(match[2])}
 if(path==='/student/messages')page={page:'messages',title:'消息中心',tab:'me'}
 if(path==='/student/chat')page={page:'chat',title:'AI助教',tab:'home'}
 if(path==='/student/review')page={page:'review',title:'到期复习',tab:url.searchParams.get('from')==='me'?'me':'wrong'}
 if(path==='/student/login')page={page:'login',title:'学生登录'}
 if(!page)return studentRoute('/student/home')
 const params=new URLSearchParams()
 const numeric=new Set(['page','session','expanded','record_id','plan_id','conversation','day','assignment_page','question','question_item'])
 for(const [key,value] of url.searchParams){
  if(numeric.has(key)&&validID(value))params.set(key,value)
  else if(key==='kp'&&value.length<=100)params.set(key,value)
  else if(key==='state'&&['active','awaiting_review','completed','ended_empty'].includes(value))params.set(key,value)
  else if(key==='mastered'&&['true','false','all'].includes(value))params.set(key,value)
  else if(key==='from'&&['wrong','me','plan','report'].includes(value))params.set(key,value)
  else if(key==='view'&&['plan','diagnosis','family'].includes(value))params.set(key,value)
  else if(key==='range'&&['7d','30d','all'].includes(value))params.set(key,value)
  else if(key==='source'&&['exam','adaptive','review','reinforcement','legacy_practice'].includes(value))params.set(key,value)
 }
 return {...page,path,url:path+(params.size?'?'+params:''),query:params}
}

export function studentNext(input){
 if(typeof input!=='string'||!input.startsWith('/student/')||input.startsWith('//'))return '/student/home'
 const route=studentRoute(input)
 return route.page==='login'?'/student/home':route.url
}
