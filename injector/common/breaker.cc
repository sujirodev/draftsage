// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "breaker.h"

#include "json_min.h"

namespace draftsage {

BreakerState parse_breaker(const std::string& json) {
    BreakerState s;
    if (auto v = json_min::get_int(json, "schema")) s.schema = static_cast<int>(*v);
    if (auto v = json_min::get_int(json, "consecutive_failures"))
        s.consecutive_failures = static_cast<int>(*v);
    if (auto v = json_min::get_int(json, "max_failures"))
        s.max_failures = static_cast<int>(*v);
    if (auto v = json_min::get_bool(json, "tripped")) s.tripped = *v;

    if (s.max_failures < 1) s.max_failures = kDefaultMaxFailures;
    if (s.consecutive_failures < 0) s.consecutive_failures = 0;
    // Reconcilia tripped com o contador (defesa contra arquivo inconsistente).
    s.tripped = s.tripped || s.consecutive_failures >= s.max_failures;
    return s;
}

BreakerDecision decide_launch(const BreakerState& current) {
    if (current.tripped)
        return {false, current};

    BreakerState next = current;
    ++next.consecutive_failures;
    next.tripped = next.consecutive_failures >= next.max_failures;
    return {true, next};
}

BreakerState healthy(const BreakerState& current) {
    BreakerState s = current;
    s.consecutive_failures = 0;
    s.tripped = false;
    return s;
}

std::string serialize_breaker(const BreakerState& s, const std::string& ts_iso8601) {
    std::string out = "{\n";
    out += "  \"schema\": " + std::to_string(s.schema) + ",\n";
    out += "  \"consecutive_failures\": " + std::to_string(s.consecutive_failures) + ",\n";
    out += "  \"max_failures\": " + std::to_string(s.max_failures) + ",\n";
    out += "  \"last_launch_ts\": \"" + json_min::escape(ts_iso8601) + "\",\n";
    out += std::string("  \"tripped\": ") + (s.tripped ? "true" : "false") + "\n";
    out += "}\n";
    return out;
}

}  // namespace draftsage
