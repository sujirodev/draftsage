// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
export class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  sent: string[] = []
  readyState = 0
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onclose: ((ev: { code: number }) => void) | null = null
  onerror: (() => void) | null = null
  constructor(readonly url: string) {
    FakeWebSocket.instances.push(this)
  }
  send(data: string) {
    this.sent.push(data)
  }
  close(code = 1000) {
    if (this.readyState === 3) return
    this.readyState = 3
    this.onclose?.({ code })
  }
  open() {
    this.readyState = 1
    this.onopen?.()
  }
  receive(msg: unknown) {
    this.onmessage?.({ data: JSON.stringify(msg) })
  }
  static last() {
    return FakeWebSocket.instances[FakeWebSocket.instances.length - 1]!
  }
}

export function welcome(rev = 1, extra: Record<string, unknown> = {}) {
  return {
    type: 'welcome',
    api_version: '1.0.0',
    rev,
    seq: 0,
    state: { rev, gameflow: { phase: 'None' }, features: [{ id: 'runes', enabled: true }], ...extra },
  }
}

export function env(type: string, seq: number, rev: number, data?: unknown) {
  return { v: 1, type, seq, rev, ts: '2026-12-22T00:00:00Z', data }
}
