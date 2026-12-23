// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'

const pkg = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'))
const index = readFileSync(new URL('../dist/index.js', import.meta.url))
const manifest = {
  schema: 1,
  name: 'draftsage-panel',
  version: pkg.version,
  entry: 'index.js',
  api_major: { min: 1, max: 1 },
  host_api: 1,
  sha256: createHash('sha256').update(index).digest('hex'),
  built_at: new Date().toISOString().replace(/\.\d+Z$/, 'Z'),
  target: 'chrome108',
}
writeFileSync(new URL('../dist/manifest.json', import.meta.url), `${JSON.stringify(manifest, null, 2)}\n`)
console.log(`manifest.json: ${manifest.sha256}`)
