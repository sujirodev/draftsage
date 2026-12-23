// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { NativeWebSocket, nativeFetch } from '../host/native'
import { log, registerSecret } from '../log'
import type { Discovery } from './discovery'
import {
  EnvelopeSchema,
  ErrorBodySchema,
  parse,
  StateSchema,
  WelcomeSchema,
  type DaemonState,
  type Envelope,
  type Welcome,
} from './schema'

export type DaemonStatus = 'connecting' | 'online' | 'offline' | 'unauthorized' | 'incompatible'

export const BACKOFF_BASE_MS = 1000
export const BACKOFF_MAX_MS = 30000
export const SILENCE_MS = 45000
export const REST_TIMEOUT_MS = 5000
export const CLIENT_VERSION = '0.1.0'
export const API_VERSION = '1.0.0'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message)
  }
}

export interface BridgeHandlers {
  onStatus(s: DaemonStatus): void
  onWelcome(w: Welcome): void
  onSnapshot(state: DaemonState): void
  onEvent(e: Envelope): void
  onInvalid(raw: unknown): void
}

export type BridgeOptions = {
  discover: () => Promise<Discovery>
  handlers: BridgeHandlers
  WebSocketImpl?: typeof WebSocket
  fetchImpl?: typeof fetch
  random?: () => number
}

export function backoffDelay(attempt: number, random: () => number = Math.random): number {
  const base = Math.min(BACKOFF_MAX_MS, BACKOFF_BASE_MS * 2 ** Math.min(attempt, 30))
  return Math.round(base * (1 + random() * 0.3))
}

export class BridgeClient {
  private baseUrl: string | null = null
  private token: string | null = null
  private ws: WebSocket | null = null
  private attempt = 0
  private seq = 0
  private rev = 0
  private welcomed = false
  private stopped = true
  private retryTimer: ReturnType<typeof setTimeout> | undefined
  private silenceTimer: ReturnType<typeof setTimeout> | undefined
  private status: DaemonStatus = 'connecting'
  private readonly WS: typeof WebSocket
  private readonly f: typeof fetch
  private readonly random: () => number

  constructor(private readonly opts: BridgeOptions) {
    this.WS = opts.WebSocketImpl ?? NativeWebSocket
    this.f = opts.fetchImpl ?? nativeFetch
    this.random = opts.random ?? Math.random
  }

  get currentStatus(): DaemonStatus {
    return this.status
  }

  start(): void {
    if (!this.stopped) return
    this.stopped = false
    void this.connect()
  }

  stop(): void {
    this.stopped = true
    clearTimeout(this.retryTimer)
    clearTimeout(this.silenceTimer)
    const ws = this.ws
    this.ws = null
    ws?.close()
  }

  reconnectNow(): void {
    this.stop()
    this.attempt = 0
    this.start()
  }

  private setStatus(s: DaemonStatus): void {
    if (this.status === s) return
    this.status = s
    this.opts.handlers.onStatus(s)
  }

  private scheduleRetry(atCeiling = false): void {
    if (this.stopped) return
    clearTimeout(this.retryTimer)
    const delay = backoffDelay(atCeiling ? 30 : this.attempt, this.random)
    this.attempt++
    this.retryTimer = setTimeout(() => void this.connect(), delay)
  }

  private async connect(): Promise<void> {
    if (this.stopped) return
    let d: Discovery
    try {
      d = await this.opts.discover()
    } catch (e) {
      log.warn('descoberta falhou', e)
      d = { kind: 'offline' }
    }
    if (this.stopped) return
    if (d.kind === 'offline') {
      this.setStatus('offline')
      return this.scheduleRetry()
    }
    if (d.kind === 'incompatible') {
      log.warn('daemon com api incompativel', d.health.api_version)
      this.setStatus('incompatible')
      return this.scheduleRetry(true)
    }
    if (d.kind === 'unpaired') {
      this.setStatus('unauthorized')
      return this.scheduleRetry(true)
    }
    this.baseUrl = d.baseUrl
    this.token = d.token
    registerSecret(d.token)
    this.openSocket()
  }

