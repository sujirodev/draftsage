// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
export type Screen = 'hidden' | 'idle' | 'champ_select'

const IN_GAME = new Set(['GameStart', 'InProgress', 'Reconnect'])

export function screenFor(phase: string): Screen {
  if (IN_GAME.has(phase)) return 'hidden'
  if (phase === 'ChampSelect') return 'champ_select'
  return 'idle'
}
