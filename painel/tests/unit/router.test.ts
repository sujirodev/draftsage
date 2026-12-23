// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { describe, expect, it } from 'vitest'
import { screenFor } from '../../src/router/screens'

describe('screenFor', () => {
  it.each([
    ['None', 'idle'],
    ['Lobby', 'idle'],
    ['Matchmaking', 'idle'],
    ['ReadyCheck', 'idle'],
    ['ChampSelect', 'champ_select'],
    ['GameStart', 'hidden'],
    ['InProgress', 'hidden'],
    ['Reconnect', 'hidden'],
    ['EndOfGame', 'idle'],
  ])('%s -> %s', (phase, screen) => {
    expect(screenFor(phase)).toBe(screen)
  })
})
