// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { readdirSync, readFileSync } from 'node:fs'

const dir = new URL('../dist/', import.meta.url)
const files = readdirSync(dir).sort()
const errors = []
if (files.join(',') !== 'index.js,manifest.json') errors.push(`dist deve ter so index.js e manifest.json, tem: ${files.join(', ')}`)
const js = readFileSync(new URL('index.js', dir), 'utf8')
if (/\bimport\s*(\{|\*|['"])|\bimport\s+[\w$]+\s+from\b|\bimport\(/.test(js)) errors.push('index.js tem import externo ou dinamico')
const forbidden = ['toSorted', 'toReversed', 'toSpliced', 'Object.groupBy', 'withResolvers', 'Array.fromAsync', 'AbortSignal.any', 'new Function', 'eval(']
for (const f of forbidden) if (js.includes(f)) errors.push(`API proibida no bundle: ${f}`)
if (errors.length) {
  console.error(errors.join('\n'))
  process.exit(1)
}
console.log(`dist ok: index.js ${js.length} bytes`)
