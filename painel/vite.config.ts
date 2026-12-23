// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { defineConfig } from 'vitest/config'
import ProgressReporter from './scripts/progress-reporter.mjs'

export default defineConfig({
  oxc: { jsx: { runtime: 'automatic', importSource: 'preact' } },
  publicDir: false,
  build: {
    target: 'chrome108',
    cssTarget: 'chrome108',
    modulePreload: false,
    minify: true,
    emptyOutDir: true,
    lib: {
      entry: 'src/index.ts',
      formats: ['es'],
      fileName: () => 'index.js',
    },
    rolldownOptions: {
      output: { codeSplitting: false, minify: true },
    },
  },
  test: {
    environment: 'happy-dom',
    include: ['tests/**/*.test.{ts,tsx}'],
    // .test-progress.json com progresso e ETA para quem roda em segundo plano (AJ-31)
    reporters: ['default', new ProgressReporter()],
  },
})