  private openSocket(): void {
    const url = `${this.baseUrl!.replace(/^http/, 'ws')}/v1/events`
    const ws = new this.WS(url)
    this.ws = ws
    this.welcomed = false
    ws.onopen = () => {
      ws.send(
        JSON.stringify({
          type: 'hello',
          token: this.token,
          client: 'panel',
          client_version: CLIENT_VERSION,
          api_version: API_VERSION,
        }),
      )
      this.armSilence()
    }
    ws.onmessage = (ev) => {
      if (ws !== this.ws) return
      this.armSilence()
      this.handleMessage(ev.data)
    }
    ws.onclose = (ev) => {
      if (ws !== this.ws) return
      this.ws = null
      clearTimeout(this.silenceTimer)
      if (ev.code === 1008) {
        this.setStatus('unauthorized')
        return this.scheduleRetry(true)
      }
      if (ev.code === 4000) {
        this.setStatus('incompatible')
        return this.scheduleRetry(true)
      }
      this.setStatus(this.status === 'online' ? 'connecting' : 'offline')
      this.scheduleRetry()
    }
    ws.onerror = () => {}
  }

  private armSilence(): void {
    clearTimeout(this.silenceTimer)
    this.silenceTimer = setTimeout(() => {
      log.warn('ws sem mensagens por 45 s, reconectando')
      this.ws?.close()
    }, SILENCE_MS)
  }

  private handleMessage(raw: unknown): void {
    let msg: unknown
    try {
      msg = JSON.parse(String(raw))
    } catch {
      return this.opts.handlers.onInvalid(raw)
    }
    if (!this.welcomed) {
      const w = parse(WelcomeSchema, msg)
      if (!w) return this.opts.handlers.onInvalid(msg)
      this.welcomed = true
      this.attempt = 0
      this.seq = w.seq
      this.rev = w.rev
      this.setStatus('online')
      this.opts.handlers.onWelcome(w)
      return
    }
    const env = parse(EnvelopeSchema, msg)
    if (!env) return this.opts.handlers.onInvalid(msg)
    if (env.type === 'ping') this.ws?.send(JSON.stringify({ type: 'pong' }))
    const gap = env.seq !== this.seq + 1
    this.seq = env.seq
    if (gap || env.rev < this.rev) {
      log.info('lacuna de seq/rev, refazendo snapshot', { seq: env.seq, rev: env.rev })
      void this.resync()
      return
    }
    this.rev = env.rev
    if (env.type !== 'ping') this.opts.handlers.onEvent(env)
  }

  async resync(attempts = 3): Promise<void> {
    try {
      const state = parse(StateSchema, await this.request('GET', '/v1/state'))
      if (!state) return
      // Eventos aplicados enquanto o GET corria podem ser mais novos que o snapshot.
      if (state.rev < this.rev) {
        if (attempts > 1) await this.resync(attempts - 1)
        return
      }
      this.rev = state.rev
      this.opts.handlers.onSnapshot(state as DaemonState)
    } catch (e) {
      log.warn('falha no resync', e)
    }
  }

  async request<T = unknown>(method: string, path: string, body?: unknown, timeoutMs = REST_TIMEOUT_MS): Promise<T> {
    if (!this.baseUrl || !this.token) throw new ApiError(0, 'offline', 'Daemon indisponivel.')
    const retries = method === 'GET' ? 2 : 0
    let lastErr: unknown
    for (let i = 0; i <= retries; i++) {
      const ac = new AbortController()
      const timer = setTimeout(() => ac.abort(), timeoutMs)
      try {
        const r = await this.f(`${this.baseUrl}${path}`, {
          method,
          headers: {
            Authorization: `Bearer ${this.token}`,
            ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
          },
          body: body === undefined ? undefined : JSON.stringify(body),
          signal: ac.signal,
          cache: 'no-store',
        })
        const text = await r.text()
        const json = text ? JSON.parse(text) : null
        if (r.ok) return json as T
        const err = parse(ErrorBodySchema, json)
        lastErr = new ApiError(r.status, err?.error.code ?? 'http_error', err?.error.message ?? `HTTP ${r.status}`)
        if (r.status < 500) break
      } catch (e) {
        const aborted = e instanceof Error && (e.name === 'AbortError' || e.name === 'TimeoutError')
        lastErr = aborted ? new ApiError(0, 'timeout', 'O daemon nao respondeu a tempo.') : e
      } finally {
        clearTimeout(timer)
      }
    }
    throw lastErr
  }
}
