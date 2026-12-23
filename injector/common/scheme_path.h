// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - resolucao de caminho do scheme https://draftsage/.
// Logica pura (std::filesystem), sem CEF. Protege contra path traversal.
//
// Derivado de PenguLoader (MIT), core/src/browser/path_guard.h e assets.cc.
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
#pragma once

#include <filesystem>
#include <optional>
#include <string>

namespace draftsage {

// is_inside: verdadeiro se `candidate`, apos normalizacao lexica, esta contido
// em `root` (ou e igual a ele). Nao resolve symlinks. No Windows a comparacao e
// sem distincao de caixa. Derivado de path_guard.h do Pengu (MIT).
bool is_inside(const std::filesystem::path& root, const std::filesystem::path& candidate);

enum class ResolveStatus {
    kOk,              // caminho valido dentro da raiz
    kTraversal,       // tentou sair da raiz (../ etc.)
    kEmptyRoot,       // raiz nao configurada
};

struct ResolvedPath {
    ResolveStatus status;
    std::filesystem::path full;  // caminho absoluto resolvido (valido so em kOk)
};

// Resolve a parte-caminho de uma URL (ja sem o prefixo "https://draftsage", ex.:
// "/panel/index.js" ou "/panel/") contra a raiz do painel.
// - query string (apos o primeiro '?') e descartada;
// - "/" ou caminho terminando em "/" vira ".../index.html";
// - garante que o resultado fique dentro de `panel_root`.
// Nao toca o disco; existencia do arquivo e checada pelo chamador.
ResolvedPath resolve_scheme_path(const std::filesystem::path& panel_root,
                                 const std::string& url_path);

}  // namespace draftsage
