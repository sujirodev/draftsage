// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useEffect, useState } from 'preact/hooks'
import type { HostAdapter } from '../../host/adapter'
import { t } from '../../i18n/pt-BR'
import { screenFor } from '../../router/screens'
import { type Api, gameMode, loadGameData, type Notify, phase, replay } from '../../state/store'
import { ArenaCard } from '../champ-select/ArenaCard'
import { BuildPanel } from '../champ-select/BuildPanel'
import { SuggestionsPanel } from '../champ-select/SuggestionsPanel'
import { MatchupCard } from '../matchup/MatchupCard'
import { ClaudeSection } from '../settings/ClaudeSection'
import { ModesSection } from '../settings/ModesSection'
import { PluginsSection } from '../settings/PluginsSection'
import { SettingsSection } from '../settings/SettingsSection'
import { ReplayBadge } from './ReplayBadge'
import { StatusPill } from './StatusPill'

type Tab = 'features' | 'champ_select'
type Props = { api: Api; host: Pick<HostAdapter, 'storage' | 'lcuFetch'> & { kind?: HostAdapter['kind'] }; notify: Notify }

const K_COLLAPSED = 'draftsage/ui.champSelect.collapsed'
const K_TAB = 'draftsage/ui.champSelect.tab'
const K_POS = 'draftsage/ui.floating.position'
const K_DEBUG = 'draftsage/ui.debug'

export function FloatingPanel({ api, host, notify }: Props) {
  const screen = screenFor(phase.value)
  const [collapsed, setCollapsed] = useState(() => host.storage.get(K_COLLAPSED) === true)
  const [tab, setTab] = useState<Tab>(() => (host.storage.get(K_TAB) === 'features' ? 'features' : 'champ_select'))
  const pos = (host.storage.get(K_POS) as { x: number; y: number } | undefined) ?? { x: 24, y: 96 }
  const debug = host.storage.get(K_DEBUG) === true

  useEffect(() => {
    if (screen === 'champ_select') void loadGameData(host.lcuFetch)
  }, [screen])

  // Em replay o painel fica visivel em qualquer fase (controles do cenario).
  if (screen === 'hidden' && !replay.value) return null
  const inChampSelect = screen === 'champ_select'
  const activeTab: Tab = inChampSelect ? tab : 'features'
  // AJ-25: sem modo conhecido, Summoner's Rift (como o daemon).
  const mode = gameMode.value ?? 'rift'

  function toggle() {
    setCollapsed(!collapsed)
    host.storage.set(K_COLLAPSED, !collapsed)
  }

  function pick(next: Tab) {
    setTab(next)
    host.storage.set(K_TAB, next)
  }

  return (
    <div class="root" style={{ left: `${pos.x}px`, top: `${pos.y}px` }}>
      <StatusPill expanded={!collapsed} onToggle={toggle} debug={debug} />
      <ReplayBadge api={api} notify={notify} />
      {!collapsed && (
        <div class="panel">
          {inChampSelect && (
            <div class="tabs" role="tablist">
              <button type="button" role="tab" class="tab" aria-selected={activeTab === 'champ_select'} onClick={() => pick('champ_select')}>
                {t.tabs.champSelect}
              </button>
              <button type="button" role="tab" class="tab" aria-selected={activeTab === 'features'} onClick={() => pick('features')}>
                {t.tabs.features}
              </button>
            </div>
          )}
          {activeTab === 'champ_select' ? (
            <>
              {gameMode.value && (
                <p class="note mode" role="status">
                  {t.modes.label}: {t.modes.long[mode] ?? mode}
                </p>
              )}
              <SuggestionsPanel api={api} notify={notify} />
              {mode === 'rift' && <MatchupCard api={api} notify={notify} />}
              {mode === 'arena' && <ArenaCard />}
              {(mode === 'rift' || mode === 'aram') && <BuildPanel api={api} notify={notify} />}
            </>
          ) : (
            <>
              <SettingsSection api={api} />
              <ModesSection api={api} />
              <ClaudeSection api={api} />
              {host.kind === 'draftsage' && <PluginsSection api={api} />}
            </>
          )}
        </div>
      )}
    </div>
  )
}
