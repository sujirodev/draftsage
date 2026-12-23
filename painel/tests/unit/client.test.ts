// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { backoffDelay, BridgeClient, type BridgeHandlers, SILENCE_MS } from '../../src/bridge/client'
import type { Discovery } from '../../src/bridge/discovery'
import { env, FakeWebSocket, welcome } from '../helpers/fake-ws'

const health = { name: 'draftsage', version: '0.1.0', api_version: '1.0.0', pid: 1 }
const okDisc: Discovery = { kind: 'ok', baseUrl: 'http://127.0.0.1:48410', token: 'segredo-123', health }

function handlers() {
  return {
    onStatus: vi.fn(),
    onWelcome: vi.fn(),
    onSnapshot: vi.fn(),
    onEvent: vi.fn(),
    onInvalid: vi.fn(),
  } satisfies BridgeHandlers
}

function make(discovery: Discovery | (() => Discovery), fetchImpl?: typeof fetch) {
  const h = handlers()
  const c = new BridgeClient({
    discover: async () => (typeof discovery === 'function' ? discovery() : discovery),
    handlers: h,
    WebSocketImpl: FakeWebSocket as unknown as typeof WebSocket,
    fetchImpl: fetchImpl ?? (vi.fn() as unknown as typeof fetch),
    random: () => 0,
  })
  return { c, h }
}

async function connected(fetchImpl?: typeof fetch) {
  const r = make(okDisc, fetchImpl)
  r.c.start()
  await vi.advanceTimersByTimeAsync(0)
  const ws = FakeWebSocket.last()
  ws.open()
  ws.receive(welcome(10))
  return { ...r, ws }
}

beforeEach(() => {
  vi.useFakeTimers()
  FakeWebSocket.instances = []
})
afterEach(() => vi.useRealTimers())

