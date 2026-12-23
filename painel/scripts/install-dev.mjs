// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { copyFileSync, mkdirSync } from 'node:fs'
import { join } from 'node:path'

const base = process.env.PENGU_PLUGINS_DIR || join(process.env.LOCALAPPDATA || '', 'PenguLoader', 'plugins')
const dest = join(base, 'draftsage')
mkdirSync(dest, { recursive: true })
for (const f of ['index.js', 'manifest.json']) copyFileSync(new URL(`../dist/${f}`, import.meta.url), join(dest, f))
console.log(`copiado para ${dest}`)
