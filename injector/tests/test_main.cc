// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - testes das partes puras (nivel 1 da spec 03 9.1).
// Sem framework externo: macros simples que acumulam falhas e retornam != 0.
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <set>
#include <string>
#include <vector>

#include "active_pointer.h"
#include "breaker.h"
#include "bridge_config.h"
#include "json_min.h"
#include "mime.h"
#include "plugins.h"
#include "scheme_path.h"
#include "status_json.h"
#include "version_gate.h"

static int g_failures = 0;
static int g_checks = 0;

#define CHECK(cond)                                                         \
    do {                                                                    \
        ++g_checks;                                                         \
        if (!(cond)) {                                                      \
            ++g_failures;                                                   \
            std::printf("FALHA %s:%d: %s\n", __FILE__, __LINE__, #cond);    \
        }                                                                   \
    } while (0)

#define CHECK_EQ(a, b)                                                               \
    do {                                                                             \
        ++g_checks;                                                                  \
        auto _va = (a);                                                              \
        auto _vb = (b);                                                              \
        if (!(_va == _vb)) {                                                         \
            ++g_failures;                                                            \
            std::printf("FALHA %s:%d: %s == %s\n", __FILE__, __LINE__, #a, #b);      \
        }                                                                            \
    } while (0)

using namespace draftsage;

static void test_mime() {
    CHECK_EQ(mime_for_path("panel/index.js"), std::string("text/javascript"));
    CHECK_EQ(mime_for_path("a/b/c.MJS"), std::string("text/javascript"));
    CHECK_EQ(mime_for_path("x.CSS"), std::string("text/css"));
    CHECK_EQ(mime_for_path("x.json"), std::string("application/json"));
    CHECK_EQ(mime_for_path("logo.svg"), std::string("image/svg+xml"));
    CHECK_EQ(mime_for_path("index.html"), std::string("text/html"));
    CHECK_EQ(mime_for_path("semextensao"), std::string("application/octet-stream"));
    CHECK_EQ(mime_for_path("arquivo.desconhecido"), std::string("application/octet-stream"));
    // Ponto no diretorio, nao no arquivo.
    CHECK_EQ(mime_for_path("v1.2/index"), std::string("application/octet-stream"));
    CHECK(mime_is_no_store("text/javascript"));
    CHECK(mime_is_no_store("application/json"));
    CHECK(!mime_is_no_store("image/png"));
}

static void test_scheme_path() {
    const std::filesystem::path root = std::filesystem::path("C:/app/versions/0.4.0/panel").make_preferred();

    auto ok = resolve_scheme_path(root, "/index.js");
    CHECK(ok.status == ResolveStatus::kOk);
    CHECK(is_inside(root, ok.full));

    auto idx = resolve_scheme_path(root, "/");
    CHECK(idx.status == ResolveStatus::kOk);
    CHECK_EQ(idx.full.filename().string(), std::string("index.html"));

    auto sub = resolve_scheme_path(root, "/assets/app.css?v=3");
    CHECK(sub.status == ResolveStatus::kOk);
    CHECK_EQ(sub.full.filename().string(), std::string("app.css"));

    auto trav = resolve_scheme_path(root, "/../../secret.txt");
    CHECK(trav.status == ResolveStatus::kTraversal);

    auto trav2 = resolve_scheme_path(root, "/a/../../b/../../etc/passwd");
    CHECK(trav2.status == ResolveStatus::kTraversal);

    auto empty = resolve_scheme_path(std::filesystem::path(), "/x.js");
    CHECK(empty.status == ResolveStatus::kEmptyRoot);

    // Prefixo que nao e separador nao vaza (<root>-sibling).
    CHECK(!is_inside(root, std::filesystem::path("C:/app/versions/0.4.0/panel-evil/x")));
    CHECK(is_inside(root, root));
}

static void test_bridge() {
    const std::string j =
        R"({"schema":1,"name":"draftsage","host":"127.0.0.1","port":48410,)"
        R"("token":"tok-de-teste-falso-01","pid":4242,"version":"0.1.0"})";
    auto cfg = parse_bridge_json(j);
    CHECK(cfg.has_value());
    CHECK_EQ(cfg->base_url, std::string("http://127.0.0.1:48410"));
    CHECK_EQ(cfg->token, std::string("tok-de-teste-falso-01"));
    CHECK_EQ(bridge_config_response(*cfg),
             std::string(R"({"base_url":"http://127.0.0.1:48410","token":"tok-de-teste-falso-01"})"));

    // Host diferente de loopback e normalizado para 127.0.0.1.
    auto cfg2 = parse_bridge_json(R"({"host":"0.0.0.0","port":51234,"token":"abc"})");
    CHECK(cfg2.has_value());
    CHECK_EQ(cfg2->base_url, std::string("http://127.0.0.1:51234"));

    // Faltando token ou porta invalida -> nullopt.
    CHECK(!parse_bridge_json(R"({"port":48410})").has_value());
    CHECK(!parse_bridge_json(R"({"token":"x","port":0})").has_value());
    CHECK(!parse_bridge_json(R"({"token":"x","port":99999})").has_value());
    CHECK(!parse_bridge_json("").has_value());
}

static void test_origin() {
    // Linha de comando real do LeagueClientUx (trecho): pega --app-port, nao
    // --riotclient-app-port.
    const wchar_t* cmd =
        LR"("C:/Riot Games/League of Legends/LeagueClientUx.exe" "--riotclient-app-port=26950" )"
        LR"("--remoting-auth-token=x" "--app-port=34674" "--crash-reporting=crashpad")";
    CHECK_EQ(app_port_from_cmdline(cmd), 34674);
    CHECK_EQ(app_port_from_cmdline(L"x.exe --riotclient-app-port=26950"), 0);
    CHECK_EQ(app_port_from_cmdline(L"--app-port=443"), 443);
    CHECK_EQ(app_port_from_cmdline(L"x --app-port="), 0);
    CHECK_EQ(app_port_from_cmdline(L"x --app-port=99999"), 0);
    CHECK_EQ(app_port_from_cmdline(L""), 0);

    CHECK(origin_allowed("https://127.0.0.1:34674", 34674));
    CHECK(origin_allowed("https://riot:34674", 34674));
    // Outra porta do loopback (Riot Client), prefixo e terceiros: negados.
    CHECK(!origin_allowed("https://127.0.0.1:26950", 34674));
    CHECK(!origin_allowed("https://127.0.0.1:346740", 34674));
    CHECK(!origin_allowed("https://127.0.0.1:3467", 34674));
    CHECK(!origin_allowed("https://www.youtube.com", 34674));
    CHECK(!origin_allowed("null", 34674));
    CHECK(!origin_allowed("", 34674));
    CHECK(!origin_allowed("https://127.0.0.1:34674", 0));
}

static void test_breaker() {
    auto s0 = parse_breaker(R"({"schema":1,"consecutive_failures":0,"max_failures":3,"tripped":false})");
    CHECK_EQ(s0.consecutive_failures, 0);
    CHECK_EQ(s0.max_failures, 3);
    CHECK(!s0.tripped);

    auto d1 = decide_launch(s0);
    CHECK(d1.should_inject);
    CHECK_EQ(d1.next.consecutive_failures, 1);
    CHECK(!d1.next.tripped);

    auto d2 = decide_launch(d1.next);
    CHECK(d2.should_inject);
    CHECK_EQ(d2.next.consecutive_failures, 2);
    CHECK(!d2.next.tripped);

    auto d3 = decide_launch(d2.next);
    CHECK(d3.should_inject);  // ainda injeta nesta, mas ja marca tripped
    CHECK_EQ(d3.next.consecutive_failures, 3);
    CHECK(d3.next.tripped);

    auto d4 = decide_launch(d3.next);
    CHECK(!d4.should_inject);  // agora passthrough
    CHECK_EQ(d4.next.consecutive_failures, 3);

    auto ok = healthy(d3.next);
    CHECK_EQ(ok.consecutive_failures, 0);
    CHECK(!ok.tripped);

    // Defaults quando ausente.
    auto def = parse_breaker("{}");
    CHECK_EQ(def.max_failures, kDefaultMaxFailures);

    // Reconciliacao: contador >= max forca tripped mesmo com tripped=false.
    auto rec = parse_breaker(R"({"consecutive_failures":5,"max_failures":3,"tripped":false})");
    CHECK(rec.tripped);

    // Roundtrip de serializacao.
    auto round = parse_breaker(serialize_breaker(d2.next, "2026-12-22T00:00:00Z"));
    CHECK_EQ(round.consecutive_failures, 2);
    CHECK_EQ(round.max_failures, 3);
}

static void test_version_gate() {
    const std::string expected_hash = "162bfdae56cbfd7f76fd4178be019f0dba512c40";
    CHECK(parse_cef_major("108.4.13+ga98cd4c+chromium-108.0.5359.125") == 108);
    CHECK(parse_cef_major("91.1.23") == 91);
    CHECK(!parse_cef_major("abc").has_value());

    auto good = check_cef_version(108, expected_hash, 108, expected_hash);
    CHECK(good.supported);

    auto bad_major = check_cef_version(91, expected_hash, 108, expected_hash);
    CHECK(!bad_major.supported);
    CHECK(!bad_major.reason.empty());

    auto bad_hash = check_cef_version(108, "deadbeef", 108, expected_hash);
    CHECK(!bad_hash.supported);
}

static void test_active_pointer() {
    const std::filesystem::path versions = std::filesystem::path("C:/Program Files/draftsage/versions");

    auto ok = validate_active("C:\\Program Files\\draftsage\\versions\\0.4.0", versions);
    CHECK(ok.status == ActiveStatus::kOk);

    auto ok_bom = validate_active("\xEF\xBB\xBF" "C:/Program Files/draftsage/versions/0.4.0\r\n", versions);
    CHECK(ok_bom.status == ActiveStatus::kOk);

    CHECK(validate_active("", versions).status == ActiveStatus::kEmpty);
    CHECK(validate_active("   \r\n", versions).status == ActiveStatus::kEmpty);
    CHECK(validate_active("versions/0.4.0", versions).status == ActiveStatus::kRelative);
    CHECK(validate_active("C:/Windows/System32", versions).status == ActiveStatus::kOutside);
    // Tentativa de escapar por traversal.
    CHECK(validate_active("C:/Program Files/draftsage/versions/../../evil", versions).status ==
          ActiveStatus::kOutside);
    // A propria raiz nao vale como versao.
    CHECK(validate_active("C:/Program Files/draftsage/versions", versions).status ==
          ActiveStatus::kOutside);
}

static void test_json_min() {
    const std::string j = R"({"a":"x\ty","b":-42,"c":true,"d":false,"e":"\u00e9"})";
    CHECK_EQ(json_min::get_string(j, "a").value_or(""), std::string("x\ty"));
    CHECK_EQ(json_min::get_int(j, "b").value_or(0), int64_t(-42));
    CHECK(json_min::get_bool(j, "c").value_or(false));
    CHECK(!json_min::get_bool(j, "d").value_or(true));
    CHECK_EQ(json_min::get_string(j, "e").value_or(""), std::string("\xC3\xA9"));  // e-acento UTF-8
    CHECK(!json_min::get_string(j, "ausente").has_value());
    CHECK_EQ(json_min::escape("a\"b\\c\n"), std::string("a\\\"b\\\\c\\n"));
}

static void test_status_json() {
    InjectorStatus s;
    s.core_version = "0.4.0";
    s.cef_version = "108.4.13+ga98cd4c+chromium-108.0.5359.125";
    s.cef_major = 108;
    s.cef_supported = true;
    s.pid = 12345;
    s.iat_browser = s.iat_renderer = s.create_process = s.scheme = true;
    s.panel_loaded = true;
    auto out = serialize_status(s, "2026-12-22T19:02:13Z");
    CHECK(json_min::get_int(out, "cef_major") == 108);
    CHECK(json_min::get_bool(out, "cef_supported").value_or(false));
    CHECK(json_min::get_bool(out, "scheme").value_or(false));
    CHECK(json_min::get_string(out, "core_version").value_or("") == "0.4.0");
    // last_error null quando ausente.
    CHECK(!json_min::get_string(out, "last_error").has_value());

    InjectorStatus e;
    e.cef_supported = false;
    e.last_error = "major do CEF 91 diferente";
    auto out2 = serialize_status(e, "2026-12-22T19:02:13Z");
    CHECK(json_min::get_string(out2, "last_error").value_or("").rfind("major", 0) == 0);
    CHECK(!json_min::get_bool(out2, "cef_supported").value_or(true));
}

static void test_plugins_config() {
    const auto def = std::filesystem::path("C:/Users/u/AppData/Local/draftsage/plugins");
    auto empty = parse_plugins_config("", def);
    CHECK(empty.dir == def);
    CHECK(empty.enabled.empty());  // ausente = tudo desligado

    auto cfg = parse_plugins_config(
        R"({"schema":1,"source":"pengu","plugins_dir":"C:\\Users\\u\\AppData\\Local\\PenguLoader\\plugins",)"
        R"("enabled":["ahri-theme/index.js", "FriendsNotifier/index.js","x.js"]})",
        def);
    CHECK(cfg.dir == std::filesystem::path("C:\\Users\\u\\AppData\\Local\\PenguLoader\\plugins"));
    CHECK_EQ(cfg.enabled.size(), size_t(3));
    if (cfg.enabled.size() == 3)
        CHECK_EQ(cfg.enabled[1], std::string("FriendsNotifier/index.js"));

    // Pasta relativa nao vale: cai no padrao.
    auto rel = parse_plugins_config(R"({"plugins_dir":"..\\..\\Windows","enabled":[]})", def);
    CHECK(rel.dir == def);

    auto arr = json_min::get_string_array(R"({"a":[ "x\"y" , "z" ],"b":"c"})", "a");
    CHECK(arr.has_value());
    CHECK_EQ(arr->size(), size_t(2));
    CHECK_EQ((*arr)[0], std::string("x\"y"));
    CHECK(!json_min::get_string_array(R"({"b":"c"})", "b").has_value());
    const std::string expected_arr = R"(["a/index.js","b\"c"])";
    CHECK(json_string_array({"a/index.js", "b\"c"}) == expected_arr);
    CHECK_EQ(json_string_array({}), std::string("[]"));
}

