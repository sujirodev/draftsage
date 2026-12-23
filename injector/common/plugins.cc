// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "plugins.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>

#include "json_min.h"

namespace draftsage {

namespace {

std::string lower(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    return s;
}

std::filesystem::path from_utf8(const std::string& s) {
    return std::filesystem::path(std::u8string(s.begin(), s.end()));
}

std::string to_utf8(const std::filesystem::path& p) {
    const std::u8string u = p.generic_u8string();
    return std::string(u.begin(), u.end());
}

bool hidden_name(const std::string& name) {
    return name.empty() || name[0] == '_' || name[0] == '.';
}

std::string lower_ext_of(const std::string& path) {
    const auto slash = path.find_last_of("/\\");
    const auto start = slash == std::string::npos ? 0 : slash + 1;
    const auto dot = path.find_last_of('.');
    if (dot == std::string::npos || dot < start)
        return {};
    return lower(path.substr(dot + 1));
}

// Extensoes que o Pengu trata como asset importavel por URL (assets.cc).
bool known_asset_ext(const std::string& ext) {
    static const char* const kAssets[] = {
        "bmp", "png", "jpg", "jpeg", "jfif", "pjpeg", "pjp", "gif", "svg", "ico", "webp", "avif",
        "mp4", "webm", "ogg", "mp3", "wav", "flac", "aac",
        "woff", "woff2", "eot", "ttf", "otf",
    };
    for (const char* a : kAssets)
        if (ext == a)
            return true;
    return false;
}

// Textos dos modulos sinteticos, copiados de PenguLoader (MIT), assets.cc.
constexpr char kShimCss[] = R"(
(async function () {
    if (document.readyState !== 'complete')
        await new Promise(res => document.addEventListener('DOMContentLoaded', res));

    const url = import.meta.url.replace(/\?.*$/, '');
    const link = document.createElement('link');
    link.setAttribute('rel', 'stylesheet');
    link.setAttribute('href', url);

    document.body.appendChild(link);
})();
)";

constexpr char kShimJson[] = R"(
const url = import.meta.url.replace(/\?.*$/, '');
const content = await fetch(url).then(r => r.text());
export default JSON.parse(content);
)";

constexpr char kShimRaw[] = R"(
const url = import.meta.url.replace(/\?.*$/, '');
const content = await fetch(url).then(r => r.text());
export default content;
)";

constexpr char kShimUrl[] = R"(
const url = import.meta.url.replace(/\?.*$/, '');
export default url;
)";

}  // namespace

PluginsConfig parse_plugins_config(const std::string& json, const std::filesystem::path& default_dir) {
    PluginsConfig cfg;
    cfg.dir = default_dir;
    const std::string dir = json_min::get_string(json, "plugins_dir").value_or("");
    if (!dir.empty()) {
        const auto p = from_utf8(dir);
        if (p.is_absolute())
            cfg.dir = p;
    }
    cfg.enabled = json_min::get_string_array(json, "enabled").value_or(std::vector<std::string>{});
    return cfg;
}

std::vector<std::string> scan_plugin_entries(const std::filesystem::path& root) {
    std::vector<std::string> out;
    std::error_code ec;
    if (!std::filesystem::is_directory(root, ec))
        return out;

    auto has_index = [](const std::filesystem::path& dir) {
        std::error_code e;
        return std::filesystem::is_regular_file(dir / "index.js", e);
    };

    for (const auto& item : std::filesystem::directory_iterator(root, ec)) {
        const std::string name = to_utf8(item.path().filename());
        if (hidden_name(name) || lower(name) == kPanelPluginDir)
            continue;
        std::error_code e;
        if (item.is_directory(e)) {
            if (name[0] == '@') {
                if (lower(name) == "@default")
                    continue;
                for (const auto& sub : std::filesystem::directory_iterator(item.path(), e)) {
                    const std::string sub_name = to_utf8(sub.path().filename());
                    std::error_code e2;
                    if (!hidden_name(sub_name) && sub.is_directory(e2) && has_index(sub.path()))
                        out.push_back(name + "/" + sub_name + "/index.js");
                }
            } else if (has_index(item.path())) {
                out.push_back(name + "/index.js");
            }
        } else if (item.is_regular_file(e) && lower_ext_of(name) == "js") {
            out.push_back(name);
        }
    }
    std::sort(out.begin(), out.end(),
              [](const std::string& a, const std::string& b) { return lower(a) < lower(b); });
    return out;
}

std::vector<std::string> filter_enabled(const std::vector<std::string>& scanned,
                                        const std::vector<std::string>& enabled) {
    std::vector<std::string> out;
    for (const auto& s : scanned) {
        const std::string ls = lower(s);
        for (const auto& e : enabled) {
            if (lower(e) == ls) {
                out.push_back(s);
                break;
            }
        }
    }
    return out;
}

bool plugin_path_allowed(const std::string& rel, const std::vector<std::string>& enabled) {
    const std::string r = lower(rel);
    if (r.empty() || r.rfind(std::string(kPanelPluginDir) + "/", 0) == 0)
        return false;
    for (const auto& e : enabled) {
        const std::string le = lower(e);
        const auto slash = le.find_last_of('/');
        if (slash == std::string::npos) {
            if (r == le)
                return true;
        } else if (r.rfind(le.substr(0, slash + 1), 0) == 0) {
            return true;
        }
    }
    return false;
}

