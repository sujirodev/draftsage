// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - bootstrap IFEO (RF-01, RF-02, RF-03).
//
// Derivado de PenguLoader (MIT), core/src/bootstrap.cc.
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
//
// Diferencas da v1 draftsage: sem MessageBox (RNF-02, o client sempre abre sem
// UI nativa); boot separado do core; a DLL injetada vem do ponteiro `active`.
#pragma once

#include <windows.h>

#include <filesystem>

namespace draftsage::bootstrap {

// Lanca LeagueClientUx.exe com a command line original, remove o debug object,
// reparenta sob o processo pai (best effort), injeta `inject_dll` (vazio =
// passthrough), retoma e aguarda o client fechar. Retorna 0 sempre que o client
// foi criado; 1 se nem a criacao do processo foi possivel.
int launch(wchar_t* command_line, const std::filesystem::path& inject_dll);

}  // namespace draftsage::bootstrap