static void test_plugins_scan() {
    namespace fs = std::filesystem;
    const fs::path root = fs::temp_directory_path() / "draftsage-plugins-test";
    std::error_code ec;
    fs::remove_all(root, ec);
    auto touch = [](const fs::path& p) {
        fs::create_directories(p.parent_path());
        std::ofstream(p) << "export {}";
    };
    touch(root / "zeta.js");
    touch(root / "ahri-theme" / "index.js");
    touch(root / "@autor" / "tema" / "index.js");
    touch(root / "@default" / "x" / "index.js");
    touch(root / "_desligado" / "index.js");
    touch(root / ".oculto" / "index.js");
    touch(root / "draftsage" / "index.js");
    touch(root / "sem-index" / "main.js");
    touch(root / "nota.txt");

    const auto entries = scan_plugin_entries(root);
    CHECK_EQ(entries.size(), size_t(3));
    if (entries.size() == 3) {
        CHECK_EQ(entries[0], std::string("@autor/tema/index.js"));
        CHECK_EQ(entries[1], std::string("ahri-theme/index.js"));
        CHECK_EQ(entries[2], std::string("zeta.js"));
    }
    CHECK(scan_plugin_entries(root / "nao-existe").empty());

    const auto on = filter_enabled(entries, {"AHRI-THEME/index.js", "fantasma/index.js"});
    CHECK_EQ(on.size(), size_t(1));
    fs::remove_all(root, ec);
}

