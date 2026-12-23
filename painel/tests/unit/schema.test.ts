// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'
import { apiMajor, EnvelopeSchema, HealthSchema, parse, WelcomeSchema } from '../../src/bridge/schema'
import { env, welcome } from '../helpers/fake-ws'

describe('schema', () => {
  it('aceita welcome e envelope validos', () => {
    expect(parse(WelcomeSchema, welcome())).not.toBeNull()
    expect(parse(EnvelopeSchema, env('state.patch', 1, 2, { slice: 'gameflow', value: { phase: 'Lobby' } }))).not.toBeNull()
    expect(parse(EnvelopeSchema, env('ping', 3, 2))).not.toBeNull()
  })

  it('recusa mensagens fora do contrato', () => {
    expect(parse(WelcomeSchema, { type: 'auth.ok' })).toBeNull()
    expect(parse(EnvelopeSchema, { type: 'state.patch', seq: 1, rev: 1 })).toBeNull()
    expect(parse(EnvelopeSchema, { v: 2, type: 'x', seq: 1, rev: 1 })).toBeNull()
    expect(parse(HealthSchema, { status: 'ok', apiVersion: 1 })).toBeNull()
  })

  it('extrai major do api_version', () => {
    expect(apiMajor('1.0.0')).toBe(1)
    expect(apiMajor('2.3.1')).toBe(2)
  })
})
