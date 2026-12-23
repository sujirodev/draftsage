// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Spike V-01/V-02/V-03: o que o painel consegue a partir de dentro do client.
const HTTP = 'http://127.0.0.1:48410'
const WS = 'ws://127.0.0.1:48411'

const report = { ts: new Date().toISOString() }

async function attempt(name, fn) {
  try {
    report[name] = { ok: true, value: await fn() }
  } catch (e) {
    report[name] = { ok: false, error: String(e && (e.message || e)) }
  }
}

function wsProbe() {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(WS)
    const t = setTimeout(() => reject(new Error('timeout')), 4000)
    ws.onopen = () => ws.send('hello')
    ws.onmessage = (ev) => { clearTimeout(t); ws.close(); resolve(ev.data) }
    ws.onerror = () => { clearTimeout(t); reject(new Error('ws error')) }
  })
}

export async function load() {
  report.env = {
    origin: location.origin,
    href: location.href,
    ua: navigator.userAgent,
    pengu: typeof Pengu !== 'undefined' ? { version: Pengu.version, superPotato: Pengu.superPotato } : null,
    importMetaUrl: import.meta.url,
    cspMeta: [...document.querySelectorAll('meta[http-equiv="Content-Security-Policy"]')].map((m) => m.content),
    isSecureContext: window.isSecureContext,
  }
  await attempt('lcu_relative', async () => (await fetch('/lol-gameflow/v1/gameflow-phase')).json())
  await attempt('http_get', async () => (await fetch(HTTP + '/probe-get')).status)
  await attempt('http_post_auth', async () =>
    (await fetch(HTTP + '/probe-post', {
      method: 'POST',
      headers: { 'content-type': 'application/json', authorization: 'Bearer spike' },
      body: '{"x":1}',
    })).status)
  await attempt('ws', wsProbe)
  await attempt('plugin_fetch', async () => (await fetch(new URL('./index.js', import.meta.url))).status)

  console.log('[draftsage-spike]', report)
  const body = JSON.stringify(report)
  // Se fetch para http for bloqueado, tenta beacon por imagem (conteudo passivo).
  fetch(HTTP + '/report', { method: 'POST', headers: { 'content-type': 'application/json' }, body }).catch(() => {})
  new Image().src = HTTP + '/beacon?r=' + encodeURIComponent(body.slice(0, 1800))
}
