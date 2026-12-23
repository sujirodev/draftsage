// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "json_min.h"

#include <cctype>

namespace draftsage::json_min {

namespace {

// Acha a posicao logo apos os dois-pontos do par "key": .
// Casa a chave entre aspas no nivel superior, de forma simples mas suficiente
// para os arquivos planos do projeto (bridge.json, boot-state.json).
std::optional<size_t> find_value_start(const std::string& json, const std::string& key) {
    const std::string needle = "\"" + key + "\"";
    size_t pos = 0;
    while ((pos = json.find(needle, pos)) != std::string::npos) {
        size_t i = pos + needle.size();
        while (i < json.size() && std::isspace(static_cast<unsigned char>(json[i]))) ++i;
        if (i < json.size() && json[i] == ':') {
            ++i;
            while (i < json.size() && std::isspace(static_cast<unsigned char>(json[i]))) ++i;
            return i;
        }
        pos += needle.size();
    }
    return std::nullopt;
}

std::string decode_string(const std::string& json, size_t start, size_t end) {
    std::string out;
    for (size_t i = start; i < end; ++i) {
        char c = json[i];
        if (c == '\\' && i + 1 < end) {
            char n = json[++i];
            switch (n) {
                case '"': out += '"'; break;
                case '\\': out += '\\'; break;
                case '/': out += '/'; break;
                case 'n': out += '\n'; break;
                case 'r': out += '\r'; break;
                case 't': out += '\t'; break;
                case 'b': out += '\b'; break;
                case 'f': out += '\f'; break;
                case 'u': {
                    if (i + 4 < end) {
                        unsigned code = 0;
                        for (int k = 1; k <= 4; ++k) {
                            char h = json[i + k];
                            code <<= 4;
                            if (h >= '0' && h <= '9') code |= static_cast<unsigned>(h - '0');
                            else if (h >= 'a' && h <= 'f') code |= static_cast<unsigned>(h - 'a' + 10);
                            else if (h >= 'A' && h <= 'F') code |= static_cast<unsigned>(h - 'A' + 10);
                        }
                        i += 4;
                        // Codifica em UTF-8 (BMP; suficiente para tokens urlsafe).
                        if (code < 0x80) {
                            out += static_cast<char>(code);
                        } else if (code < 0x800) {
                            out += static_cast<char>(0xC0 | (code >> 6));
                            out += static_cast<char>(0x80 | (code & 0x3F));
                        } else {
                            out += static_cast<char>(0xE0 | (code >> 12));
                            out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
                            out += static_cast<char>(0x80 | (code & 0x3F));
                        }
                    }
                    break;
                }
                default: out += n; break;
            }
        } else {
            out += c;
        }
    }
    return out;
}

}  // namespace

std::optional<std::string> get_string(const std::string& json, const std::string& key) {
    auto start = find_value_start(json, key);
    if (!start || *start >= json.size() || json[*start] != '"')
        return std::nullopt;
    size_t i = *start + 1;
    size_t j = i;
    while (j < json.size()) {
        if (json[j] == '\\') { j += 2; continue; }
        if (json[j] == '"') break;
        ++j;
    }
    if (j >= json.size())
        return std::nullopt;
    return decode_string(json, i, j);
}

std::optional<int64_t> get_int(const std::string& json, const std::string& key) {
    auto start = find_value_start(json, key);
    if (!start)
        return std::nullopt;
    size_t i = *start;
    bool neg = false;
    if (i < json.size() && (json[i] == '-' || json[i] == '+')) {
        neg = json[i] == '-';
        ++i;
    }
    if (i >= json.size() || !std::isdigit(static_cast<unsigned char>(json[i])))
        return std::nullopt;
    int64_t v = 0;
    while (i < json.size() && std::isdigit(static_cast<unsigned char>(json[i]))) {
        v = v * 10 + (json[i] - '0');
        ++i;
    }
    return neg ? -v : v;
}

std::optional<bool> get_bool(const std::string& json, const std::string& key) {
    auto start = find_value_start(json, key);
    if (!start)
        return std::nullopt;
    if (json.compare(*start, 4, "true") == 0)
        return true;
    if (json.compare(*start, 5, "false") == 0)
        return false;
    return std::nullopt;
}

std::optional<std::vector<std::string>> get_string_array(const std::string& json,
                                                         const std::string& key) {
    auto start = find_value_start(json, key);
    if (!start || *start >= json.size() || json[*start] != '[')
        return std::nullopt;
    std::vector<std::string> out;
    size_t i = *start + 1;
    while (i < json.size()) {
        while (i < json.size() && (std::isspace(static_cast<unsigned char>(json[i])) || json[i] == ','))
            ++i;
        if (i >= json.size() || json[i] != '"')
            break;
        size_t j = i + 1;
        while (j < json.size()) {
            if (json[j] == '\\') { j += 2; continue; }
            if (json[j] == '"') break;
            ++j;
        }
        if (j >= json.size())
            break;
        out.push_back(decode_string(json, i + 1, j));
        i = j + 1;
    }
    return out;
}

std::string escape(const std::string& raw) {
    std::string out;
    out.reserve(raw.size() + 8);
    for (char c : raw) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (static_cast<unsigned char>(c) < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out += c;
                }
        }
    }
    return out;
}

}  // namespace draftsage::json_min
