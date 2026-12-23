// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "active_pointer.h"

#include "scheme_path.h"  // is_inside

namespace draftsage {

namespace {

std::string trim(const std::string& in) {
    size_t a = 0, b = in.size();
    // Remove BOM UTF-8 inicial.
    if (b >= 3 && static_cast<unsigned char>(in[0]) == 0xEF &&
        static_cast<unsigned char>(in[1]) == 0xBB && static_cast<unsigned char>(in[2]) == 0xBF)
        a = 3;
    auto is_trim = [](char c) {
        return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '"' || c == '\'';
    };
    while (a < b && is_trim(in[a])) ++a;
    while (b > a && is_trim(in[b - 1])) --b;
    return in.substr(a, b - a);
}

}  // namespace

ActiveResult validate_active(const std::string& active_contents,
                             const std::filesystem::path& versions_root) {
    const std::string line = trim(active_contents);
    if (line.empty())
        return {ActiveStatus::kEmpty, {}};

    std::filesystem::path p(line);
    if (p.is_relative())
        return {ActiveStatus::kRelative, {}};

    std::filesystem::path norm = p.lexically_normal();
    if (!is_inside(versions_root, norm))
        return {ActiveStatus::kOutside, {}};
    // Tem que ser subpasta de versions_root, nao a propria raiz.
    if (norm.lexically_normal() == versions_root.lexically_normal())
        return {ActiveStatus::kOutside, {}};

    return {ActiveStatus::kOk, norm};
}

}  // namespace draftsage
