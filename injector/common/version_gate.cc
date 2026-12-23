// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "version_gate.h"

#include <cctype>

namespace draftsage {

std::optional<int> parse_cef_major(const std::string& version) {
    size_t i = 0;
    while (i < version.size() && std::isspace(static_cast<unsigned char>(version[i]))) ++i;
    if (i >= version.size() || !std::isdigit(static_cast<unsigned char>(version[i])))
        return std::nullopt;
    int v = 0;
    while (i < version.size() && std::isdigit(static_cast<unsigned char>(version[i]))) {
        v = v * 10 + (version[i] - '0');
        ++i;
    }
    return v;
}

VersionVerdict check_cef_version(int observed_major, const std::string& observed_api_hash,
                                 int expected_major, const std::string& expected_api_hash) {
    if (observed_major != expected_major) {
        return {false, "major do CEF " + std::to_string(observed_major) +
                           " diferente do suportado " + std::to_string(expected_major)};
    }
    if (observed_api_hash != expected_api_hash) {
        return {false, "api_hash do CEF diferente do suportado (mesmo major " +
                           std::to_string(expected_major) + ")"};
    }
    return {true, {}};
}

}  // namespace draftsage
