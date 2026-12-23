// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { pluginList } from '../../src/state/plugins'
import { PluginsSection } from '../../src/ui/settings/PluginsSection'
import { resetStore } from '../helpers/reset'

const LIST = {
  source: 'draftsage',
  plugins_dir: 'C:/Users/u/AppData/Local/draftsage/plugins',
  dir_exists: true,
  restart_required: false,
  plugins: [
    { id: 'ahri-theme/index.js', name: 'Ahri Theme', enabled: false, automation: [], remote_code: false, loaded: false, error: null },
    { id: 'auto/index.js', name: 'Auto', enabled: false, automation: ['aceita partida'], remote_code: true, loaded: false, error: null },
  ],
}

function apiWith(put?: (path: string, body: unknown) => unknown) {
  return {
    request: vi.fn(async (method: string, path: string, body?: unknown) => {
      if (method === 'GET') return structuredClone(LIST)
      return put ? put(path, body) : { id: path, name: 'x', enabled: (body as { enabled: boolean }).enabled }
    }),
  }
}

beforeEach(() => {
  resetStore()
  pluginList.value = null
})
afterEach(cleanup)

describe('PluginsSection', () => {
  it('lista plugins desligados com o aviso e marca automacao e codigo remoto', async () => {
    const api = apiWith()
    render(<PluginsSection api={api} />)
    await screen.findByLabelText('Ahri Theme')
    expect(api.request).toHaveBeenCalledWith('GET', '/v1/plugins')
    expect(screen.getByText(/rodam dentro do client/)).toBeTruthy()
    expect((screen.getByLabelText('Ahri Theme') as HTMLInputElement).checked).toBe(false)
    expect((screen.getByLabelText('Auto') as HTMLInputElement).checked).toBe(false)
    expect(screen.getByText('automatiza')).toBeTruthy()
    expect(screen.getByText(/baixa codigo da internet/)).toBeTruthy()
  })

  it('ligar plugin comum envia PUT e pede reinicio da interface', async () => {
    const api = apiWith()
    const restartUx = vi.fn()
    render(<PluginsSection api={api} restartUx={restartUx} />)
    fireEvent.click(await screen.findByLabelText('Ahri Theme'))
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/plugins/ahri-theme%2Findex.js', { enabled: true }, 5000)
    await waitFor(() => expect((screen.getByLabelText('Ahri Theme') as HTMLInputElement).checked).toBe(true))
    fireEvent.click(screen.getByText('Reiniciar interface'))
    expect(restartUx).toHaveBeenCalled()
  })

  it('plugin que automatiza abre o aviso; Cancelar nao envia PUT', async () => {
    const api = apiWith()
    render(<PluginsSection api={api} />)
    fireEvent.click(await screen.findByLabelText('Auto'))
    expect(screen.getByRole('alertdialog')).toBeTruthy()
    expect(screen.getByText(/aceita partida/)).toBeTruthy()
    fireEvent.click(screen.getByText('Cancelar'))
    expect(api.request).toHaveBeenCalledTimes(1)
  })

  it('confirmar o aviso envia ack_risk', async () => {
    const api = apiWith()
    render(<PluginsSection api={api} />)
    fireEvent.click(await screen.findByLabelText('Auto'))
    fireEvent.click(screen.getByText('Entendo o risco, ligar'))
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/plugins/auto%2Findex.js', { enabled: true, ack_risk: true }, 5000)
  })

  it('falha no PUT mantem o toggle desligado', async () => {
    const api = apiWith(() => {
      throw new Error('recusado')
    })
    render(<PluginsSection api={api} />)
    fireEvent.click(await screen.findByLabelText('Ahri Theme'))
    await waitFor(() => expect(api.request).toHaveBeenCalledTimes(2))
    expect((screen.getByLabelText('Ahri Theme') as HTMLInputElement).checked).toBe(false)
  })
})
