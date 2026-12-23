// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { parse, AutoAcceptSchema } from '../../bridge/schema'
import { t } from '../../i18n/pt-BR'
import { daemon } from '../../state/store'

function clock(at: string | undefined): string {
  const d = at ? new Date(at) : null
  return d && !Number.isNaN(d.getTime()) ? d.toLocaleTimeString('pt-BR') : ''
}

// Ultima decisao do aceite automatico (fatia `auto_accept`, AJ-10).
export function AutoAcceptStatus() {
  const last = parse(AutoAcceptSchema, daemon.value?.auto_accept)?.last
  if (!last) return null
  const a = t.autoAccept
  let text: string
  if (last.outcome === 'scheduled') text = a.scheduled.replace('{s}', String(Math.round((last.delay_ms ?? 0) / 100) / 10))
  else if (last.outcome === 'accepted') text = a.accepted
  else if (last.outcome === 'skipped') text = `${a.skipped}: ${a.reasons[last.reason ?? ''] ?? last.reason ?? '?'}`
  else text = `${a.rejected}: ${last.reason ?? last.outcome}`
  const at = clock(last.at)
  return (
    <p class="note" role="status">
      {a.last}: {text}
      {at && ` (${at})`}
    </p>
  )
}
