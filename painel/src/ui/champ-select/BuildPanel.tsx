// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import { type Api, build, type Notify, nameOf, status } from '../../state/store'

type ApplyResult = { results?: { part: string; status: string; reason?: string }[] }

export function BuildPanel({ api, notify }: { api: Api; notify: Notify }) {
  const b = build.value
  const [busy, setBusy] = useState(false)
  const aram = (b as { mode?: string } | null)?.mode === 'aram'
  const title = aram ? t.champSelect.buildAram : t.champSelect.build
  if (!b) {
    return (
      <section aria-label={t.champSelect.build}>
        <h3>{t.champSelect.build}</h3>
        <p class="note">{t.champSelect.noBuild}</p>
      </section>
    )
  }

  async function apply() {
    if (!b) return
    setBusy(true)
    try {
      const r: ApplyResult = await api.request('POST', '/v1/builds/apply', {
        champion_id: b.champion_id,
        position: b.position ?? undefined,
        mode: aram ? 'aram' : undefined,
        parts: ['runes', 'spells', 'items'],
      })
      const parts = (r?.results ?? []).map((x) => `${x.part}: ${x.status}`).join(', ')
      notify('success', `Build importada${parts ? ` (${parts})` : ''}`)
    } catch (e) {
      notify('error', e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const items = b.items ? Object.entries(b.items) : []
  return (
    <section aria-label={title}>
      <h3>
        {title}: {nameOf('champions', b.champion_id)}
        {b.position ? ` (${b.position})` : ''}
      </h3>
      <p class="note">
        {t.champSelect.source}: {b.source ?? '?'} {b.patch ? `| patch ${b.patch}` : ''}
        {b.stats?.games ? ` | ${b.stats.games} ${t.champSelect.games}` : ''}
        {b.stats?.win_rate !== undefined ? ` | ${(b.stats.win_rate * 100).toFixed(1)}% WR` : ''}
        {b.low_sample ? ` | ${t.champSelect.lowSample}` : ''}
      </p>
      {b.runes && (
        <div class="row">
          <span>{t.champSelect.runes}</span>
          <span class="note">
            {nameOf('perks', b.runes.primary_style_id)} / {nameOf('perks', b.runes.sub_style_id)}:{' '}
            {b.runes.perk_ids.slice(0, 6).map((p) => nameOf('perks', p)).join(', ')}
          </span>
        </div>
      )}
      {b.spells && (
        <div class="row">
          <span>{t.champSelect.spells}</span>
          <span class="note">{b.spells.map((s) => nameOf('spells', s)).join(' + ')}</span>
        </div>
      )}
      {items.map(([block, ids]) => (
        <div class="row" key={block}>
          <span>{block}</span>
          <span class="note">{ids.map((i) => nameOf('items', i)).join(', ')}</span>
        </div>
      ))}
      <button type="button" class="btn primary" disabled={busy || status.value !== 'online'} onClick={() => void apply()}>
        {busy ? t.champSelect.importing : t.champSelect.import}
      </button>
    </section>
  )
}
