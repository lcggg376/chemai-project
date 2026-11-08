const cleanups = new WeakMap()

export function containDialogFocus(dialog, opener = dialog.ownerDocument.activeElement) {
  const doc = dialog.ownerDocument
  dialog.tabIndex = -1
  const controls = () => [...dialog.querySelectorAll('button,[href],input,select,textarea,[tabindex]')]
    .filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length)
  const focusFirst = () => (controls()[0] || dialog).focus()
  const onFocus = event => { if (!dialog.contains(event.target)) focusFirst() }
  const onKey = event => {
    if (event.key !== 'Tab') return
    const items = controls(), first = items[0], last = items.at(-1)
    if (!first || doc.activeElement === dialog || (event.shiftKey ? doc.activeElement === first : doc.activeElement === last)) {
      event.preventDefault()
      ;(event.shiftKey ? last || dialog : first || dialog).focus()
    }
  }
  doc.addEventListener('focusin', onFocus)
  dialog.addEventListener('keydown', onKey)
  focusFirst()
  return () => {
    doc.removeEventListener('focusin', onFocus)
    dialog.removeEventListener('keydown', onKey)
    if (!opener?.isConnected) return
    if (!opener.matches(':disabled')) { opener.focus(); return }
    // Saving can close the dialog before its refresh finishes. Restore focus
    // when the trigger becomes enabled, or stop if navigation removes it.
    const Observer = doc.defaultView?.MutationObserver
    if (!Observer) return
    const observer = new Observer(() => {
      if (!opener.isConnected) { observer.disconnect(); return }
      if (!opener.matches(':disabled')) { observer.disconnect(); opener.focus() }
    })
    observer.observe(doc.documentElement, {subtree:true, childList:true, attributes:true, attributeFilter:['disabled']})
  }
}

export const dialogFocus = {
  mounted(dialog, binding) { cleanups.set(dialog, containDialogFocus(dialog, binding?.value || undefined)) },
  beforeUnmount(dialog) { cleanups.get(dialog)?.(); cleanups.delete(dialog) },
}
