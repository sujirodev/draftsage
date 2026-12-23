// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - validacao do ponteiro runtime\active (RF-04, C-05).
// Uma linha com o diretorio absoluto da versao em uso. Ausente/vazio/relativo/
// fora de {app}\versions\ = sem injecao. Logica pura (sem IO).
#pragma once

#include <filesystem>
#include <optional>
#include <string>

namespace draftsage {

enum class ActiveStatus {
    kOk,
    kEmpty,       // arquivo ausente ou vazio
    kRelative,    // caminho relativo (recusado)
    kOutside,     // fora de {app}\versions\ (recusado)
};

struct ActiveResult {
    ActiveStatus status;
    std::filesystem::path version_dir;  // valido so em kOk
};

// Valida o conteudo do arquivo `active` contra a raiz {app}\versions\.
// Faz trim de espacos/BOM/aspas e quebras de linha.
ActiveResult validate_active(const std::string& active_contents,
                             const std::filesystem::path& versions_root);

}  // namespace draftsage
