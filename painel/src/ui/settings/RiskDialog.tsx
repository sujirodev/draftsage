// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useEffect, useRef } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'

type Props = { label: string; title?: string; text?: string; onCancel(): void; onConfirm(): void }

export function RiskDialog({ label, title, text, onCancel, onConfirm }: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null)
  useEffect(() => cancelRef.current?.focus(), [])
  return (
    <div class="dialog-backdrop" onKeyDown={(e) => e.key === 'Escape' && onCancel()}>
      <div class="dialog" role="alertdialog" aria-modal="true" aria-labelledby="la-risk-title">
        <h3 id="la-risk-title">
          {title ?? t.risk.title}: {label}
        </h3>
        <p>{text ?? t.risk.text}</p>
        <div class="actions">
          <button type="button" class="btn" ref={cancelRef} onClick={onCancel}>
            {t.risk.cancel}
          </button>
          <button type="button" class="btn primary" onClick={onConfirm}>
            {t.risk.confirm}
          </button>
        </div>
      </div>
    </div>
  )
}
