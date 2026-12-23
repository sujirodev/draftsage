// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { type ComponentChild, render } from 'preact'
import { log } from '../log'
import css from './theme.css?inline'

// O client as vezes recria nos do body (o clone vem sem shadow root). Guardamos o nosso elemento
// e, num MutationObserver com throttle por rAF, recolocamos o original se ele sair do DOM.
export function mountShadow(slot: string, vnode: ComponentChild, parent: HTMLElement = document.body): () => void {
  const id = `draftsage-${slot}`
  document.getElementById(id)?.remove()
  const el = document.createElement('div')
  el.id = id
  const root = el.attachShadow({ mode: 'open' })
  try {
    const sheet = new CSSStyleSheet()
    sheet.replaceSync(css)
    root.adoptedStyleSheets = [sheet]
  } catch {
    const style = document.createElement('style')
    style.textContent = css
    root.appendChild(style)
  }
  parent.appendChild(el)
  render(vnode, root)

  let scheduled = false
  const check = () => {
    scheduled = false
    if (el.isConnected && document.getElementById(id) === el) return
    for (const other of document.querySelectorAll(`#${id}`)) if (other !== el) other.remove()
    if (!el.isConnected) (document.body ?? parent).appendChild(el)
    log.debug('view reinjetada', id)
  }
  const observer = new MutationObserver(() => {
    if (scheduled) return
    scheduled = true
    requestAnimationFrame(check)
  })
  observer.observe(document.documentElement, { childList: true, subtree: true })

  return () => {
    observer.disconnect()
    render(null, root)
    el.remove()
  }
}
