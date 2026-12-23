// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Host https://plugins/ (spec 06) derivado de PenguLoader (MIT),
// core/src/browser/assets.cc. Copyright (c) 2024 Pengu Loader.
#include "scheme.h"

#include <algorithm>
#include <cctype>
#include <cstring>
#include <string>
#include <vector>

#include "bridge_config.h"
#include "cef_glue.h"
#include "context.h"
#include "mime.h"
#include "plugins.h"
#include "scheme_path.h"
#include "win_support.h"

#include "include/capi/cef_resource_handler_capi.h"
#include "include/capi/cef_response_capi.h"
#include "include/capi/cef_request_capi.h"
#include "include/capi/cef_scheme_capi.h"

namespace draftsage::core {

namespace {

using draftsage::cef::OwnedStr;
using draftsage::cef::to_utf8;

constexpr char kHostPrefix[] = "https://draftsage";      // sem barra final
constexpr char kPluginsPrefix[] = "https://plugins";     // sem barra final

constexpr size_t kMaxDataStore = 8 * 1024 * 1024;
constexpr size_t kMaxStatus = 64 * 1024;

enum class Host { kDraftsage, kPlugins };

void set_header(cef_response_t* r, const char* name, const std::string& value) {
    OwnedStr n(name), v(value);
    r->set_header_by_name(r, &n.value, &v.value, 1);
}

std::string header_of(cef_request_t* request, const char* name) {
    OwnedStr n(name);
    std::string out;
    if (auto* v = request->get_header_by_name(request, &n.value)) {
        out = to_utf8(v);
        draftsage::cef::free_userfree(v);
    }
    return out;
}

// Corpo de um POST (so elementos em bytes), ate `cap` bytes. Acima disso: vazio.
std::string read_post_body(cef_request_t* request, size_t cap, bool* too_big) {
    std::string out;
    *too_big = false;
    cef_post_data_t* pd = request->get_post_data(request);
    if (!pd)
        return out;
    size_t n = pd->get_element_count(pd);
    std::vector<cef_post_data_element_t*> els(n, nullptr);
    if (n)
        pd->get_elements(pd, &n, els.data());
    for (size_t i = 0; i < n; ++i) {
        auto* e = els[i];
        if (!e)
            continue;
        if (!*too_big && e->get_type(e) == PDE_TYPE_BYTES) {
            const size_t c = e->get_bytes_count(e);
            if (out.size() + c > cap) {
                *too_big = true;
            } else {
                const size_t old = out.size();
                out.resize(old + c);
                out.resize(old + e->get_bytes(e, c, out.data() + old));
            }
        }
        e->base.release(&e->base);
    }
    pd->base.release(&pd->base);
    if (*too_big)
        out.clear();
    return out;
}

// Handler de recurso: resolve tudo em open() e serve de um buffer em read().
struct ResourceHandler : draftsage::cef::RefCount<cef_resource_handler_t> {
    Host host;
    std::string body;
    std::string mime = "application/octet-stream";
    std::string origin;  // origem validada, para o ACAO
    int status = 404;
    bool no_store = false;
    size_t offset = 0;
    size_t limit = 0;             // fim (exclusivo) do que sera lido de body
    std::string content_range;    // preenchido em 206 e 416

    explicit ResourceHandler(Host h) : RefCount(this), host(h) {
        cef_resource_handler_t::open = _open;
        cef_resource_handler_t::get_response_headers = _get_response_headers;
        cef_resource_handler_t::skip = _skip;
        cef_resource_handler_t::read = _read;
    }

    void json_error(int code, const char* err) {
        body = std::string(R"({"error":")") + err + "\"}";
        mime = "application/json";
        no_store = true;
        status = code;
    }

    void route(cef_request_t* request, const std::string& url, const std::string& req_origin) {
        // So a origem da propria UX (porta --app-port) recebe ACAO e o token.
        if (origin_allowed(req_origin, ctx().app_port))
            origin = req_origin;
        if (host == Host::kPlugins)
            route_plugins(request, url);
        else
            route_draftsage(request, url);
        if (status != 206)
            limit = body.size();
    }

