// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { h } from 'preact'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mountShadow } from '../../src/ui/mount'

const frame = () => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)))

beforeEach(() => {
  document.body.innerHTML = ''
  vi.spyOn(console, 'debug').mockImplementation(() => {})
})

describe('mountShadow', () => {
  it('renderiza dentro de shadow root com id prefixado', () => {
    const un = mountShadow('t1', h('span', null, 'oi'))
    const el = document.getElementById('draftsage-t1')
    expect(el?.shadowRoot?.textContent).toBe('oi')
    un()
    expect(document.getElementById('draftsage-t1')).toBeNull()
  })

  it('client trocando o no por um clone sem shadow: o original volta, sem duplicar (CA-12)', async () => {
    const un = mountShadow('t2', h('span', null, 'oi'))
    const el = document.getElementById('draftsage-t2')!
    const clone = el.cloneNode(true)
    el.replaceWith(clone)
    expect(document.getElementById('draftsage-t2')?.shadowRoot).toBeNull()
    await frame()
    const now = document.querySelectorAll('#draftsage-t2')
    expect(now).toHaveLength(1)
    expect(now[0]).toBe(el)
    expect(el.shadowRoot?.textContent).toBe('oi')
    un()
  })

  it('no removido volta no proximo frame', async () => {
    const un = mountShadow('t3', h('span', null, 'oi'))
    document.getElementById('draftsage-t3')!.remove()
    await frame()
    expect(document.getElementById('draftsage-t3')?.shadowRoot?.textContent).toBe('oi')
    un()
  })
})
