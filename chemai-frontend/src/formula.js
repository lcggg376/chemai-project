import katex from 'katex'
import 'katex/contrib/mhchem'
const escape = s => String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
export function render(text) {
  return String(text || '').split(/(\$[^$\n]+\$)/g).map(s =>
    s.startsWith('$') && s.endsWith('$')
      ? katex.renderToString(s.slice(1,-1), {throwOnError:false,trust:false,strict:'warn'})
      : escape(s)
  ).join('')
}