    void route_draftsage(cef_request_t* request, const std::string& url) {
        // Caminho apos o host sintetico.
        std::string path;
        if (url.rfind(kHostPrefix, 0) == 0)
            path = url.substr(sizeof(kHostPrefix) - 1);
        if (path.empty())
            path = "/";

        // Descarta query para o roteamento.
        std::string path_no_q = path;
        if (const auto q = path_no_q.find('?'); q != std::string::npos)
            path_no_q = path_no_q.substr(0, q);

        if (path_no_q == "/_bridge/config") {
            serve_bridge_config(request);
            return;
        }
        if (path_no_q == "/_plugins/datastore") {
            save_post(request, ctx().local_appdata / "plugins-datastore.json", kMaxDataStore);
            return;
        }
        if (path_no_q == "/_plugins/status") {
            save_post(request, ctx().local_appdata / "runtime" / "plugins-status.json", kMaxStatus);
            return;
        }

        // So serve a pasta do painel (RF-16): exige prefixo /panel.
        const std::string kPanel = "/panel";
        if (path_no_q.rfind(kPanel, 0) != 0 ||
            (path_no_q.size() > kPanel.size() && path_no_q[kPanel.size()] != '/')) {
            status = 404;
            return;
        }
        std::string rel = path.substr(kPanel.size());  // mantem query para resolve

        const auto resolved = resolve_scheme_path(ctx().panel_root, rel);
        if (resolved.status != ResolveStatus::kOk) {
            status = 404;
            return;
        }
        auto file = win::read_file(resolved.full);
        if (!file) {
            status = 404;
            return;
        }
        body = std::move(*file);
        mime = mime_for_path(resolved.full.string());
        no_store = mime_is_no_store(mime);
        status = 200;
    }

    // https://plugins/<pasta>/...: so arquivos de plugins habilitados no
    // plugins.json, com as regras de resolucao e os shims do Pengu.
    void route_plugins(cef_request_t* request, const std::string& url) {
        std::string path;
        if (url.rfind(kPluginsPrefix, 0) == 0)
            path = url.substr(sizeof(kPluginsPrefix) - 1);

        const auto& la = ctx().local_appdata;
        const auto cfg = parse_plugins_config(win::read_file(la / "plugins.json").value_or(""),
                                              la / "plugins");
        auto is_file = [](const std::filesystem::path& p) {
            std::error_code ec;
            return std::filesystem::is_regular_file(p, ec);
        };
        auto is_dir = [](const std::filesystem::path& p) {
            std::error_code ec;
            return std::filesystem::is_directory(p, ec);
        };
        const auto res = resolve_plugin_path(cfg.dir, path, is_file, is_dir);
        if (res.status != ResolveStatus::kOk || !plugin_path_allowed(res.rel, cfg.enabled) ||
            !is_file(res.full)) {
            status = 404;
            return;
        }

        if (request->get_resource_type(request) == RT_SCRIPT) {
            if (const char* shim = module_shim(res.rel, res.query)) {
                body = shim;
                mime = "text/javascript";
                no_store = true;
                status = 200;
                return;
            }
        }

        auto file = win::read_file(res.full);
        if (!file) {
            status = 404;
            return;
        }
        body = std::move(*file);
        mime = res.js ? std::string("text/javascript") : mime_for_path(res.rel);
        no_store = mime_is_no_store(mime);
        status = 200;

        const std::string range = header_of(request, "Range");
        if (range.empty())
            return;
        const auto r = parse_range(range, body.size());
        if (!r) {
            content_range = "bytes */" + std::to_string(body.size());
            body.clear();
            status = 416;
            return;
        }
        offset = r->start;
        limit = r->end + 1;
        status = 206;
        content_range = "bytes " + std::to_string(r->start) + "-" + std::to_string(r->end) + "/" +
                        std::to_string(body.size());
    }

    void serve_bridge_config(cef_request_t* request) {
        // O token nunca sai para outra origem (iframes de terceiros, outras portas
        // do loopback) nem para pedido sem Origin (navegacao direta de um frame).
        if (origin.empty()) {
            json_error(403, "forbidden_origin");
            return;
        }
        // Nonce de sessao no corpo de um POST text/plain (spec 06): so o preload
        // o conhece; um plugin na mesma origem recebe 403.
        bool too_big = false;
        const std::string got = read_post_body(request, 256, &too_big);
        if (!nonce_equals(ctx().nonce, got)) {
            json_error(403, "nonce_required");
            return;
        }
        const auto raw = win::read_file(ctx().local_appdata / "bridge.json");
        if (!raw) {
            // Erro tratado, nunca crash (CA-06): daemon offline.
            json_error(503, "bridge_unavailable");
            return;
        }
        const auto cfg = parse_bridge_json(*raw);
        if (!cfg) {
            json_error(503, "bridge_invalid");
            return;
        }
        body = bridge_config_response(*cfg);
        mime = "application/json";
        no_store = true;
        status = 200;
    }

