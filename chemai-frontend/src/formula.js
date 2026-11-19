import katex from 'katex'
import 'katex/contrib/mhchem'
import MarkdownIt from 'markdown-it'
const escape = s => String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const elements=new Set('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og'.split(' '))
// Without TeX scripts, all-capital words can be acronyms (CSS2, PHP8).
// Accept only familiar compact spellings or an unambiguous two-letter element.
const plainChemistry=new Set('H2 O2 N2 F2 Cl2 Br2 I2 O3 S8 P4 C60 C70 H2O H2O2 CO2 SO2 SO3 NO2 N2O N2O3 N2O4 N2O5 NH3 CH4 C2H6 C2H4 C2H2 H2S H2SO3 H2SO4 HNO2 HNO3 H3PO4 H2CO3'.split(' '))

// Recognize a complete chemical token, not arbitrary English or algebra. Spaces
// between element letters need OCR-style scripts or a numeric coefficient
// followed by a complete compound (for example "2 H C l").
function chemicalAt(source,start,inMath=false){
 if(/[A-Za-z0-9_\\]/.test(source[start-1]||''))return null
 let pos=start,atoms=0,hasNumber=false,multiLetter=false
 const coefficient=source.slice(pos,pos+500).match(/^(\d+(?:\.\d+)?)([ \t]*)(?=[A-Z])/)
 if(coefficient)pos+=coefficient[0].length
 const tail=source.slice(pos,pos+500)
 const spaced=/^[A-Z][ \t]+[a-z](?:[ \t]|[_^])/.test(tail)||/^[A-Za-z \t]+[_^][ \t]+\{/.test(tail)||!!(coefficient?.[2]&&/^[A-Z][ \t]+[A-Z]/.test(tail))
 function script(){
  const match=source.slice(pos).match(/^[ \t]*(_|\^)[ \t]*(?:\{[ \t]*([0-9]+|[0-9]*[ \t]*[+-])[ \t]*\}|([0-9]+|[+-]))/)
  if(!match)return ''
  const value=(match[2]||match[3]).replace(/[ \t]/g,'')
  if(match[1]==='_'&&!/^\d+$/.test(value)||match[1]==='^'&&!/[+-]$/.test(value))return ''
  pos+=match[0].length;hasNumber=true;return match[1]+'{'+value+'}'
 }
 function sequence(close=''){
  let result=''
  while(pos<source.length&&pos-start<500){
   const before=pos
   if(spaced)while(/[ \t]/.test(source[pos]||''))pos++
   // A following prose word such as "In" must not become another atom just
   // because OCR spacing was enabled for the preceding formula.
   if(!close&&result&&pos>before&&/^[A-Z][a-z](?:[ \t]|$)/.test(source.slice(pos))){pos=before;break}
   if(close&&source[pos]===close){pos++;return result?result:null}
   if(source[pos]==='('||source[pos]==='['){
    const saved={atoms,hasNumber,multiLetter}
    const open=source[pos++],closing=open==='('?')':']',group=sequence(closing)
    if(group===null){({atoms,hasNumber,multiLetter}=saved);pos=before;break}
    result+=open+group+closing
   }else{
    const match=source.slice(pos).match(spaced?/^([A-Z])(?:[ \t]*([a-z]))?/:/^([A-Z])([a-z]?)/)
    if(!match||!elements.has(match[1]+(match[2]||''))){pos=before;break}
    result+=match[1]+(match[2]||'');atoms++;multiLetter||=Boolean(match[2]);pos+=match[0].length
   }
   const count=source.slice(pos).match(/^\d+/)
   if(count){result+='_{'+count[0]+'}';pos+=count[0].length;hasNumber=true}
   const sub=script();result+=sub
   if(sub.startsWith('_'))result+=script()
  }
  return close?null:result
 }
 const body=sequence()
 if(!body||!atoms||!(hasNumber||((inMath||coefficient)&&multiLetter&&atoms>1))||/[A-Za-z0-9_^]/.test(source[pos]||''))return null
 // An isolated B_2 or C_3 can be an algebraic variable, unlike familiar
 // elemental molecules or an explicitly charged ion.
 if(atoms===1&&!multiLetter&&!body.includes('^')&&!plainChemistry.has(body.replace(/_\{(\d+)\}/g,'$1')))return null
 if(!multiLetter&&!/[_^]/.test(source.slice(start,pos))&&!plainChemistry.has(source.slice(start+(coefficient?.[0].length||0),pos)))return null
 return {body:(coefficient?.[1]||'')+'\\mathrm{'+body+'}',end:pos,display:false}
}

function groupEnd(source,start){
 if(source[start]!=='{')return start
 let depth=0
 for(let i=start;i<source.length;i++){
  if(source[i]==='\\'){i++;continue}
  if(source[i]==='{')depth++
  if(source[i]==='}'&&!--depth)return i+1
 }
 return source.length
}
// mhchem owns its molecular notation, but explicit TeX arrows embedded in
// \ce still have ordinary math arguments. Normalize only those arguments.
function normalizeChemicalArrows(source){
 let result='',index=0
 while(index<source.length){
  const command=source.slice(index).match(/^\\[A-Za-z]+/)
  if(!command){result+=source[index++];continue}
  let end=index+command[0].length
  const arrow=/^\\x(?:left|right|leftright|Left|Right|Leftright)arrow$/.test(command[0])
  let prefix=command[0]
  if(arrow){
   const optional=source.slice(end).match(/^[ \t]*\[([^\[\]]*)\]/)
   if(optional){prefix+=optional[0].replace(optional[1],normalizeMath(optional[1]));end+=optional[0].length}
  }
  const spaces=source.slice(end).match(/^[ \t]*/)[0]
  end+=spaces.length;prefix+=spaces
  if(source[end]==='{'){
   const after=groupEnd(source,end)
   const group=source.slice(end,after)
   result+=prefix+(arrow&&group.endsWith('}')?'{'+normalizeMath(group.slice(1,-1))+'}':group)
   index=after
  }else{result+=prefix;index=end}
 }
 return result
}
function normalizeMath(source){
 let result='',index=0
 while(index<source.length){
  if(source[index]==='\\'){
   const command=source.slice(index).match(/^\\[A-Za-z]+/)
   if(command){
    let end=index+command[0].length
    if(command[0]==='\\ce'){
     while(/[ \t]/.test(source[end]||''))end++
     const after=groupEnd(source,end)
     if(source[end]==='{'&&source[after-1]==='}'){
      result+=source.slice(index,end+1)+normalizeChemicalArrows(source.slice(end+1,after-1))+'}'
      index=after;continue
     }
    }
    if(/^\\(?:ce|pu|text|textrm|textit|textbf|operatorname|mathrm|mathit|mathbf|mathsf|mathbb|mathtt|href|url)$/.test(command[0])){
     while(/[ \t]/.test(source[end]||''))end++
     while(source[end]==='{')end=groupEnd(source,end)
    }
    result+=source.slice(index,end);index=end;continue
   }
  }
  const chemical=chemicalAt(source,index,true)
  if(chemical){result+=chemical.body;index=chemical.end}else result+=source[index++]
 }
 return result
}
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
    const html=katex.renderToString(normalizeMath(math.body), {displayMode:math.display,throwOnError:true,trust:false,strict:'ignore'})
    return '<span class="'+(math.display?'math-block':'math-inline')+'">'+html+'</span>'
  } catch {
    return '<span class="math-unavailable" role="img" aria-label="公式格式有误，需修正">〔公式格式有误，请编辑修正〕</span>'
  }
}

