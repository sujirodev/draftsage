// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - plugins da comunidade do Pengu (spec 06). Logica pura:
// leitura do plugins.json, varredura da pasta, resolucao de https://plugins/,
// shims de modulo, Range e nonce. Sem CEF nem Win32, para os testes de unidade.
//
// Regras de resolucao e shims derivados de PenguLoader (MIT),
// core/src/browser/assets.cc e core/src/renderer/renderer.cc.
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
#pragma once

#include <cstddef>
#include <filesystem>
#include <functional>
#include <optional>
#include <string>
#include <vector>

#include "scheme_path.h"

namespace draftsage {

// Pasta do nosso painel publicado como plugin do Pengu (C-19): nunca carregada
// como plugin de terceiro, para o painel nao rodar duas vezes.
inline constexpr char kPanelPluginDir[] = "draftsage";

struct PluginsConfig {
    std::filesystem::path dir;          // pasta de plugins efetiva
    std::vector<std::string> enabled;   // entradas habilitadas ("x/index.js", "x.js", "@a/x/index.js")
};

// Le o plugins.json gravado pelo daemon. "plugins_dir" (UTF-8, absoluto) troca a
// pasta; vazio, ausente ou relativo usa `default_dir`. "enabled" e a lista de
// entradas ligadas; ausente = nenhuma (tudo desligado por padrao).
PluginsConfig parse_plugins_config(const std::string& json, const std::filesystem::path& default_dir);

// Entradas no formato do Pengu, em ordem alfabetica: "x.js" (arquivo de topo),
// "x/index.js" e "@autor/x/index.js". Ignora nomes iniciados por '_' ou '.',
// o namespace "@default" e a pasta "draftsage". Pasta inexistente = lista vazia.
std::vector<std::string> scan_plugin_entries(const std::filesystem::path& root);

// Entradas do scan que estao habilitadas (comparacao sem caixa), na ordem do scan.
std::vector<std::string> filter_enabled(const std::vector<std::string>& scanned,
                                        const std::vector<std::string>& enabled);

// Verdadeiro se o caminho relativo (separador '/') pertence a um plugin
// habilitado: dentro da pasta da entrada ("x/" ou "@a/x/") ou igual a um ".js"
// de topo. A pasta "draftsage" nunca e servida.
bool plugin_path_allowed(const std::string& rel, const std::vector<std::string>& enabled);

// Decodifica %XX (bytes UTF-8). Sequencia invalida fica como esta.
std::string percent_decode(const std::string& s);

struct PluginResolve {
    ResolveStatus status = ResolveStatus::kEmptyRoot;
    std::filesystem::path full;  // arquivo final (valido em kOk)
    std::string rel;             // caminho relativo final com '/', para o allowlist
    std::string query;           // texto apos o primeiro '?', sem o '?'
    bool js = false;             // resolvido por "/" ou sem extensao: e modulo JS
};

using PathPredicate = std::function<bool(const std::filesystem::path&)>;

// Resolve a parte-caminho de https://plugins/<...> contra `root`, como o Pengu:
// tira a query, decodifica, "/" final vira "index.js", sem extensao tenta
// "<x>.js" e depois "<x>/index.js". Guarda de traversal igual a do scheme do
// painel. Nao checa existencia do arquivo final; is_file/is_dir sao injetados.
PluginResolve resolve_plugin_path(const std::filesystem::path& root, const std::string& url_path,
                                  const PathPredicate& is_file, const PathPredicate& is_dir);

// Modulo sintetico para um pedido de script (import) de `path` com `query`
// (Pengu assets.cc): "?url" e midia/imagem/fonte -> URL; "?raw" -> texto;
// .css -> injeta <link rel=stylesheet>; .json -> JSON.parse. nullptr = servir o arquivo.
const char* module_shim(const std::string& path, const std::string& query);

struct ByteRange {
    size_t start = 0;
    size_t end = 0;  // inclusivo
};

// Interpreta "bytes=a-b", "bytes=a-" ou "bytes=-n" contra `total` bytes.
// nullopt = intervalo invalido ou fora do arquivo (responder 416).
std::optional<ByteRange> parse_range(const std::string& header, size_t total);

// Comparacao em tempo constante do nonce de sessao. Esperado vazio nunca casa.
bool nonce_equals(const std::string& expected, const std::string& got);

// Array JS/JSON de strings: ["a","b"].
std::string json_string_array(const std::vector<std::string>& items);

}  // namespace draftsage
