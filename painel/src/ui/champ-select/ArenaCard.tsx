// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Card da Arena (AJ-25): trio, duplas com taxa de top 3, augments e itens do meu campeao.
import { int, pct, t } from '../../i18n/pt-BR'
import { arena, nameOf } from '../../state/store'

type Duo = { champion_id: number; win_rate?: number | null; games?: number | null }

function DuoList({ title, duos }: { title: string; duos: Duo[] }) {
  if (duos.length === 0) return null
  return (
    <div>
      <div class="note">{title}</div>
      <ul class="list">
        {duos.map((d) => (
          <li key={d.champion_id}>
            <strong>{nameOf('champions', d.champion_id)}</strong>{' '}
            <span class="note">
              {pct(d.win_rate)} {t.arena.top3} ({int(d.games)} {t.matchup.games})
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function ArenaCard() {
  const a = arena.value
  if (!a) return null
  const statusText = a.status === 'ready' ? null : t.arena.status[a.status]
  const items = a.items ? Object.entries(a.items).filter(([, ids]) => ids.length > 0) : []
  return (
    <section aria-label={t.arena.title}>
      <h3>{t.arena.title}</h3>
      <div class="row">
        <span>{t.arena.partners}</span>
        <span class="note">
          {a.partners
            .map((p) =>
              p.champion_id
                ? `${nameOf('champions', p.champion_id)}${p.state && t.arena.states[p.state] ? ` (${t.arena.states[p.state]})` : ''}`
                : t.arena.partnerNone,
            )
            .join(', ')}
        </span>
      </div>
      {statusText && <p class="note">{statusText}</p>}
      <DuoList title={t.arena.duosForMe} duos={a.duos_for_me} />
      <DuoList title={t.arena.duosForPartner} duos={a.duos_for_partner} />
      {a.augments.length > 0 && (
        <div class="row">
          <span>{t.arena.augments}</span>
          <span class="note">{a.augments.map((x) => `#${x.augment_id} ${pct(x.win_rate)}`).join(', ')}</span>
        </div>
      )}
      {items.map(([block, ids]) => (
        <div class="row" key={block}>
          <span>{t.arena.itemBlocks[block] ?? block}</span>
          <span class="note">{ids.map((i) => nameOf('items', i)).join(', ')}</span>
        </div>
      ))}
    </section>
  )
}
