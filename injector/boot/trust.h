// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - integridade do core antes de injetar (RF-05, V-10).
//
// Sem certificado comercial, a politica da v1 (ADR-007 na spec 03) e: so injetar
// um core que vive numa pasta protegida por ACL de admin, isto e, cujo dono e
// cuja DACL so dao escrita a SYSTEM, Administradores ou TrustedInstaller
// (allowlist; qualquer outro SID, inclusive o do proprio usuario, recusa).
// Assim um processo do usuario sem elevacao nao consegue trocar a DLL
// que roda dentro do client. Authenticode fica para a v2 (quando houver cert).
#pragma once

#include <filesystem>

namespace draftsage::trust {

enum class Verdict {
    kTrusted,
    kWritableByNonAdmin,  // a pasta/DLL aceita escrita de nao-admin: recusa
    kMissing,             // DLL ausente
    kError,               // nao foi possivel ler a seguranca: recusa (fail-safe)
};

// Verifica a DLL do core e o diretorio que a contem.
Verdict verify_core(const std::filesystem::path& core_dll);

const char* verdict_text(Verdict v);

}  // namespace draftsage::trust
