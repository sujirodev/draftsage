// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// fetch e WebSocket nativos, capturados quando o modulo do painel e avaliado. No
// injetor o painel carrega antes dos plugins da comunidade (spec 06), entao um plugin
// que troque window.fetch ou window.WebSocket depois nao ve o token do daemon.
export const nativeFetch: typeof fetch = globalThis.fetch.bind(globalThis)
export const NativeWebSocket: typeof WebSocket = globalThis.WebSocket
