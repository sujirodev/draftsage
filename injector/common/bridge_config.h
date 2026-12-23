// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - leitura do bridge.json do daemon (C-07) e montagem da
// resposta de https://draftsage/_bridge/config (C-09). Logica pura.
#pragma once

#include <optional>
#include <string>
#include <string_view>

namespace draftsage {

struct BridgeConfig {
    std::string base_url;  // ex.: "http://127.0.0.1:48410"
    std::string token;
};

// Converte o texto do bridge.json em {base_url, token}. Usa host (default
// "127.0.0.1"), port e token. Retorna nullopt se faltar port ou token.
std::optional<BridgeConfig> parse_bridge_json(const std::string& bridge_json);

// Resposta JSON de _bridge/config: {"base_url":"...","token":"..."}.
std::string bridge_config_response(const BridgeConfig& cfg);

// Porta da UX (argumento --app-port=N do LeagueClientUx). 0 se ausente ou invalida.
// Nao confunde com --riotclient-app-port (porta do Riot Client).
int app_port_from_cmdline(std::wstring_view cmdline);

// Verdadeiro so para a origem da propria UX: https://127.0.0.1:<app_port> ou o
// legado https://riot:<app_port>. Outras portas do loopback (ex.: Riot Client) e
// iframes de terceiros ficam de fora. app_port 0 nao libera nenhuma origem.
bool origin_allowed(const std::string& origin, int app_port);

}  // namespace draftsage
