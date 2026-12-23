// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Parte do fluxo de hooks derivada de PenguLoader (MIT), core/src/browser/browser.cc.
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
#include "browser.h"

#include <windows.h>
#include <bcrypt.h>

#include <string>

#include "cef_glue.h"
#include "context.h"
#include "iat.h"
#include "scheme.h"

#include "include/capi/cef_app_capi.h"
#include "include/capi/cef_browser_capi.h"
#include "include/capi/cef_client_capi.h"
#include "include/capi/cef_request_context_capi.h"
#include "include/capi/cef_request_context_handler_capi.h"
#include "include/capi/cef_values_capi.h"

namespace draftsage::core {

namespace {

constexpr char kLibcef[] = "libcef.dll";

using CefInitializeFn = int (*)(const cef_main_args_t*, const cef_settings_t*, cef_app_t*, void*);
using CreateBrowserFn = int (*)(const cef_window_info_t*, cef_client_t*, const cef_string_t*,
                                const cef_browser_settings_t*, cef_dictionary_value_t*,
                                cef_request_context_t*);
using CreateContextFn = cef_request_context_t* (*)(const cef_request_context_settings_t*,
                                                   cef_request_context_handler_t*);
using DictCreateFn = cef_dictionary_value_t* (*)();

CefInitializeFn g_orig_initialize = nullptr;
CreateBrowserFn g_orig_create_browser = nullptr;
CreateContextFn g_orig_create_context = nullptr;

// 128 bits aleatorios em hex: nonce de sessao de _bridge/config (spec 06).
// Falha do gerador deixa o nonce vazio, e vazio nunca casa (painel fica sem token).
std::string make_nonce() {
    unsigned char raw[16]{};
    if (BCryptGenRandom(nullptr, raw, sizeof(raw), BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0)
        return {};
    static const char kHex[] = "0123456789abcdef";
    std::string out;
    for (unsigned char b : raw) {
        out += kHex[b >> 4];
        out += kHex[b & 0xF];
    }
    return out;
}

bool url_is_bootstrap(const cef_string_t* url) {
    const std::string u = draftsage::cef::to_utf8(url);
    return u.rfind("https://riot:", 0) == 0 &&
           u.size() >= 15 && u.compare(u.size() - 15, 15, "/bootstrap.html") == 0;
}

int CEF_CALLBACK hooked_initialize(const cef_main_args_t* args, const cef_settings_t* settings,
                                   cef_app_t* app, void* sandbox) {
    // v1 enxuta: nenhuma alteracao de linha de comando (RF-13). Passthrough.
    return g_orig_initialize(args, settings, app, sandbox);
}

int CEF_CALLBACK hooked_create_browser(const cef_window_info_t* window_info, cef_client_t* client,
                                       const cef_string_t* url,
                                       const cef_browser_settings_t* settings,
                                       cef_dictionary_value_t* extra_info,
                                       cef_request_context_t* request_context) {
    if (url && url_is_bootstrap(url)) {
        if (extra_info == nullptr) {
            auto create = reinterpret_cast<DictCreateFn>(
                GetProcAddress(GetModuleHandleW(L"libcef.dll"), "cef_dictionary_value_create"));
            if (create)
                extra_info = create();
        }
        if (extra_info) {
            cef_string_t key = u"draftsage_main"_s;
            extra_info->set_null(extra_info, &key);
            // O renderer le o nonce aqui e o injeta no preload (nunca no window).
            cef_string_t nonce_key = u"draftsage_nonce"_s;
            draftsage::cef::OwnedStr nonce(ctx().nonce);
            extra_info->set_string(extra_info, &nonce_key, &nonce.value);
        }
    }
    return g_orig_create_browser(window_info, client, url, settings, extra_info, request_context);
}

cef_request_context_t* CEF_CALLBACK hooked_create_context(
    const cef_request_context_settings_t* settings, cef_request_context_handler_t* handler) {
    cef_request_context_t* context = g_orig_create_context(settings, handler);
    if (context) {
        register_scheme(context);
        ctx().status.scheme = true;
        // O init gravou o status antes de existir request context; regrava para
        // refletir scheme=true e zerar o circuit breaker (saude do browser).
        flush_status();
    }
    return context;
}

}  // namespace

void hook_browser_process() {
    ctx().nonce = make_nonce();
    g_orig_initialize = reinterpret_cast<CefInitializeFn>(
        iat::patch(nullptr, kLibcef, "cef_initialize", reinterpret_cast<void*>(hooked_initialize)));
    g_orig_create_browser = reinterpret_cast<CreateBrowserFn>(iat::patch(
        nullptr, kLibcef, "cef_browser_host_create_browser",
        reinterpret_cast<void*>(hooked_create_browser)));
    g_orig_create_context = reinterpret_cast<CreateContextFn>(iat::patch(
        nullptr, kLibcef, "cef_request_context_create_context",
        reinterpret_cast<void*>(hooked_create_context)));

    // iat_browser reflete os hooks funcionais do browser (create_browser +
    // create_context). Import ausente vira no-op logado pelo status.
    ctx().status.iat_browser = g_orig_create_browser != nullptr && g_orig_create_context != nullptr;
}

}  // namespace draftsage::core
