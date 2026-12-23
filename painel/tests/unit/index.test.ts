// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

type Cb = (e: { data: unknown; uri: string; eventType: string }) => void

function fakePengu() {
  const observers: Record<string, Cb[]> = {}
  const store = new Map<string, unknown>()
  const w = window as unknown as Record<string, unknown>
  w.Pengu = { version: '1.1.6' }
  w.DataStore = { get: (k: string) => store.get(k), set: (k: string, v: unknown) => store.set(k, v), remove: (k: string) => store.delete(k) }
  const context = {
    socket: {
      observe(uri: string, cb: Cb) {
        ;(observers[uri] ??= []).push(cb)
        return { disconnect() {} }
      },
    },
    rcp: {},
    meta: { name: 'draftsage' },
  }
  const emit = (uri: string, data: unknown) => observers[uri]?.forEach((cb) => cb({ data, uri, eventType: 'Update' }))
  return { context, emit, store }
}

beforeEach(() => {
  vi.resetModules()
  document.body.innerHTML = ''
  const w = window as unknown as Record<string, unknown>
  delete w.__draftsagePanelLoaded
  delete w.Pengu
  delete w.DataStore
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      if (String(url) === '/lol-gameflow/v1/gameflow-phase') return new Response('"Lobby"', { status: 200 })
      throw new TypeError('connection refused')
    }),
  )
  vi.spyOn(console, 'info').mockImplementation(() => {})
  vi.spyOn(console, 'warn').mockImplementation(() => {})
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('bootstrap do plugin', () => {
  it('init + load montam o indicador num shadow root', async () => {
    const { context } = fakePengu()
    const mod = await import('../../src/index')
    mod.init(context)
    mod.load()
    const el = document.getElementById('draftsage-floating')
    expect(el?.shadowRoot?.querySelector('.pill')).toBeTruthy()
    expect((window as unknown as Record<string, unknown>).__draftsagePanelLoaded).toEqual({ version: '0.1.0', host: 'pengu' })
  })

  it('segunda carga do modulo nao duplica views (CA-13)', async () => {
    const { context } = fakePengu()
    const a = await import('../../src/index')
    a.init(context)
    a.load()
    vi.resetModules()
    const b = await import('../../src/index')
    expect(b).not.toBe(a)
    b.init(context)
    b.load()
    expect(document.querySelectorAll('[id^="draftsage-"]')).toHaveLength(1)
  })

  it('InProgress desmonta tudo e volta depois (CA-11)', async () => {
    const { context, emit } = fakePengu()
    const mod = await import('../../src/index')
    mod.init(context)
    mod.load()
    expect(document.querySelectorAll('[id^="draftsage-"]')).toHaveLength(1)
    emit('/lol-gameflow/v1/gameflow-phase', 'InProgress')
    expect(document.querySelectorAll('[id^="draftsage-"]')).toHaveLength(0)
    emit('/lol-gameflow/v1/gameflow-phase', 'EndOfGame')
    expect(document.querySelectorAll('[id^="draftsage-"]')).toHaveLength(1)
  })

  it('sem host conhecido nao faz nada', async () => {
    const mod = await import('../../src/index')
    vi.spyOn(console, 'error').mockImplementation(() => {})
    mod.init({})
    mod.load()
    expect(document.querySelectorAll('[id^="draftsage-"]')).toHaveLength(0)
  })
})
