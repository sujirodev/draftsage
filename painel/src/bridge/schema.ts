// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import * as v from 'valibot'

export const HealthSchema = v.looseObject({
  name: v.string(),
  version: v.string(),
  api_version: v.string(),
  pid: v.number(),
  lcu: v.optional(v.string()),
  started_at: v.optional(v.string()),
})
export type Health = v.InferOutput<typeof HealthSchema>

export const BridgeFileSchema = v.looseObject({
  schema: v.number(),
  name: v.literal('draftsage'),
  host: v.string(),
  port: v.number(),
  token: v.string(),
  pid: v.number(),
  api_version: v.string(),
})

export const FeatureSchema = v.looseObject({
  id: v.string(),
  enabled: v.boolean(),
  default_enabled: v.optional(v.boolean()),
  risk: v.optional(v.string()),
  requires: v.optional(v.nullable(v.any())),
  blocked_reason: v.optional(v.nullable(v.string())),
  ack: v.optional(v.nullable(v.any())),
  // AJ-25: por modo de jogo, se a funcao se aplica e se esta ligada no toggle do modo.
  modes: v.optional(v.nullable(v.record(v.string(), v.looseObject({ supported: v.boolean(), enabled: v.boolean() })))),
})
export type Feature = v.InferOutput<typeof FeatureSchema>
export const FeatureListSchema = v.array(FeatureSchema)

// GET /v1/plugins e PUT /v1/plugins/{id} (spec 06).
export const PluginSchema = v.looseObject({
  id: v.string(),
  name: v.string(),
  author: v.optional(v.nullable(v.string())),
  description: v.optional(v.nullable(v.string())),
  enabled: v.boolean(),
  automation: v.optional(v.array(v.string()), []),
  remote_code: v.optional(v.boolean(), false),
  loaded: v.optional(v.boolean(), false),
  error: v.optional(v.nullable(v.string())),
})
export type Plugin = v.InferOutput<typeof PluginSchema>
export const PluginListSchema = v.looseObject({
  source: v.string(),
  plugins_dir: v.string(),
  dir_exists: v.optional(v.boolean(), false),
  restart_required: v.optional(v.boolean(), false),
  plugins: v.array(PluginSchema),
})
export type PluginList = v.InferOutput<typeof PluginListSchema>

const SuggestionItemSchema = v.looseObject({
  champion_id: v.number(),
  score: v.optional(v.number()),
  reason: v.optional(v.string()),
  source: v.optional(v.string()),
})

export const SuggestionsSchema = v.looseObject({
  for_action_id: v.optional(v.nullable(v.number())),
  action_type: v.optional(v.picklist(['pick', 'ban'])),
  champ_select_id: v.optional(v.nullable(v.string())),
  items: v.array(SuggestionItemSchema),
  // AJ-04: lista do advisor mantida enquanto o recalculo nao traz resposta nova.
  stale: v.optional(v.boolean()),
})
export type Suggestions = v.InferOutput<typeof SuggestionsSchema>

export const BuildSchema = v.looseObject({
  champion_id: v.number(),
  position: v.optional(v.nullable(v.string())),
  patch: v.optional(v.string()),
  runes: v.optional(
    v.looseObject({ primary_style_id: v.number(), sub_style_id: v.number(), perk_ids: v.array(v.number()) }),
  ),
  spells: v.optional(v.array(v.number())),
  items: v.optional(v.record(v.string(), v.array(v.number()))),
  stats: v.optional(v.looseObject({ games: v.optional(v.number()), win_rate: v.optional(v.number()) })),
  source: v.optional(v.string()),
  low_sample: v.optional(v.boolean()),
})
export type Build = v.InferOutput<typeof BuildSchema>

// Fatia `matchup` (C-27, spec 05 4.2). Taxas em fracao 0..1; win_rate/games podem vir nulos.
const num = v.optional(v.nullable(v.number()))

const ItemAltSchema = v.looseObject({ item_id: v.number(), win_rate: num, games: num })
const ItemPickSchema = v.looseObject({
  item_id: v.number(),
  slot: num,
  win_rate: num,
  games: num,
  pick_rate: num,
  alternatives: v.optional(v.array(ItemAltSchema)),
  low_sample: v.optional(v.boolean()),
})
const StartSchema = v.looseObject({
  item_ids: v.array(v.number()),
  win_rate: num,
  games: num,
  alternatives: v.optional(v.array(v.looseObject({ item_ids: v.array(v.number()), win_rate: num, games: num }))),
})

export const RuneOptionSchema = v.looseObject({
  id: v.string(),
  label: v.optional(v.string()),
  primary_style_id: v.number(),
  sub_style_id: v.number(),
  perk_ids: v.array(v.number()),
  win_rate: num,
  games: num,
  basis: v.optional(v.picklist(['page', 'keystone'])),
  source: v.optional(v.string()),
  perks: v.optional(v.array(v.looseObject({ perk_id: v.number(), win_rate: num, games: num }))),
  low_sample: v.optional(v.boolean()),
})
export type RuneOption = v.InferOutput<typeof RuneOptionSchema>
export type ItemPick = v.InferOutput<typeof ItemPickSchema>

