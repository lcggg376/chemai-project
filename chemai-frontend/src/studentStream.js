// SSE parsing must keep UTF-8 and event boundaries across arbitrary chunks.
export async function readStudentStream(stream,onEvent,signal){
 const reader=stream.getReader(),decoder=new TextDecoder();let buffer=''
 const consume=()=>{
  buffer=buffer.replace(/\r\n/g,'\n')
  let end
  while((end=buffer.indexOf('\n\n'))>=0){
   const frame=buffer.slice(0,end);buffer=buffer.slice(end+2)
   const lines=frame.split('\n'),kind=lines.find(x=>x.startsWith('event:'))?.slice(6).trim()||'message'
   const data=lines.filter(x=>x.startsWith('data:')).map(x=>x.slice(5).trimStart()).join('\n')
   const eventID=Number(lines.find(x=>x.startsWith('id:'))?.slice(3).trim())||undefined
   if(data)onEvent(kind,JSON.parse(data),eventID)
  }
 }
 try{while(!signal?.aborted){const {value,done}=await reader.read();if(done){buffer+=decoder.decode();consume();break}buffer+=decoder.decode(value,{stream:true});consume()}}
 finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
