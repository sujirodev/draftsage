// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "scheme_path.h"

#include <cstring>

namespace draftsage {

bool is_inside(const std::filesystem::path& root, const std::filesystem::path& candidate) {
    std::filesystem::path c = candidate.lexically_normal();
    c.make_preferred();
    std::filesystem::path r = root.lexically_normal();
    r.make_preferred();

    const auto& cs = c.native();
    const auto& rs = r.native();

    if (cs.length() < rs.length())
        return false;

#ifdef _WIN32
    if (_wcsnicmp(cs.data(), rs.data(), rs.length()) != 0)
        return false;
#else
    if (std::memcmp(cs.data(), rs.data(), rs.length() * sizeof(rs[0])) != 0)
        return false;
#endif

    // Apos casar o prefixo da raiz, o candidato ou termina ali (igual a raiz) ou
    // tem um separador em seguida; senao aceitaria "<root>foo" como dentro de "<root>".
    if (cs.length() > rs.length() &&
        cs[rs.length()] != std::filesystem::path::preferred_separator)
        return false;

    return true;
}

ResolvedPath resolve_scheme_path(const std::filesystem::path& panel_root,
                                 const std::string& url_path) {
    if (panel_root.empty())
        return {ResolveStatus::kEmptyRoot, {}};

    // Descarta a query string (primeiro '?').
    std::string rel = url_path;
    if (const auto q = rel.find('?'); q != std::string::npos)
        rel = rel.substr(0, q);

    // Tira a barra inicial para montar caminho relativo a raiz.
    while (!rel.empty() && (rel.front() == '/' || rel.front() == '\\'))
        rel.erase(rel.begin());

    // Raiz pura ou diretorio (termina em barra): serve index.html.
    if (rel.empty() || rel.back() == '/' || rel.back() == '\\')
        rel += "index.html";

    std::filesystem::path candidate = (panel_root / std::filesystem::path(rel)).lexically_normal();

    if (!is_inside(panel_root, candidate))
        return {ResolveStatus::kTraversal, {}};

    return {ResolveStatus::kOk, candidate};
}

}  // namespace draftsage
