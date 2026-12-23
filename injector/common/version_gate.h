// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - gate de versao do CEF (RF-12). Logica pura.
// Antes de qualquer hook, o major de cef_version_info(0) precisa bater com o
// embutido e o cef_api_hash(0) precisa bater com CEF_API_HASH_PLATFORM dos
// headers. Qualquer divergencia = nenhum hook (CA-04). Sem dialogo.
#pragma once

#include <optional>
#include <string>

namespace draftsage {

// Extrai o major de uma string de versao do CEF (ex.: "108.4.13+..." -> 108).
std::optional<int> parse_cef_major(const std::string& version);

struct VersionVerdict {
    bool supported;
    std::string reason;  // motivo legivel para log/status (vazio quando supported)
};

// Decide se os hooks podem subir. Comparacao estrita de major e api_hash.
VersionVerdict check_cef_version(int observed_major, const std::string& observed_api_hash,
                                 int expected_major, const std::string& expected_api_hash);

}  // namespace draftsage
