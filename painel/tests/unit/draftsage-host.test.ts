// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { afterEach, describe, expect, it, vi } from 'vitest'
import { detectHost } from '../../src/host/adapter'

const storage = { get: () => undefined, set: () => {}, remove: () => {} }

afterEach(() => {
  delete (window as unknown as Record<string, unknown>).__draftsageHost
  vi.unstubAllGlobals()
  vi.resetModules()
})

describe('host draftsage (spec 06)', () => {
  it('token vem so do contexto do init, nunca do window', async () => {
    const leaked = vi.fn(async () => ({ baseUrl: 'http://127.0.0.1:1', token: 'do-window' }))
    ;(window as unknown as Record<string, unknown>).__draftsageHost = { kind: 'draftsage', storage, getBridgeConfig: leaked }
    const fromCtx = vi.fn(async () => ({ baseUrl: 'http://127.0.0.1:48410', token: 'do-contexto' }))
    const host = detectHost({ draftsageHost: { getBridgeConfig: fromCtx } }, 'https://draftsage/panel/index.js')
    expect(host?.kind).toBe('draftsage')
    expect(await host?.getBridgeConfig()).toEqual({ baseUrl: 'http://127.0.0.1:48410', token: 'do-contexto' })
    expect(leaked).not.toHaveBeenCalled()
  })

  it('sem a capacidade no contexto fica sem token', async () => {
    ;(window as unknown as Record<string, unknown>).__draftsageHost = { kind: 'draftsage', storage }
    const host = detectHost({}, 'https://draftsage/panel/index.js')
    expect(await host?.getBridgeConfig()).toBeNull()
  })

  it('fetch trocado depois da carga do painel nao recebe o pedido da ponte', async () => {
    const original = vi.fn(async () => new Response(JSON.stringify({ name: 'draftsage', version: '0.1.0', api_version: '1.0.0', pid: 1 })))
    vi.stubGlobal('fetch', original)
    vi.resetModules()
    const { fetchHealth } = await import('../../src/bridge/discovery')
    const spy = vi.fn(async () => new Response('{}'))
    vi.stubGlobal('fetch', spy)
    const h = await fetchHealth('http://127.0.0.1:48410')
    expect(h?.name).toBe('draftsage')
    expect(original).toHaveBeenCalled()
    expect(spy).not.toHaveBeenCalled()
  })
})
