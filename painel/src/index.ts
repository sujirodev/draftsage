// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { effect } from '@preact/signals'
import { h } from 'preact'
import { BridgeClient, CLIENT_VERSION } from './bridge/client'
import { discover } from './bridge/discovery'
import { detectHost, type HostAdapter, type PluginContext } from './host/adapter'
import { log } from './log'
import { screenFor } from './router/screens'
import {
  applyEvent,
  applySnapshot,
  applyWelcome,
  invalidCount,
  lcuPhase,
  loadFeatures,
  phase,
  pushToast,
  replay,
  setNotifier,
  status,
  toasts,
} from './state/store'
import { mountShadow } from './ui/mount'
import { FloatingPanel } from './ui/status/FloatingPanel'
import { ToastStack } from './ui/toast/ToastStack'

type Win = Window & { __draftsagePanelLoaded?: { version: string; host: string } }

let host: HostAdapter | null = null
let started = false

export function init(context: PluginContext): void {
  const w = window as Win
  if (w.__draftsagePanelLoaded) {
    log.warn('painel ja carregado neste renderer, ignorando segunda carga', w.__draftsagePanelLoaded)
    return
  }
  host = detectHost(context ?? {}, import.meta.url)
  if (!host) {
    log.error('host nao reconhecido (nem Pengu nem draftsage)')
    return
  }
  w.__draftsagePanelLoaded = { version: CLIENT_VERSION, host: host.kind }
  log.info('init', { version: CLIENT_VERSION, host: host.kind })
}

export function load(): void {
  if (!host || started) return
  started = true
  try {
    start(host)
  } catch (e) {
    log.error('falha ao iniciar', e)
  }
}

export default load

function start(ha: HostAdapter): BridgeClient {
  // Toasts renderizados pelo proprio painel: o Toast do Pengu some sozinho, e erro precisa ficar.
  const notify = pushToast
  setNotifier(notify)

  const setPhase = (v: unknown) => {
    if (typeof v === 'string') lcuPhase.value = v
  }
  ha.observeLcu('/lol-gameflow/v1/gameflow-phase', (e) => setPhase(e.data))
  ha.lcuFetch('/lol-gameflow/v1/gameflow-phase').then(setPhase, (e) => log.warn('fase inicial', e))

  const client = new BridgeClient({
    discover: () => discover(ha),
    handlers: {
      onStatus(s) {
        status.value = s
        log.info('daemon', s)
      },
      onWelcome(w) {
        applyWelcome(w)
        loadFeatures(client).catch((e) => log.warn('GET /v1/features', e))
      },
      onSnapshot: applySnapshot,
      onEvent: applyEvent,
      onInvalid(raw) {
        invalidCount.value++
        log.debug('mensagem do daemon fora do schema descartada', typeof raw)
      },
    },
  })
  client.start()

  let unmount: (() => void) | null = null
  effect(() => {
    const hidden = screenFor(phase.value) === 'hidden' && !replay.value
    if (hidden && unmount) {
      unmount()
      unmount = null
    } else if (!hidden && !unmount) {
      unmount = mountShadow('floating', h(FloatingPanel, { api: client, host: ha, notify }))
    }
  })
  // Pilha de toasts fica fora do painel flutuante: avisa tambem em Reconnect e em partida.
  let unmountToasts: (() => void) | null = null
  effect(() => {
    const any = toasts.value.length > 0
    if (!any && unmountToasts) {
      unmountToasts()
      unmountToasts = null
    } else if (any && !unmountToasts) {
      unmountToasts = mountShadow('toasts', h(ToastStack, {}))
    }
  })
  return client
}
