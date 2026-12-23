// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
const PREFIX = '[draftsage]'
let secrets: string[] = []

export function registerSecret(s: string | null | undefined): void {
  if (s && !secrets.includes(s)) secrets.push(s)
}

export function redact(v: unknown): unknown {
  if (typeof v === 'string') return secrets.reduce((acc, s) => acc.split(s).join('***'), v)
  if (v instanceof Error) return redact(v.message)
  if (v && typeof v === 'object') {
    try {
      return JSON.parse(redact(JSON.stringify(v)) as string)
    } catch {
      return '[objeto]'
    }
  }
  return v
}

export const log = {
  debug: (...a: unknown[]) => console.debug(PREFIX, ...a.map(redact)),
  info: (...a: unknown[]) => console.info(PREFIX, ...a.map(redact)),
  warn: (...a: unknown[]) => console.warn(PREFIX, ...a.map(redact)),
  error: (...a: unknown[]) => console.error(PREFIX, ...a.map(redact)),
}