export const MatchupSchema = v.looseObject({
  status: v.string(),
  champ_select_id: v.optional(v.nullable(v.string())),
  my_position: v.optional(v.nullable(v.string())),
  position_source: v.optional(v.nullable(v.string())),
  manual_ignored: v.optional(v.boolean()),
  my_champion_id: num,
  opponents: v.optional(v.array(v.looseObject({ champion_id: v.number(), state: v.optional(v.string()), p_lane: num }))),
  p_unknown: num,
  primary_opponent: v.optional(v.nullable(v.looseObject({ champion_id: v.number(), p_lane: num, pinned: v.optional(v.boolean()) }))),
  pin: v.optional(v.nullable(v.looseObject({ champion_id: num, position: v.optional(v.nullable(v.string())) }))),
  scope: v.optional(v.nullable(v.string())),
  source: v.optional(v.nullable(v.string())),
  patch: v.optional(v.nullable(v.string())),
  tier: v.optional(v.nullable(v.string())),
  summary: v.optional(v.nullable(v.looseObject({ win_rate: num, games: num }))),
  low_sample: v.optional(v.boolean()),
  runes_options: v.optional(v.array(RuneOptionSchema)),
  arsenal: v.optional(
    v.nullable(
      v.looseObject({
        source: v.optional(v.nullable(v.string())),
        start: v.optional(v.nullable(StartSchema)),
        boots: v.optional(v.nullable(ItemPickSchema)),
        core_order: v.optional(v.array(ItemPickSchema)),
        situational: v.optional(v.array(ItemAltSchema)),
      }),
    ),
  ),
  fetched_at: v.optional(v.nullable(v.string())),
  error: v.optional(v.nullable(v.any())),
})
export type Matchup = v.InferOutput<typeof MatchupSchema>

// Fatia `arena` (AJ-25): parceiros do trio, duplas (taxa de top 3), augments e itens.
const DuoSchema = v.looseObject({ champion_id: v.number(), win_rate: num, games: num, pick_rate: num })
export const ArenaSchema = v.looseObject({
  status: v.string(),
  champ_select_id: v.optional(v.nullable(v.string())),
  my_champion_id: num,
  partners: v.optional(
    v.array(v.looseObject({ cell_id: num, champion_id: num, state: v.optional(v.string()) })),
    [],
  ),
  partner_champion_id: num,
  duos_for_me: v.optional(v.array(DuoSchema), []),
  duos_for_partner: v.optional(v.array(DuoSchema), []),
  augments: v.optional(
    v.array(v.looseObject({ augment_id: v.number(), slot: num, win_rate: num, games: num })),
    [],
  ),
  items: v.optional(v.nullable(v.record(v.string(), v.array(v.number())))),
  source: v.optional(v.nullable(v.string())),
  error: v.optional(v.nullable(v.string())),
})
export type Arena = v.InferOutput<typeof ArenaSchema>

// Fatia `auto_accept` (AJ-10): ultima decisao do aceite automatico.
export const AutoAcceptSchema = v.looseObject({
  last: v.nullable(
    v.looseObject({
      episode: v.number(),
      outcome: v.string(),
      reason: v.optional(v.nullable(v.string())),
      delay_ms: num,
      at: v.optional(v.string()),
    }),
  ),
})
export type AutoAccept = v.InferOutput<typeof AutoAcceptSchema>

// Modo replay de dev (AJ-05): o daemon esta ligado a um FakeLcu tocando um cenario.
export const ReplaySchema = v.looseObject({
  active: v.literal(true),
  scenario: v.string(),
  status: v.picklist(['waiting', 'playing', 'paused', 'finished']),
  t_ms: v.number(),
  duration_ms: v.optional(v.number()),
  speed: v.optional(v.number()),
})
export type Replay = v.InferOutput<typeof ReplaySchema>

export const StateSchema = v.looseObject({
  rev: v.number(),
  connection: v.optional(v.looseObject({ state: v.string() })),
  gameflow: v.optional(v.looseObject({ phase: v.string() })),
  champ_select: v.optional(v.nullable(v.looseObject({ id: v.string() }))),
  features: v.optional(v.array(FeatureSchema)),
  builds: v.optional(v.looseObject({ current: v.optional(v.nullable(BuildSchema)), status: v.optional(v.string()) })),
  suggestions: v.optional(v.nullable(SuggestionsSchema)),
  advisor: v.optional(
    v.looseObject({
      key: v.optional(v.picklist(['configured', 'missing'])),
      backend: v.optional(v.nullable(v.string())),
      backend_setting: v.optional(v.string()),
      cli_available: v.optional(v.boolean()),
      cli_model: v.optional(v.string()),
    }),
  ),
})
export type DaemonState = v.InferOutput<typeof StateSchema> & Record<string, unknown>

export const WelcomeSchema = v.looseObject({
  type: v.literal('welcome'),
  api_version: v.string(),
  rev: v.number(),
  seq: v.number(),
  state: StateSchema,
})
export type Welcome = v.InferOutput<typeof WelcomeSchema>

export const EnvelopeSchema = v.looseObject({
  v: v.literal(1),
  type: v.string(),
  seq: v.number(),
  rev: v.number(),
  ts: v.optional(v.string()),
  data: v.optional(v.any()),
})
export type Envelope = v.InferOutput<typeof EnvelopeSchema>

export const ErrorBodySchema = v.object({
  error: v.looseObject({ code: v.string(), message: v.string() }),
})

export const SUPPORTED_API_MAJOR = 1

export function apiMajor(version: string): number {
  return Number.parseInt(version.split('.')[0] ?? '', 10)
}

export function parse<T extends v.GenericSchema>(schema: T, data: unknown): v.InferOutput<T> | null {
  const r = v.safeParse(schema, data)
  return r.success ? r.output : null
}
