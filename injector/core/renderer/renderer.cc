// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Fluxo de hooks do renderer derivado de PenguLoader (MIT),
// core/src/renderer/renderer.cc. Copyright (c) 2024 Pengu Loader.
// Diferenca da v1 draftsage: nada de V8 nativo; o preload (JS) cria
// window.__draftsageHost sozinho, entao aqui so rodamos o eval sincrono. Antes do
// eval, o texto recebe o nonce de sessao, a lista de plugins habilitados e o
// DataStore dos plugins (spec 06), como o LoadPlugins do Pengu.
#include "renderer.h"

#include <string>
#include <vector>

#include "cef_glue.h"
#include "context.h"
#include "iat.h"
#include "json_min.h"
#include "plugins.h"
#include "win_support.h"

#include "include/capi/cef_app_capi.h"
#include "include/capi/cef_browser_capi.h"
#include "include/capi/cef_frame_capi.h"
#include "include/capi/cef_render_process_handler_capi.h"
#include "include/capi/cef_v8_capi.h"
#include "include/capi/cef_values_capi.h"

// Gerado no build a partir de core/preload/preload.js (ver preload.cmake).
#include "preload.g.h"

namespace draftsage::core {

namespace {

constexpr char kLibcef[] = "libcef.dll";

using ExecuteProcessFn = int (*)(const cef_main_args_t*, cef_app_t*, void*);
ExecuteProcessFn g_orig_execute_process = nullptr;

bool g_is_main = false;
std::string g_nonce;

decltype(cef_render_process_handler_t::on_context_created) g_orig_context_created = nullptr;
decltype(cef_render_process_handler_t::on_browser_created) g_orig_browser_created = nullptr;
decltype(cef_app_t::get_render_process_handler) g_orig_get_handler = nullptr;

bool url_is_main_page(const cef_string_t* url) {
    const std::string u = draftsage::cef::to_utf8(url);
    return u.rfind("https://riot:", 0) == 0 && u.size() >= 11 &&
           u.compare(u.size() - 11, 11, "/index.html") == 0;
}

void replace_once(std::string& text, const std::string& marker, const std::string& value) {
    if (const auto pos = text.find(marker); pos != std::string::npos)
        text.replace(pos, marker.size(), value);
}

// Texto final do preload: marcadores trocados por literais JS seguros (strings
// escapadas; o DataStore vai como string e o preload faz JSON.parse).
std::string build_preload() {
    std::string text(reinterpret_cast<const char*>(kPreloadScript), kPreloadScriptSize);
    const auto& la = ctx().local_appdata;
    std::vector<std::string> plugins;
    std::string datastore;
    if (!la.empty()) {
        const auto cfg = parse_plugins_config(win::read_file(la / "plugins.json").value_or(""),
                                              la / "plugins");
        if (!cfg.enabled.empty())
            plugins = filter_enabled(scan_plugin_entries(cfg.dir), cfg.enabled);
        datastore = win::read_file(la / "plugins-datastore.json").value_or("");
    }
    replace_once(text, "'@DRAFTSAGE_NONCE@'", "\"" + json_min::escape(g_nonce) + "\"");
    replace_once(text, "/*@DRAFTSAGE_PLUGINS@*/[]", json_string_array(plugins));
    replace_once(text, "'@DRAFTSAGE_DATASTORE@'", "\"" + json_min::escape(datastore) + "\"");
    return text;
}

void run_preload(cef_v8context_t* context) {
    cef_v8value_t* retval = nullptr;
    cef_v8exception_t* exception = nullptr;

    // O preload vem como UTF-8; converte para UTF-16 para o eval.
    const std::u16string script = draftsage::cef::to_utf16(build_preload());
    cef_string_t code{};
    code.str = reinterpret_cast<char16*>(const_cast<char16_t*>(script.c_str()));
    code.length = script.length();

    auto url = u"https://draftsage/@/preload"_s;
    context->eval(context, &code, &url, 1, &retval, &exception);

    if (retval) retval->base.release(&retval->base);
    if (exception) exception->base.release(&exception->base);
    ctx().status.panel_loaded = true;
}

void CEF_CALLBACK hooked_on_context_created(cef_render_process_handler_t* self,
                                            cef_browser_t* browser, cef_frame_t* frame,
                                            cef_v8context_t* context) {
    // Idempotente (RF-20): so no frame principal e so uma vez por contexto.
    if (g_is_main && frame) {
        cef_string_userfree_t url = frame->get_url(frame);
        const bool main_page = url_is_main_page(url);
        draftsage::cef::free_userfree(url);
        if (main_page)
            run_preload(context);
    }
    if (g_orig_context_created)
        g_orig_context_created(self, browser, frame, context);
}

void CEF_CALLBACK hooked_on_browser_created(cef_render_process_handler_t* self,
                                            cef_browser_t* browser,
                                            cef_dictionary_value_t* extra_info) {
    cef_string_t key = u"draftsage_main"_s;
    g_is_main = extra_info && extra_info->has_key(extra_info, &key);
    if (g_is_main) {
        cef_string_t nonce_key = u"draftsage_nonce"_s;
        cef_string_userfree_t nonce = extra_info->get_string(extra_info, &nonce_key);
        g_nonce = draftsage::cef::to_utf8(nonce);
        draftsage::cef::free_userfree(nonce);
    }
    if (g_orig_browser_created)
        g_orig_browser_created(self, browser, extra_info);
}

cef_render_process_handler_t* CEF_CALLBACK hooked_get_render_process_handler(cef_app_t* self) {
    cef_render_process_handler_t* handler = g_orig_get_handler ? g_orig_get_handler(self) : nullptr;
    if (!handler)
        return handler;

    // Idempotencia: so troca o ponteiro se ainda nao for o nosso.
    if (handler->on_context_created != hooked_on_context_created) {
        g_orig_context_created = handler->on_context_created;
        handler->on_context_created = hooked_on_context_created;
    }
    if (handler->on_browser_created != hooked_on_browser_created) {
        g_orig_browser_created = handler->on_browser_created;
        handler->on_browser_created = hooked_on_browser_created;
    }
    return handler;
}

int CEF_CALLBACK hooked_execute_process(const cef_main_args_t* args, cef_app_t* app, void* sandbox) {
    if (app && app->get_render_process_handler != hooked_get_render_process_handler) {
        g_orig_get_handler = app->get_render_process_handler;
        app->get_render_process_handler = hooked_get_render_process_handler;
    }
    return g_orig_execute_process(args, app, sandbox);
}

}  // namespace

void hook_renderer_process() {
    g_orig_execute_process = reinterpret_cast<ExecuteProcessFn>(iat::patch(
        nullptr, kLibcef, "cef_execute_process", reinterpret_cast<void*>(hooked_execute_process)));
    ctx().status.iat_renderer = g_orig_execute_process != nullptr;
}

}  // namespace draftsage::core
