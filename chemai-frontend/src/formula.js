import katex from 'katex'
import 'katex/contrib/mhchem'
import MarkdownIt from 'markdown-it'
const escape = s => String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
function mathAt(source, start) {
  const open = ['$$', '\\[', '\\(', '$'].find(d => source.startsWith(d, start))
  if (!open || (open === '$' && (source[start-1] === '$' || /\s/.test(source[start+1] || ' ')))) return null
  const close = ({'$$':'$$','\\[':'\\]','\\(':'\\)','$':'$'})[open]
  const from = start + open.length
  for(let end = source.indexOf(close, from); end >= 0; end = source.indexOf(close, end+close.length)) {
    let slashes=0
    for(let i=end-1;i>=0&&source[i]==='\\';i--) slashes++
    if(slashes%2) continue
    const body=source.slice(from,end)
    if(!body.trim() || (open==='$' && (/\n/.test(body)||/\s$/.test(body)||/\d/.test(source[end+1]||'')||source[end+1]==='$'))) return null
    return {body, display:open==='$$'||open==='\\[', end:end+close.length}
  }
  return null
}
function mathHtml(math) {
  try {
    return katex.renderToString(math.body, {displayMode:math.display,throwOnError:true,trust:false,strict:'ignore'})
  } catch {
    return `<code class="math-fallback">${escape(math.body)}</code>`
  }
}

// Existing question rendering stays plain text plus math, never Markdown.
export function render(text) {
  const source=String(text||'')
  let html='', plain='', index=0
  while(index<source.length) {
    if(source[index]==='\\' && (source[index+1]==='\\'||source[index+1]==='$')) {
      plain+=source.slice(index,index+2);index+=2;continue
    }
    const math=mathAt(source,index)
    if(math){html+=escape(plain)+mathHtml(math);plain='';index=math.end}
    else plain+=source[index++]
  }
  return html+escape(plain)
}

const markdown=new MarkdownIt({html:false,linkify:false,typographer:false,breaks:true})
markdown.disable(['link','image','autolink'])
markdown.inline.ruler.before('escape','teaching_math',(state,silent)=>{
  const math=mathAt(state.src,state.pos)
  if(!math) return false
  if(!silent) {
    const token=state.push('teaching_math','',0)
    token.content=math.body;token.meta={display:math.display}
  }
  state.pos=math.end
  return true
})
markdown.renderer.rules.teaching_math=(tokens,index)=>mathHtml({body:tokens[index].content,display:tokens[index].meta.display})
export function renderChat(text) {
  return markdown.render(String(text||''))
}
