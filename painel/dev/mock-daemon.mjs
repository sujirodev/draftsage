// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Mock do daemon (contratos do 00-visao-geral secoes 2 a 5) para dev e testes do painel.
// Uso: node dev/mock-daemon.mjs [--port 48410] [--token dev-token] [--bridge-dir <pasta>] [--log <arquivo>]
// Rotas so de dev (sem auth): POST /__mock/phase {phase}, POST /__mock/close-ws {code}, GET /__mock/log,
// POST /__mock/matchup {campos} (mescla na fatia matchup; ex.: {"status":"no_position","my_position":null})
import { appendFileSync, mkdirSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { WebSocketServer } from 'ws'

const ORIGIN_RE = /^https:\/\/127\.0\.0\.1:\d+$/
const AUTOMATION = new Set(['auto_accept', 'auto_ban', 'auto_lock'])
const ACK_TEXT_VERSION = 1

function defaultFeatures() {
  const defs = [
    ['runes', true, 'low'],
    ['spells', true, 'low'],
    ['item_sets', true, 'low'],
    ['auto_import', true, 'low'],
    ['pick_ban_suggest', true, 'low'],
    ['hover_on_click', true, 'low'],
    ['matchup', true, 'low'],
    ['advisor', false, 'low'],
    ['auto_accept', false, 'automation'],
    ['auto_ban', false, 'automation'],
    ['auto_lock', false, 'automation'],
  ]
  return defs.map(([id, enabled, risk]) => ({
    id,
    enabled,
    default_enabled: enabled,
    risk,
    requires: risk === 'automation' ? ['ack'] : id === 'advisor' ? ['api_key'] : [],
    blocked_reason: id === 'advisor' ? 'no_api_key' : null,
    ack: null,
  }))
}

const CHAMP_SELECT = {
  id: 'mock-cs-1',
  queue_kind: 'custom',
  local_cell_id: 0,
  my_position: 'top',
  my_action: { id: 1, type: 'pick', is_in_progress: true, champion_id: 157 },
  my_champion_id: 157,
  locked: false,
  enemies: [
    { cell_id: 5, champion_id: 82, pick_intent_id: 0, spell_ids: [0, 0] },
    { cell_id: 6, champion_id: 64, pick_intent_id: 0, spell_ids: [0, 0] },
    { cell_id: 7, champion_id: 103, pick_intent_id: 0, spell_ids: [0, 0] },
  ],
}
const SUGGESTIONS = {
  for_action_id: 1,
  action_type: 'pick',
  champ_select_id: 'mock-cs-1',
  items: [
    { champion_id: 103, score: 0.81, reason: 'counter de Yasuo com 53,1% em 4.210 partidas', source: 'ranker' },
    { champion_id: 7, score: 0.74, reason: 'forte no patch atual', source: 'ranker' },
    { champion_id: 61, score: 0.7, reason: 'boa escala para composicao do time', source: 'advisor' },
  ],
}
const BUILD = {
  champion_id: 103,
  position: 'middle',
  patch: '16.24',
  tier: 'emerald_plus',
  runes: { primary_style_id: 8100, sub_style_id: 8300, perk_ids: [8112, 8139, 8138, 8135, 8345, 8347, 5008, 5008, 5001] },
  spells: [4, 14],
  items: { start: [1056, 2003], core: [6655, 3020, 4645], situational: [3157, 3089] },
  stats: { games: 4210, win_rate: 0.531, pick_rate: 0.084 },
  source: 'opgg_mcp',
  low_sample: false,
  fetched_at: '2026-12-21T17:55:00Z',
}

// Matchup Yasuo top vs Mordekaiser montado das fixtures reais do daemon (spec 05 4.2):
// lolalytics/yasuo_top_vs_mordekaiser_top.json (summary, runes.stats, item1..5, boots, startSet) e
// opgg_mcp/lane_matchup_guide_yasuo_vs_mordekaiser_top.json (rune_pages[0].builds[0..1], play/win).
// Probabilidades da tabela 6.5 (Mordekaiser, Lee Sin, Ahri). Alternativas ordenadas por WR ajustada (6.4).
export const MATCHUP_DATA = {
  scope: 'matchup',
  source: 'lolalytics',
  patch: '16.24',
  tier: 'emerald_plus',
  summary: { win_rate: 0.4945, games: 1464 },
  low_sample: false,
  runes_options: [
    {
      id: 'lolalytics:pick',
      label: 'Mais escolhida',
      primary_style_id: 8000,
      sub_style_id: 8400,
      perk_ids: [8008, 9101, 9104, 8299, 8451, 8473, 5005, 5008, 5001],
      win_rate: 0.4963,
      games: 1354,
      basis: 'keystone',
      source: 'lolalytics',
      perks: [
        { perk_id: 8008, win_rate: 0.496, games: 1354 },
        { perk_id: 9101, win_rate: 0.474, games: 910 },
        { perk_id: 9104, win_rate: 0.492, games: 1340 },
        { perk_id: 8299, win_rate: 0.49, games: 1228 },
      ],
      low_sample: false,
    },
    {
      id: 'lolalytics:win',
      label: 'Mais vitoriosa',
      primary_style_id: 8000,
      sub_style_id: 8400,
      perk_ids: [8008, 9111, 9103, 8017, 8401, 8473, 5005, 5008, 5013],
      win_rate: 0.4963,
      games: 1354,
      basis: 'keystone',
      source: 'lolalytics',
      perks: [
        { perk_id: 8008, win_rate: 0.496, games: 1354 },
        { perk_id: 9111, win_rate: 0.53, games: 515 },
        { perk_id: 9103, win_rate: 0.531, games: 81 },
        { perk_id: 8017, win_rate: 0.534, games: 131 },
      ],
      low_sample: false,
    },
    {
      id: 'opgg_mcp:0',
      label: 'Pagina OP.GG',
      primary_style_id: 8000,
      sub_style_id: 8400,
      perk_ids: [8008, 9101, 9104, 8299, 8444, 8451, 5005, 5008, 5001],
      win_rate: 0.4315,
      games: 241,
      basis: 'page',
      source: 'opgg_mcp',
      perks: [],
      low_sample: false,
    },
    {
      id: 'opgg_mcp:1',
      label: 'Pagina OP.GG',
      primary_style_id: 8000,
      sub_style_id: 8400,
      perk_ids: [8008, 9111, 9104, 8299, 8401, 8473, 5005, 5008, 5011],
      win_rate: 0.4918,
      games: 61,
      basis: 'page',
      source: 'opgg_mcp',
      perks: [],
      low_sample: false,
    },
  ],
  arsenal: {
    source: 'lolalytics',
    start: { item_ids: [1086, 2003, 2003], win_rate: 0.4951, games: 1214, alternatives: [{ item_ids: [1055, 2003], win_rate: 0.4975, games: 199 }] },
    boots: {
      item_id: 3006,
      win_rate: 0.4959,
      games: 1345,
      slot: 2,
      alternatives: [
        { item_id: 3009, win_rate: 0.5333, games: 15 },
        { item_id: 3111, win_rate: 0.4464, games: 56 },
      ],
    },
    core_order: [
      { slot: 1, item_id: 3153, win_rate: 0.4769, games: 757, pick_rate: 0.5171, alternatives: [{ item_id: 6673, win_rate: 0.557, games: 377 }, { item_id: 3095, win_rate: 0.5507, games: 69 }], low_sample: false },
      { slot: 2, item_id: 6673, win_rate: 0.4945, games: 542, pick_rate: 0.3702, alternatives: [{ item_id: 3036, win_rate: 0.5539, games: 269 }, { item_id: 3031, win_rate: 0.5309, games: 243 }], low_sample: false },
      { slot: 3, item_id: 3031, win_rate: 0.566, games: 265, pick_rate: 0.181, alternatives: [{ item_id: 6333, win_rate: 0.5965, games: 114 }, { item_id: 3036, win_rate: 0.5081, games: 185 }], low_sample: false },
      { slot: 4, item_id: 6333, win_rate: 0.5472, games: 106, pick_rate: 0.0724, alternatives: [{ item_id: 3026, win_rate: 0.4722, games: 36 }], low_sample: false },
      { slot: 5, item_id: 3026, win_rate: 0.5882, games: 34, pick_rate: 0.0232, alternatives: [{ item_id: 6333, win_rate: 0.5833, games: 12 }], low_sample: true },
    ],
    situational: [{ item_id: 3036, win_rate: 0.5081, games: 185 }],
  },
  fetched_at: '2026-12-22T03:10:00Z',
  error: null,
}
export const MATCHUP = {
  status: 'ready',
  champ_select_id: 'mock-cs-1',
  my_position: 'top',
  position_source: 'assigned',
  my_champion_id: 157,
  opponents: [
    { champion_id: 82, state: 'picked', p_lane: 0.978 },
    { champion_id: 64, state: 'picked', p_lane: 0.0 },
    { champion_id: 103, state: 'picked', p_lane: 0.0 },
  ],
  p_unknown: 0.021,
  primary_opponent: { champion_id: 82, p_lane: 0.978, pinned: false },
  pin: null,
  ...MATCHUP_DATA,
}

export async function startMockDaemon(opts = {}) {
  const port = opts.port ?? 48410
  const token = opts.token ?? 'dev-token'
  const apiVersion = opts.apiVersion ?? '1.0.0'
  const pingMs = opts.pingMs ?? 20000
  const requests = []
  const clients = new Set()
  const startedAt = new Date().toISOString()
  let rev = 1
  const state = {
    rev,
    connection: { state: 'connected', since: startedAt, region: 'BR', patch: '16.24' },
    gameflow: { phase: 'None' },
    champ_select: null,
    features: defaultFeatures(),
    builds: { current: null, status: 'idle' },
    suggestions: null,
    matchup: { status: 'idle' },
    advisor: { status: 'disabled', key: 'missing' },
    health: { lcu: 'ok', providers: {}, loop_lag_ms: 1 },
  }

  function record(entry) {
    const e = { ts: new Date().toISOString(), ...entry }
    requests.push(e)
    if (!opts.quiet) console.log(JSON.stringify(e))
    if (opts.logFile) appendFileSync(opts.logFile, `${JSON.stringify(e)}\n`)
  }

  function send(c, type, data) {
    c.seq++
    c.ws.send(JSON.stringify({ v: 1, type, seq: c.seq, rev, ts: new Date().toISOString(), ...(data === undefined ? {} : { data }) }))
  }

  function patch(slice, value) {
    rev++
    state.rev = rev
    state[slice] = value
    for (const c of clients) if (c.welcomed) send(c, 'state.patch', { slice, value })
  }

  function setPhase(phase) {
    patch('gameflow', { phase })
    if (phase === 'ChampSelect') {
      patch('champ_select', CHAMP_SELECT)
      patch('suggestions', SUGGESTIONS)
      patch('builds', { current: BUILD, status: 'ready' })
      patch('matchup', MATCHUP)
    } else {
      patch('champ_select', null)
      patch('suggestions', null)
      patch('builds', { current: null, status: 'idle' })
      patch('matchup', { status: 'idle' })
    }
  }

  function cors(req, res) {
    const origin = req.headers.origin
    if (origin && ORIGIN_RE.test(origin)) {
      res.setHeader('Access-Control-Allow-Origin', origin)
      res.setHeader('Vary', 'Origin')
      res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type')
      res.setHeader('Access-Control-Allow-Methods', 'GET, POST, PUT, PATCH, DELETE')
      res.setHeader('Access-Control-Allow-Private-Network', 'true')
    }
  }

  function json(res, status, body) {
    res.writeHead(status, { 'Content-Type': 'application/json' })
    res.end(body === undefined ? '' : JSON.stringify(body))
  }

  function error(res, status, code, message, details = {}) {
    json(res, status, { error: { code, message, details } })
  }

  async function readBody(req) {
    let raw = ''
    for await (const chunk of req) raw += chunk
    if (!raw) return {}
    return JSON.parse(raw)
  }

  const server = createServer(async (req, res) => {
    cors(req, res)
    const url = new URL(req.url, `http://${req.headers.host}`)
    const path = url.pathname
    const authed = req.headers.authorization === `Bearer ${token}`
    let body
    try {
      body = req.method === 'GET' || req.method === 'OPTIONS' ? undefined : await readBody(req)
    } catch {
      return error(res, 422, 'validation_error', 'JSON invalido.')
    }
    record({ kind: 'http', method: req.method, path, origin: req.headers.origin ?? null, authed, body })

    if (req.method === 'OPTIONS') return json(res, 204)
    if (req.method === 'GET' && path === '/v1/health') {
      return json(res, 200, { name: 'draftsage', version: '0.1.0-mock', api_version: apiVersion, pid: process.pid, lcu: 'connected', started_at: startedAt })
    }
    if (path === '/__mock/phase' && req.method === 'POST') {
      setPhase(body.phase)
      return json(res, 200, { phase: body.phase })
    }
    if (path === '/__mock/close-ws' && req.method === 'POST') {
      for (const c of clients) c.ws.close(body.code ?? 1000)
      return json(res, 200, { closed: clients.size })
    }
    if (path === '/__mock/log' && req.method === 'GET') return json(res, 200, requests)
    if (path === '/__mock/matchup' && req.method === 'POST') {
      patch('matchup', { ...state.matchup, ...body })
      return json(res, 200, state.matchup)
    }
    if (!authed) return error(res, 401, 'unauthorized', 'Token invalido.')

    if (req.method === 'GET' && path === '/v1/state') return json(res, 200, state)
    if (req.method === 'GET' && path === '/v1/features') return json(res, 200, state.features)
    const fm = path.match(/^\/v1\/features\/([\w-]+)$/)
    if (req.method === 'PUT' && fm) {
      const f = state.features.find((x) => x.id === fm[1])
      if (!f) return error(res, 404, 'not_found', 'Funcao desconhecida.')
      if (typeof body.enabled !== 'boolean') return error(res, 422, 'validation_error', 'enabled obrigatorio.')
      if (body.enabled && f.blocked_reason) return error(res, 423, 'feature_blocked', 'Funcao bloqueada.', { reason: f.blocked_reason })
      if (body.enabled && AUTOMATION.has(f.id) && !(body.ack_risk === true && body.ack_text_version === ACK_TEXT_VERSION)) {
        return error(res, 409, 'risk_ack_required', 'E preciso aceitar o risco.')
      }
      const updated = { ...f, enabled: body.enabled, ack: body.ack_risk ? { text_version: ACK_TEXT_VERSION, at: new Date().toISOString() } : f.ack }
      patch('features', state.features.map((x) => (x.id === f.id ? updated : x)))
      return json(res, 200, updated)
    }
    if (req.method === 'POST' && path === '/v1/actions/hover') {
      if (body.completed !== undefined) return error(res, 403, 'policy_blocked', 'Lock nao permitido.')
      if (!state.champ_select) return error(res, 409, 'not_my_turn', 'Fora do champ select.')
      return json(res, 200, { status: 'hovered', action_id: body.action_id ?? state.champ_select.my_action.id })
    }
    if (req.method === 'POST' && path === '/v1/builds/apply') {
      const parts = Array.isArray(body.parts) ? body.parts : []
      for (const c of clients) if (c.welcomed) send(c, 'action.executed', { kind: 'build.apply', parts })
      return json(res, 200, { results: parts.map((part) => ({ part, status: 'applied' })) })
    }
    if (path.startsWith('/v1/matchup')) return matchupRoute(req, res, path, url, body)
    return error(res, 404, 'not_found', 'Rota desconhecida.')
  })

  // Rotas de matchup (C-28, spec 05 4.3).
  function matchupRoute(req, res, path, url, body) {
    if (!state.features.find((f) => f.id === 'matchup')?.enabled) return error(res, 409, 'feature_disabled', 'Funcao matchup desligada.')
    if (req.method === 'GET' && path === '/v1/matchup') {
      const q = url.searchParams
      if (!q.get('position') || !q.get('champion_id') || !q.get('vs') || q.get('vs') === q.get('champion_id')) {
        return error(res, 422, 'validation_error', 'champion_id, vs e position obrigatorios; vs diferente de champion_id.')
      }
      // MatchupData do daemon: sem status nem campos da champ select.
      return json(res, 200, { ...MATCHUP_DATA, champion_id: Number(q.get('champion_id')), vs_champion_id: Number(q.get('vs')), position: q.get('position') })
    }
    if (!state.champ_select) return error(res, 409, 'not_in_champ_select', 'Fora da selecao de campeoes.')
    const m = state.matchup
    if (req.method === 'POST' && path === '/v1/matchup/pin') {
      // Como o daemon: `position` ausente mantem a rota manual, null volta para a rota da LCU.
      const id = body.champion_id ?? null
      const opp = (m.opponents ?? []).find((o) => o.champion_id === id)
      if (id !== null && !opp) return error(res, 422, 'validation_error', 'Campeao fora dos inimigos conhecidos.')
      const manual = 'position' in body ? (body.position ?? null) : (m.pin?.position ?? null)
      // A rota manual vence a da LCU (assignedPosition), como no daemon.
      const lcuPosition = state.champ_select?.my_position ?? null
      const myPosition = manual ?? lcuPosition
      const top = m.opponents?.[0]
      const primary = !myPosition
        ? null
        : opp
          ? { champion_id: id, p_lane: opp.p_lane, pinned: true }
          : top
            ? { champion_id: top.champion_id, p_lane: top.p_lane, pinned: false }
            : null
      const next = {
        ...m,
        my_position: myPosition,
        position_source: manual ? 'manual' : lcuPosition ? 'assigned' : null,
        pin: id !== null || manual ? { champion_id: id, position: manual } : null,
        primary_opponent: primary,
        ...(primary ? { ...MATCHUP_DATA, status: 'ready' } : { status: 'no_position' }),
      }
      patch('matchup', next)
      return json(res, 200, next)
    }
    if (req.method === 'POST' && path === '/v1/matchup/apply') {
      const parts = Array.isArray(body.parts) ? body.parts : []
      if (!body.champion_id || !body.vs || !body.position || parts.length === 0 || parts.some((p) => p !== 'runes' && p !== 'items')) {
        return error(res, 422, 'validation_error', 'Corpo invalido.')
      }
      if (parts.includes('runes')) {
        if (!body.rune_option_id) return error(res, 422, 'validation_error', 'rune_option_id obrigatorio com runes.')
        if (!(m.runes_options ?? []).some((o) => o.id === body.rune_option_id)) return error(res, 404, 'not_found', 'Opcao de runas inexistente.')
      }
      for (const c of clients) if (c.welcomed) send(c, 'action.executed', { kind: 'matchup.apply', parts })
      return json(res, 200, { results: parts.map((part) => ({ part, status: 'applied' })) })
    }
    return error(res, 404, 'not_found', 'Rota desconhecida.')
  }

  const wss = new WebSocketServer({ noServer: true })
  server.on('upgrade', (req, socket, head) => {
    const origin = req.headers.origin
    if (new URL(req.url, 'http://x').pathname !== '/v1/events' || (origin && !ORIGIN_RE.test(origin))) {
      record({ kind: 'ws', event: 'rejected', origin: origin ?? null })
      socket.destroy()
      return
    }
    wss.handleUpgrade(req, socket, head, (ws) => {
      const c = { ws, seq: 0, welcomed: false }
      record({ kind: 'ws', event: 'open', origin: origin ?? null })
      const helloTimer = setTimeout(() => ws.close(1008), 5000)
      let pingTimer
      ws.on('message', (raw) => {
        let msg
        try {
          msg = JSON.parse(String(raw))
        } catch {
          return ws.close(1008)
        }
        record({ kind: 'ws', event: 'message', type: msg.type })
        if (!c.welcomed) {
          clearTimeout(helloTimer)
          if (msg.type !== 'hello' || msg.token !== token) return ws.close(1008)
          if (String(msg.api_version).split('.')[0] !== apiVersion.split('.')[0]) return ws.close(4000)
          c.welcomed = true
          clients.add(c)
          ws.send(JSON.stringify({ type: 'welcome', api_version: apiVersion, rev, seq: 0, state }))
          pingTimer = setInterval(() => send(c, 'ping'), pingMs)
        }
      })
      ws.on('close', (code) => {
        clearTimeout(helloTimer)
        clearInterval(pingTimer)
        clients.delete(c)
        record({ kind: 'ws', event: 'close', code })
      })
    })
  })

  await new Promise((resolve, reject) => {
    server.once('error', reject)
    server.listen(port, '127.0.0.1', resolve)
  })
  const actualPort = server.address().port

  if (opts.bridgeDir) {
    mkdirSync(opts.bridgeDir, { recursive: true })
    const bridge = { schema: 1, name: 'draftsage', host: '127.0.0.1', port: actualPort, token, pid: process.pid, version: '0.1.0-mock', api_version: apiVersion, started_at: startedAt }
    writeFileSync(join(opts.bridgeDir, 'bridge.json'), JSON.stringify(bridge))
  }

  return {
    port: actualPort,
    baseUrl: `http://127.0.0.1:${actualPort}`,
    token,
    requests,
    state,
    setPhase,
    closeClients: (code) => {
      for (const c of clients) c.ws.close(code)
    },
    async stop() {
      for (const c of clients) c.ws.terminate()
      wss.close()
      await new Promise((r) => server.close(r))
    },
  }
}

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`)
  return i > 0 ? process.argv[i + 1] : fallback
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const d = await startMockDaemon({
    port: Number(arg('port', '48410')),
    token: arg('token', 'dev-token'),
    bridgeDir: arg('bridge-dir'),
    logFile: arg('log'),
  })
  console.log(JSON.stringify({ kind: 'server', port: d.port, bridge_dir: arg('bridge-dir') ?? null }))
}