static void test_plugins_resolve() {
    namespace fs = std::filesystem;
    const fs::path root = fs::path("C:/u/plugins").make_preferred();
    const std::set<std::string> files = {"a/index.js", "a/dist/index.js", "a/theme.css", "b.js",
                                         "a/assets/bg.jpg", "a/x y.png"};
    const std::set<std::string> dirs = {"a", "a/dist", "a/assets"};
    auto rel_of = [&](const fs::path& p) { return p.lexically_relative(root).generic_string(); };
    PathPredicate is_file = [&](const fs::path& p) { return files.count(rel_of(p)) > 0; };
    PathPredicate is_dir = [&](const fs::path& p) { return dirs.count(rel_of(p)) > 0; };

    auto r1 = resolve_plugin_path(root, "/a/index.js", is_file, is_dir);
    CHECK(r1.status == ResolveStatus::kOk);
    CHECK_EQ(r1.rel, std::string("a/index.js"));
    CHECK(!r1.js);

    // Barra final -> index.js.
    auto r2 = resolve_plugin_path(root, "/a/", is_file, is_dir);
    CHECK_EQ(r2.rel, std::string("a/index.js"));
    CHECK(r2.js);

    // Sem extensao: pasta -> index.js (import './dist/index' do balance-buff-viewer).
    auto r3 = resolve_plugin_path(root, "/a/dist", is_file, is_dir);
    CHECK_EQ(r3.rel, std::string("a/dist/index.js"));
    CHECK(r3.js);
    auto r4 = resolve_plugin_path(root, "/a/dist/index", is_file, is_dir);
    CHECK_EQ(r4.rel, std::string("a/dist/index.js"));
    CHECK(r4.js);
    auto r5 = resolve_plugin_path(root, "/b", is_file, is_dir);
    CHECK_EQ(r5.rel, std::string("b.js"));

    // Query separada e URI decodificada.
    auto r6 = resolve_plugin_path(root, "/a/theme.css?raw", is_file, is_dir);
    CHECK_EQ(r6.rel, std::string("a/theme.css"));
    CHECK_EQ(r6.query, std::string("raw"));
    auto r7 = resolve_plugin_path(root, "/a/x%20y.png", is_file, is_dir);
    CHECK_EQ(r7.rel, std::string("a/x y.png"));

    // Traversal: cru, codificado e com barra invertida codificada.
    CHECK(resolve_plugin_path(root, "/../draftsage/bridge.json", is_file, is_dir).status ==
          ResolveStatus::kTraversal);
    CHECK(resolve_plugin_path(root, "/a/%2e%2e/%2e%2e/token", is_file, is_dir).status ==
          ResolveStatus::kTraversal);
    CHECK(resolve_plugin_path(root, "/a/..%5c..%5ctoken", is_file, is_dir).status ==
          ResolveStatus::kTraversal);
    CHECK(resolve_plugin_path(root, "/a/%00.js", is_file, is_dir).status == ResolveStatus::kTraversal);
    CHECK(resolve_plugin_path(fs::path(), "/a/index.js", is_file, is_dir).status ==
          ResolveStatus::kEmptyRoot);

    // Allowlist de plugins habilitados.
    const std::vector<std::string> on = {"a/index.js", "b.js", "@autor/tema/index.js"};
    CHECK(plugin_path_allowed("a/index.js", on));
    CHECK(plugin_path_allowed("A/Assets/bg.jpg", on));
    CHECK(plugin_path_allowed("b.js", on));
    CHECK(plugin_path_allowed("@autor/tema/x.css", on));
    CHECK(!plugin_path_allowed("@autor/outro/index.js", on));
    CHECK(!plugin_path_allowed("ab/index.js", on));
    CHECK(!plugin_path_allowed("c/index.js", on));
    CHECK(!plugin_path_allowed("b.json", on));
    CHECK(!plugin_path_allowed("draftsage/bridge.json", {"draftsage/index.js"}));
    CHECK(!plugin_path_allowed("a/index.js", {}));

    CHECK_EQ(percent_decode("a%20b%2Fc%zz%4"), std::string("a b/c%zz%4"));
}

