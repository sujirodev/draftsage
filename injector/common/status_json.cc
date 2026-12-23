// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "status_json.h"

#include "json_min.h"

namespace draftsage {

namespace {
const char* b(bool v) { return v ? "true" : "false"; }
}  // namespace

std::string serialize_status(const InjectorStatus& s, const std::string& ts_iso8601) {
    std::string out = "{\n";
    out += "  \"schema\": 1,\n";
    out += "  \"core_version\": \"" + json_min::escape(s.core_version) + "\",\n";
    out += "  \"cef_version\": \"" + json_min::escape(s.cef_version) + "\",\n";
    out += "  \"cef_major\": " + std::to_string(s.cef_major) + ",\n";
    out += std::string("  \"cef_supported\": ") + b(s.cef_supported) + ",\n";
    out += "  \"pid\": " + std::to_string(s.pid) + ",\n";
    out += "  \"hooks\": {\n";
    out += std::string("    \"iat_browser\": ") + b(s.iat_browser) + ",\n";
    out += std::string("    \"iat_renderer\": ") + b(s.iat_renderer) + ",\n";
    out += std::string("    \"create_process\": ") + b(s.create_process) + ",\n";
    out += std::string("    \"scheme\": ") + b(s.scheme) + "\n";
    out += "  },\n";
    out += std::string("  \"panel_loaded\": ") + b(s.panel_loaded) + ",\n";
    if (s.last_error)
        out += "  \"last_error\": \"" + json_min::escape(*s.last_error) + "\",\n";
    else
        out += "  \"last_error\": null,\n";
    out += "  \"ts\": \"" + json_min::escape(ts_iso8601) + "\"\n";
    out += "}\n";
    return out;
}

}  // namespace draftsage
