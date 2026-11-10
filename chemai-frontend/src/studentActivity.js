// Activity is an estimate of visible, recently interactive platform time only.
export function startStudentActivity(api,doc=document,win=window,clock={now:()=>Date.now(),set:(fn,ms)=>setInterval(fn,ms),clear:id=>clearInterval(id)}){
 let stopped=false,lastInteraction=clock.now(),visible=false,pending=false,queued=null
 const active=()=>doc.visibilityState!=='hidden'&&(!doc.hasFocus||doc.hasFocus())&&clock.now()-lastInteraction<=60000
 async function send(event){if(stopped)return;if(pending){queued=event;return}pending=true;try{await api('/student/activity',{method:'POST',body:{event},keepalive:event==='pause'})}catch{}finally{pending=false;if(queued&&!stopped){const next=queued;queued=null;send(next)}}}
 function tick(){const next=active();if(next){send(visible?'heartbeat':'start')}else if(visible)send('pause');visible=next}
 function interact(){lastInteraction=clock.now();if(!visible)tick()}
 function hide(){if(doc.visibilityState==='hidden'||(doc.hasFocus&&!doc.hasFocus())){if(visible)send('pause');visible=false}else tick()}
 const events=['pointerdown','keydown','scroll','touchstart']
 for(const e of events)win.addEventListener(e,interact,{passive:true})
 doc.addEventListener('visibilitychange',hide);win.addEventListener('blur',hide);win.addEventListener('focus',interact)
 const timer=clock.set(tick,30000);tick()
 return {stop(){if(stopped)return;if(visible)send('pause');stopped=true;clock.clear(timer);for(const e of events)win.removeEventListener(e,interact);doc.removeEventListener('visibilitychange',hide);win.removeEventListener('blur',hide);win.removeEventListener('focus',interact)}}
}