describe('BridgeClient', () => {
  it('envia hello como primeira mensagem e fica online no welcome', async () => {
    const { h, ws } = await connected()
    expect(ws.url).toBe('ws://127.0.0.1:48410/v1/events')
    expect(JSON.parse(ws.sent[0]!)).toEqual({ type: 'hello', token: 'segredo-123', client: 'panel', client_version: '0.1.0', api_version: '1.0.0' })
    expect(ws.sent).toHaveLength(1)
    expect(h.onStatus).toHaveBeenLastCalledWith('online')
    expect(h.onWelcome).toHaveBeenCalledOnce()
  })

  it('aplica eventos em ordem e responde pong ao ping', async () => {
    const { h, ws } = await connected()
    ws.receive(env('state.patch', 1, 11, { slice: 'gameflow', value: { phase: 'Lobby' } }))
    ws.receive(env('ping', 2, 11))
    expect(h.onEvent).toHaveBeenCalledOnce()
    expect(JSON.parse(ws.sent[1]!)).toEqual({ type: 'pong' })
  })

  it('lacuna de seq faz GET /v1/state com Bearer', async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ rev: 20, gameflow: { phase: 'ChampSelect' } }), { status: 200 }))
    const { h, ws } = await connected(f as unknown as typeof fetch)
    ws.receive(env('state.patch', 3, 12, { slice: 'gameflow', value: {} }))
    await vi.advanceTimersByTimeAsync(0)
    expect(h.onEvent).not.toHaveBeenCalled()
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('http://127.0.0.1:48410/v1/state')
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer segredo-123')
    expect(h.onSnapshot).toHaveBeenCalledWith(expect.objectContaining({ rev: 20 }))
  })

  it('snapshot mais velho que eventos aplicados durante o resync e descartado', async () => {
    let release!: (r: Response) => void
    const f = vi
      .fn()
      .mockImplementationOnce(() => new Promise<Response>((res) => (release = res)))
      .mockImplementationOnce(async () => new Response(JSON.stringify({ rev: 16 }), { status: 200 }))
    const { h, ws } = await connected(f as unknown as typeof fetch)
    ws.receive(env('state.patch', 3, 12, { slice: 'gameflow', value: {} }))
    ws.receive(env('state.patch', 4, 15, { slice: 'gameflow', value: { phase: 'Lobby' } }))
    expect(h.onEvent).toHaveBeenCalledOnce()
    release(new Response(JSON.stringify({ rev: 12 }), { status: 200 }))
    await vi.advanceTimersByTimeAsync(0)
    expect(h.onSnapshot).not.toHaveBeenCalledWith(expect.objectContaining({ rev: 12 }))
    expect(h.onSnapshot).toHaveBeenCalledWith(expect.objectContaining({ rev: 16 }))
  })

  it('rev menor que o local tambem refaz snapshot', async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ rev: 30 }), { status: 200 }))
    const { h, ws } = await connected(f as unknown as typeof fetch)
    ws.receive(env('state.patch', 1, 5, { slice: 'gameflow', value: {} }))
    await vi.advanceTimersByTimeAsync(0)
    expect(h.onEvent).not.toHaveBeenCalled()
    expect(h.onSnapshot).toHaveBeenCalled()
  })

  it('mensagem invalida e descartada e contada (CA-14)', async () => {
    const { h, ws } = await connected()
    ws.receive({ type: 'auth.ok' })
    ws.onmessage?.({ data: 'nao e json' })
    expect(h.onInvalid).toHaveBeenCalledTimes(2)
    ws.receive(env('toast', 1, 11, { level: 'info', message: 'oi' }))
    expect(h.onEvent).toHaveBeenCalledOnce()
  })

  it('close 1008 = unauthorized com retry no teto (CA-05)', async () => {
    const { h, ws } = await connected()
    ws.close(1008)
    expect(h.onStatus).toHaveBeenLastCalledWith('unauthorized')
    await vi.advanceTimersByTimeAsync(29_000)
    expect(FakeWebSocket.instances).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(1_100)
    expect(FakeWebSocket.instances).toHaveLength(2)
  })

  it('close 4000 = incompatible', async () => {
    const { h, ws } = await connected()
    ws.close(4000)
    expect(h.onStatus).toHaveBeenLastCalledWith('incompatible')
  })

  it('daemon offline reconecta com backoff exponencial e reseta ao conectar (CA-04)', async () => {
    let disc: Discovery = { kind: 'offline' }
    const { c, h } = make(() => disc)
    c.start()
    await vi.advanceTimersByTimeAsync(0)
    expect(h.onStatus).toHaveBeenLastCalledWith('offline')
    await vi.advanceTimersByTimeAsync(1000 + 2000 + 4000)
    expect(FakeWebSocket.instances).toHaveLength(0)
    disc = okDisc
    await vi.advanceTimersByTimeAsync(8000)
    expect(FakeWebSocket.instances).toHaveLength(1)
    FakeWebSocket.last().open()
    FakeWebSocket.last().receive(welcome())
    expect(h.onStatus).toHaveBeenLastCalledWith('online')
    FakeWebSocket.last().close(1006)
    expect(h.onStatus).toHaveBeenLastCalledWith('connecting')
    await vi.advanceTimersByTimeAsync(1000)
    expect(FakeWebSocket.instances).toHaveLength(2)
  })

  it('45 s sem mensagens fecha e reconecta', async () => {
    const { ws } = await connected()
    await vi.advanceTimersByTimeAsync(SILENCE_MS)
    expect(ws.readyState).toBe(3)
    await vi.advanceTimersByTimeAsync(1000)
    expect(FakeWebSocket.instances).toHaveLength(2)
  })

  it('backoff limitado a 30 s com jitter ate 30%', () => {
    expect(backoffDelay(0, () => 0)).toBe(1000)
    expect(backoffDelay(3, () => 0)).toBe(8000)
    expect(backoffDelay(10, () => 0)).toBe(30000)
    expect(backoffDelay(10, () => 1)).toBe(39000)
  })

  it('erro REST vira ApiError com codigo do contrato', async () => {
    const f = vi.fn(async () => new Response(JSON.stringify({ error: { code: 'risk_ack_required', message: 'Aceite o risco.' } }), { status: 409 }))
    const { c } = await connected(f as unknown as typeof fetch)
    await expect(c.request('PUT', '/v1/features/auto_accept', { enabled: true })).rejects.toMatchObject({ status: 409, code: 'risk_ack_required' })
    expect(f).toHaveBeenCalledOnce()
  })

  it('GET tenta de novo ate 2 vezes em erro de rede', async () => {
    const f = vi.fn(async () => {
      throw new TypeError('rede')
    })
    const { c } = await connected(f as unknown as typeof fetch)
    await expect(c.request('GET', '/v1/features')).rejects.toThrow('rede')
    expect(f).toHaveBeenCalledTimes(3)
  })
})