static void test_plugins_shim_range_nonce() {
    CHECK(module_shim("a/theme.css", "") != nullptr);
    CHECK(std::string(module_shim("a/theme.css", "")).find("stylesheet") != std::string::npos);
    CHECK(std::string(module_shim("a/data.json", "")).find("JSON.parse") != std::string::npos);
    CHECK(std::string(module_shim("a/index.js", "raw")).find("r.text()") != std::string::npos);
    CHECK(std::string(module_shim("a/index.js", "url")).find("export default url") != std::string::npos);
    CHECK(std::string(module_shim("a/bg.JPG", "")).find("export default url") != std::string::npos);
    CHECK(module_shim("a/font.woff2", "") != nullptr);
    CHECK(module_shim("a/index.js", "") == nullptr);
    CHECK(module_shim("a/index.js", "v=2") == nullptr);

    auto r = parse_range("bytes=0-99", 1000);
    CHECK(r.has_value() && r->start == 0 && r->end == 99);
    auto open_end = parse_range("bytes=500-", 1000);
    CHECK(open_end.has_value() && open_end->start == 500 && open_end->end == 999);
    auto suffix = parse_range("bytes=-100", 1000);
    CHECK(suffix.has_value() && suffix->start == 900 && suffix->end == 999);
    auto clamp = parse_range("bytes=900-5000", 1000);
    CHECK(clamp.has_value() && clamp->end == 999);
    CHECK(!parse_range("bytes=1000-", 1000).has_value());
    CHECK(!parse_range("bytes=5-1", 1000).has_value());
    CHECK(!parse_range("bytes=abc", 1000).has_value());
    CHECK(!parse_range("items=0-1", 1000).has_value());
    CHECK(!parse_range("bytes=0-1", 0).has_value());

    CHECK(nonce_equals("0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdef"));
    CHECK(!nonce_equals("0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdee"));
    CHECK(!nonce_equals("0123456789abcdef0123456789abcdef", ""));
    CHECK(!nonce_equals("", ""));
    CHECK(!nonce_equals("abc", "abcd"));

    CHECK_EQ(mime_for_path("a/video.mp4"), std::string("video/mp4"));
    CHECK_EQ(mime_for_path("a/song.MP3"), std::string("audio/mpeg"));
    CHECK_EQ(mime_for_path("a/f.otf"), std::string("font/otf"));
    CHECK_EQ(mime_for_path("a/i.avif"), std::string("image/avif"));
}

int main() {
    test_mime();
    test_scheme_path();
    test_bridge();
    test_origin();
    test_breaker();
    test_version_gate();
    test_active_pointer();
    test_json_min();
    test_status_json();
    test_plugins_config();
    test_plugins_scan();
    test_plugins_resolve();
    test_plugins_shim_range_nonce();

    std::printf("%d checagens, %d falhas\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
