// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - circuit breaker do boot (RF-07, spec 03 4.3).
// boot-state.json: {schema, consecutive_failures, max_failures, last_launch_ts, tripped}.
// O boot incrementa consecutive_failures antes de injetar; o core zera ao
// reportar saude. tripped=true quando consecutive_failures >= max_failures;
// nesse estado o boot lanca limpo ate reativacao manual. Logica pura.
#pragma once

#include <string>

namespace draftsage {

constexpr int kDefaultMaxFailures = 3;

struct BreakerState {
    int schema = 1;
    int consecutive_failures = 0;
    int max_failures = kDefaultMaxFailures;
    bool tripped = false;
};

struct BreakerDecision {
    bool should_inject;      // falso quando o breaker ja disparou
    BreakerState next;       // estado a gravar antes de injetar
};

// Le o estado de boot-state.json (defaults quando ausente/invalido).
BreakerState parse_breaker(const std::string& json);

// Decide o lancamento atual. Se ja tripped: passthrough, estado inalterado.
// Senao: incrementa consecutive_failures, recalcula tripped e autoriza injetar.
BreakerDecision decide_launch(const BreakerState& current);

// Estado saudavel (gravado pelo core quando os hooks sobem): zera o contador.
BreakerState healthy(const BreakerState& current);

// Serializa boot-state.json. `ts_iso8601` vai em last_launch_ts.
std::string serialize_breaker(const BreakerState& s, const std::string& ts_iso8601);

}  // namespace draftsage
