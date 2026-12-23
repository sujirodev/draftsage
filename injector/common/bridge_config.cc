// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "bridge_config.h"

#include "json_min.h"

namespace draftsage {

std::optional<BridgeConfig> parse_bridge_json(const std::string& bridge_json) {
    auto port = json_min::get_int(bridge_json, "port");
    auto token = json_min::get_string(bridge_json, "token");
    if (!port || *port <= 0 || *port > 65535 || !token || token->empty())
        return std::nullopt;

    std::string host = json_min::get_string(bridge_json, "host").value_or("127.0.0.1");
    // So aceita loopback; o injetor nunca aponta o painel para fora da maquina.
    if (host != "127.0.0.1")
        host = "127.0.0.1";

    BridgeConfig cfg;
    cfg.base_url = "http://" + host + ":" + std::to_string(*port);
    cfg.token = *token;
    return cfg;
}

std::string bridge_config_response(const BridgeConfig& cfg) {
    return "{\"base_url\":\"" + json_min::escape(cfg.base_url) +
           "\",\"token\":\"" + json_min::escape(cfg.token) + "\"}";
}

int app_port_from_cmdline(std::wstring_view cmdline) {
    constexpr std::wstring_view kArg = L"--app-port=";
    for (size_t pos = cmdline.find(kArg); pos != std::wstring_view::npos;
         pos = cmdline.find(kArg, pos + 1)) {
        // Inicio de argumento: comeco da linha, espaco ou aspas.
        if (pos != 0 && cmdline[pos - 1] != L' ' && cmdline[pos - 1] != L'"')
            continue;
        long port = 0;
        size_t i = pos + kArg.size();
        const size_t start = i;
        while (i < cmdline.size() && cmdline[i] >= L'0' && cmdline[i] <= L'9' && port <= 65535)
            port = port * 10 + (cmdline[i++] - L'0');
        if (i == start || port <= 0 || port > 65535)
            return 0;
        return static_cast<int>(port);
    }
    return 0;
}

bool origin_allowed(const std::string& origin, int app_port) {
    if (app_port <= 0)
        return false;
    const std::string port = std::to_string(app_port);
    return origin == "https://127.0.0.1:" + port || origin == "https://riot:" + port;
}

}  // namespace draftsage
