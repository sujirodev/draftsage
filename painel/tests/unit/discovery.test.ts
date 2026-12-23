// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it, vi } from 'vitest'
import { discover } from '../../src/bridge/discovery'
import { readBridgeFile } from '../../src/host/pengu'

const health = (over: Record<string, unknown> = {}) => ({ name: 'draftsage', version: '0.1.0', api_version: '1.0.0', pid: 42, ...over })
const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200 })

describe('readBridgeFile', () => {
  it('le bridge.json relativo ao modulo com cache-busting e no-store', async () => {
    const f = vi.fn(async () => ok({ schema: 1, name: 'draftsage', host: '127.0.0.1', port: 48411, token: 'tk', pid: 42, api_version: '1.0.0' }))
    const b = await readBridgeFile('https://plugins/draftsage/index.js', f as unknown as typeof fetch)
    expect(b).toEqual({ baseUrl: 'http://127.0.0.1:48411', token: 'tk', pid: 42 })
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toMatch(/^https:\/\/plugins\/draftsage\/bridge\.json\?ts=\d+$/)
    expect(init.cache).toBe('no-store')
  })

  it('retorna null para bridge.json invalido', async () => {
    const f = vi.fn(async () => ok({ name: 'outro' }))
    expect(await readBridgeFile('https://plugins/draftsage/index.js', f as unknown as typeof fetch)).toBeNull()
  })
})

describe('discover', () => {
  it('usa a config do host quando o health confere', async () => {
    const f = vi.fn(async (url: string) => (url === 'http://127.0.0.1:48412/v1/health' ? ok(health()) : new Response('', { status: 404 })))
    const d = await discover({ getBridgeConfig: async () => ({ baseUrl: 'http://127.0.0.1:48412', token: 'tk', pid: 42 }) }, f as unknown as typeof fetch)
    expect(d).toMatchObject({ kind: 'ok', baseUrl: 'http://127.0.0.1:48412', token: 'tk' })
  })

  it('cai na varredura de portas sem bridge e marca nao pareado', async () => {
    const f = vi.fn(async (url: string) => {
      if (url === 'http://127.0.0.1:48415/v1/health') return ok(health())
      throw new TypeError('connection refused')
    })
    const d = await discover({ getBridgeConfig: async () => null }, f as unknown as typeof fetch)
    expect(d).toMatchObject({ kind: 'unpaired', baseUrl: 'http://127.0.0.1:48415' })
    expect(f).toHaveBeenCalledTimes(6)
  })

  it('pid diferente do bridge.json invalida a config e varre', async () => {
    const f = vi.fn(async () => ok(health({ pid: 7 })))
    const d = await discover({ getBridgeConfig: async () => ({ baseUrl: 'http://127.0.0.1:48410', token: 'tk', pid: 42 }) }, f as unknown as typeof fetch)
    expect(d.kind).toBe('unpaired')
  })

  it('api major 2 = incompativel (CA-06)', async () => {
    const f = vi.fn(async () => ok(health({ api_version: '2.0.0' })))
    const d = await discover({ getBridgeConfig: async () => ({ baseUrl: 'http://127.0.0.1:48410', token: 'tk' }) }, f as unknown as typeof fetch)
    expect(d.kind).toBe('incompatible')
  })

  it('ignora servidor que nao e o draftsage e retorna offline', async () => {
    const f = vi.fn(async () => ok(health({ name: 'outro' })))
    const d = await discover({ getBridgeConfig: async () => null }, f as unknown as typeof fetch)
    expect(d.kind).toBe('offline')
  })
})