// Existing question rendering stays plain text plus explicit/chemical math, never Markdown.
export function render(text) {
  const source=String(text||'')
  let html='', plain='', index=0
  while(index<source.length) {
    if(source[index]==='\\' && (source[index+1]==='\\'||source[index+1]==='$')) {
      plain+=source.slice(index,index+2);index+=2;continue
    }
    const math=mathAt(source,index)||chemicalAt(source,index)
    if(math){html+=escape(plain)+mathHtml(math);plain='';index=math.end}
    else plain+=source[index++]
  }
  return html+escape(plain)
}

// Saved OCR spans retain their evidence-backed boundaries; ordinary prose is
// never treated as HTML or used to infer missing formula content.
export function ocrBlockText(block, formulas) {
  let value=block.text
  const complete=formulas.filter(f=>f.line_id===block.id&&f.status==='complete')
  for(const formula of complete.sort((a,b)=>(b.text_range?.[0]??-1)-(a.text_range?.[0]??-1))) {
    if(formula.text_range) {
      const [start,end]=formula.text_range
      if(value.slice(start,end).includes('$')) continue
      value=value.slice(0,start)+'$'+formula.latex+'$'+value.slice(end)
    } else if(!value.includes('$') && formula.source && value.split(formula.source).length===2) {
      value=value.replace(formula.source,'$'+formula.latex+'$')
    }
  }
  return value
}
export function renderOCR(text, document) {
  if(!document || document.text_override!==null && document.text_override!==undefined ||
     document.blocks.map(b=>b.text).join('\n')!==String(text||'')) return render(text)
  return document.blocks.map(block=>render(ocrBlockText(block,document.formulas))).join('<br>')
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
// Work on parsed text tokens so Markdown code, fenced blocks and existing math
// tokens are never rewritten. Splitting text avoids Markdown interpreting scripts.
markdown.core.ruler.after('inline','chemical_text',state=>{
 for(const block of state.tokens){
  if(block.type!=='inline'||!block.children)continue
  block.children=block.children.flatMap(token=>{
   if(token.type!=='text')return [token]
   const parts=[];let index=0,from=0
   while(index<token.content.length){
    const chemical=chemicalAt(token.content,index)
    if(!chemical){index++;continue}
    if(index>from){const plain=new state.Token('text','',0);plain.content=token.content.slice(from,index);parts.push(plain)}
    const math=new state.Token('teaching_math','',0);math.content=chemical.body;math.meta={display:false};parts.push(math)
    index=chemical.end;from=index
   }
   if(from<token.content.length){const plain=new state.Token('text','',0);plain.content=token.content.slice(from);parts.push(plain)}
   return parts
  })
 }
})
export function renderChat(text) {
  return markdown.render(String(text||''))
}
