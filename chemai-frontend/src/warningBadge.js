// The badge reads persisted results only. It never initiates a scan.
export function startWarningBadge({api,update,isTeacher,window:win=window,document:doc=document,
  setInterval:repeat=setInterval,clearInterval:cancel=clearInterval}){
  let alive=true,version=0
  async function refresh(){
    const current=++version
    if(!alive||!isTeacher()||doc.visibilityState==='hidden')return
    try{const result=await api('/warning/summary');if(alive&&current===version&&isTeacher())update({count:result.total,error:false})}
    catch{if(alive&&current===version&&isTeacher())update({count:null,error:true})}
  }
  win.addEventListener('focus',refresh);win.addEventListener('warning-updated',refresh)
  doc.addEventListener('visibilitychange',refresh)
  const timer=repeat(refresh,60000)
  refresh()
  return {refresh,stop(){alive=false;++version;cancel(timer);win.removeEventListener('focus',refresh);win.removeEventListener('warning-updated',refresh);doc.removeEventListener('visibilitychange',refresh)}}
}