    // Grava o corpo de um POST da propria UX em `target` (DataStore e status dos
    // plugins). Nao carrega segredo; a origem continua obrigatoria.
    void save_post(cef_request_t* request, const std::filesystem::path& target, size_t cap) {
        if (origin.empty()) {
            json_error(403, "forbidden_origin");
            return;
        }
        bool too_big = false;
        const std::string data = read_post_body(request, cap, &too_big);
        if (too_big) {
            json_error(413, "too_large");
            return;
        }
        if (data.empty() || data.front() != '{' || !win::write_file_atomic(target, data)) {
            json_error(400, "invalid");
            return;
        }
        body = R"({"ok":true})";
        mime = "application/json";
        no_store = true;
        status = 200;
    }

    static int CEF_CALLBACK _open(cef_resource_handler_t* self, cef_request_t* request,
                                  int* handle_request, cef_callback_t*) {
        auto* h = static_cast<ResourceHandler*>(self);
        const std::string origin = header_of(request, "Origin");
        cef_string_userfree_t url = request->get_url(request);
        h->route(request, to_utf8(url), origin);
        draftsage::cef::free_userfree(url);
        *handle_request = 1;
        return 1;
    }

    static void CEF_CALLBACK _get_response_headers(cef_resource_handler_t* self,
                                                   cef_response_t* response, int64* response_length,
                                                   cef_string_t*) {
        auto* h = static_cast<ResourceHandler*>(self);
        response->set_status(response, h->status);
        {
            OwnedStr m(h->mime);
            response->set_mime_type(response, &m.value);
        }
        if (!h->origin.empty()) {
            set_header(response, "Access-Control-Allow-Origin", h->origin);
            set_header(response, "Vary", "Origin");
        }
        if (h->no_store)
            set_header(response, "Cache-Control", "no-store");
        else if (h->status == 200 || h->status == 206)
            set_header(response, "Cache-Control", "max-age=31536000, immutable");
        if (h->host == Host::kPlugins && (h->status == 200 || h->status == 206))
            set_header(response, "Accept-Ranges", "bytes");
        if (!h->content_range.empty())
            set_header(response, "Content-Range", h->content_range);

        *response_length = static_cast<int64>(h->limit - h->offset);
    }

    static int CEF_CALLBACK _skip(cef_resource_handler_t* self, int64 bytes_to_skip,
                                  int64* bytes_skipped, cef_resource_skip_callback_t*) {
        auto* h = static_cast<ResourceHandler*>(self);
        const int64 remaining = static_cast<int64>(h->limit) - static_cast<int64>(h->offset);
        if (remaining <= 0) {
            *bytes_skipped = 0;
            return 0;
        }
        const int64 n = (std::min)(bytes_to_skip, remaining);
        h->offset += static_cast<size_t>(n);
        *bytes_skipped = n;
        return 1;
    }

    static int CEF_CALLBACK _read(cef_resource_handler_t* self, void* data_out, int bytes_to_read,
                                  int* bytes_read, cef_resource_read_callback_t*) {
        auto* h = static_cast<ResourceHandler*>(self);
        *bytes_read = 0;
        if (h->offset >= h->limit)
            return 0;
        const size_t remaining = h->limit - h->offset;
        const size_t n = (std::min)(static_cast<size_t>(bytes_to_read), remaining);
        std::memcpy(data_out, h->body.data() + h->offset, n);
        h->offset += n;
        *bytes_read = static_cast<int>(n);
        return 1;
    }
};

struct SchemeFactory : draftsage::cef::RefCount<cef_scheme_handler_factory_t> {
    Host host;

    explicit SchemeFactory(Host h) : RefCount(this), host(h) {
        cef_scheme_handler_factory_t::create = _create;
    }

    static cef_resource_handler_t* CEF_CALLBACK _create(cef_scheme_handler_factory_t* self,
                                                        cef_browser_t*, cef_frame_t*,
                                                        const cef_string_t*, cef_request_t*) {
        return new ResourceHandler(static_cast<SchemeFactory*>(self)->host);
    }
};

}  // namespace

void register_scheme(cef_request_context_t* context) {
    auto scheme = u"https"_s;
    auto domain = u"draftsage"_s;
    context->register_scheme_handler_factory(context, &scheme, &domain,
                                             new SchemeFactory(Host::kDraftsage));
    // Host literal do Pengu: plugins montam //plugins/<pasta>/ sozinhos (spec 06).
    auto plugins = u"plugins"_s;
    context->register_scheme_handler_factory(context, &scheme, &plugins,
                                             new SchemeFactory(Host::kPlugins));
}

}  // namespace draftsage::core
