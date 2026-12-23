// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - tipos MIME por extensao.
// Logica pura, sem CEF nem Win32, para rodar nos testes de unidade.
#pragma once

#include <string>

namespace draftsage {

// Retorna o MIME para a extensao do caminho (ex.: "index.js" -> "text/javascript").
// Comparacao sem distincao de caixa. Desconhecido ou sem extensao: "application/octet-stream".
std::string mime_for_path(const std::string& path);

// Verdadeiro se o MIME nunca deve ser cacheado pelo client (JS e JSON do painel).
bool mime_is_no_store(const std::string& mime);

}  // namespace draftsage