std::string percent_decode(const std::string& s) {
    auto hex = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        if (s[i] == '%' && i + 2 < s.size()) {
            const int hi = hex(s[i + 1]);
            const int lo = hex(s[i + 2]);
            if (hi >= 0 && lo >= 0) {
                out += static_cast<char>(hi * 16 + lo);
                i += 2;
                continue;
            }
        }
        out += s[i];
    }
    return out;
}

PluginResolve resolve_plugin_path(const std::filesystem::path& root, const std::string& url_path,
                                  const PathPredicate& is_file, const PathPredicate& is_dir) {
    PluginResolve res;
    if (root.empty())
        return res;

    std::string rel = url_path;
    if (const auto q = rel.find('?'); q != std::string::npos) {
        res.query = rel.substr(q + 1);
        rel = rel.substr(0, q);
    }
    if (const auto h = rel.find('#'); h != std::string::npos)
        rel = rel.substr(0, h);
    rel = percent_decode(rel);
    // Byte nulo nunca e caminho valido.
    if (rel.find('\0') != std::string::npos) {
        res.status = ResolveStatus::kTraversal;
        return res;
    }
    while (!rel.empty() && (rel.front() == '/' || rel.front() == '\\'))
        rel.erase(rel.begin());

    std::filesystem::path candidate;
    if (rel.empty() || rel.back() == '/' || rel.back() == '\\') {
        candidate = root / from_utf8(rel + "index.js");
        res.js = true;
    } else {
        candidate = root / from_utf8(rel);
        const auto slash = rel.find_last_of("/\\");
        const std::string last = slash == std::string::npos ? rel : rel.substr(slash + 1);
        if (last.find('.') == std::string::npos) {
            std::filesystem::path with_js = candidate;
            with_js += ".js";
            if (is_file(with_js.lexically_normal())) {
                candidate = with_js;
                res.js = true;
            } else if (is_dir(candidate.lexically_normal())) {
                candidate /= "index.js";
                res.js = true;
            }
        }
    }
    candidate = candidate.lexically_normal();

    if (!is_inside(root, candidate) || candidate.lexically_normal() == root.lexically_normal()) {
        res.status = ResolveStatus::kTraversal;
        return res;
    }
    res.status = ResolveStatus::kOk;
    res.full = candidate;
    res.rel = to_utf8(candidate.lexically_relative(root.lexically_normal()));
    return res;
}

const char* module_shim(const std::string& path, const std::string& query) {
    if (query == "url")
        return kShimUrl;
    if (query == "raw")
        return kShimRaw;
    const std::string ext = lower_ext_of(path);
    if (ext == "css")
        return kShimCss;
    if (ext == "json")
        return kShimJson;
    if (known_asset_ext(ext))
        return kShimUrl;
    return nullptr;
}

std::optional<ByteRange> parse_range(const std::string& header, size_t total) {
    constexpr char kPrefix[] = "bytes=";
    if (total == 0 || header.rfind(kPrefix, 0) != 0)
        return std::nullopt;
    std::string spec = header.substr(sizeof(kPrefix) - 1);
    // So o primeiro intervalo (multipart nao e suportado).
    if (const auto comma = spec.find(','); comma != std::string::npos)
        spec = spec.substr(0, comma);
    const auto dash = spec.find('-');
    if (dash == std::string::npos)
        return std::nullopt;
    const std::string a = spec.substr(0, dash);
    const std::string b = spec.substr(dash + 1);
    auto digits = [](const std::string& s) {
        return !s.empty() && s.size() <= 18 &&
               std::all_of(s.begin(), s.end(), [](unsigned char c) { return std::isdigit(c); });
    };
    ByteRange r;
    if (a.empty()) {
        // Sufixo: ultimos n bytes.
        if (!digits(b))
            return std::nullopt;
        const auto n = std::strtoull(b.c_str(), nullptr, 10);
        if (n == 0)
            return std::nullopt;
        r.start = n >= total ? 0 : total - static_cast<size_t>(n);
        r.end = total - 1;
        return r;
    }
    if (!digits(a) || (!b.empty() && !digits(b)))
        return std::nullopt;
    r.start = static_cast<size_t>(std::strtoull(a.c_str(), nullptr, 10));
    r.end = b.empty() ? total - 1 : static_cast<size_t>(std::strtoull(b.c_str(), nullptr, 10));
    if (r.start >= total || r.start > r.end)
        return std::nullopt;
    if (r.end >= total)
        r.end = total - 1;
    return r;
}

bool nonce_equals(const std::string& expected, const std::string& got) {
    if (expected.empty() || expected.size() != got.size())
        return false;
    unsigned char diff = 0;
    for (size_t i = 0; i < expected.size(); ++i)
        diff |= static_cast<unsigned char>(expected[i] ^ got[i]);
    return diff == 0;
}

std::string json_string_array(const std::vector<std::string>& items) {
    std::string out = "[";
    for (size_t i = 0; i < items.size(); ++i) {
        if (i)
            out += ",";
        out += "\"" + json_min::escape(items[i]) + "\"";
    }
    return out + "]";
}

}  // namespace draftsage
