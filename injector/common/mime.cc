// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "mime.h"

#include <algorithm>

namespace draftsage {

namespace {

std::string lower_ext(const std::string& path) {
    const auto slash = path.find_last_of("/\\");
    const auto start = (slash == std::string::npos) ? 0 : slash + 1;
    const auto dot = path.find_last_of('.');
    if (dot == std::string::npos || dot < start || dot + 1 >= path.size())
        return {};
    std::string ext = path.substr(dot + 1);
    std::transform(ext.begin(), ext.end(), ext.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    return ext;
}

}  // namespace

std::string mime_for_path(const std::string& path) {
    const std::string ext = lower_ext(path);
    if (ext == "js" || ext == "mjs") return "text/javascript";
    if (ext == "css") return "text/css";
    if (ext == "html" || ext == "htm") return "text/html";
    if (ext == "json" || ext == "map") return "application/json";
    if (ext == "svg") return "image/svg+xml";
    if (ext == "png") return "image/png";
    if (ext == "jpg" || ext == "jpeg" || ext == "jfif" || ext == "pjpeg" || ext == "pjp")
        return "image/jpeg";
    if (ext == "gif") return "image/gif";
    if (ext == "webp") return "image/webp";
    if (ext == "ico") return "image/x-icon";
    if (ext == "avif") return "image/avif";
    if (ext == "bmp") return "image/bmp";
    if (ext == "mp4") return "video/mp4";
    if (ext == "webm") return "video/webm";
    if (ext == "ogg") return "audio/ogg";
    if (ext == "mp3") return "audio/mpeg";
    if (ext == "wav") return "audio/wav";
    if (ext == "flac") return "audio/flac";
    if (ext == "aac") return "audio/aac";
    if (ext == "otf") return "font/otf";
    if (ext == "eot") return "application/vnd.ms-fontobject";
    if (ext == "woff") return "font/woff";
    if (ext == "woff2") return "font/woff2";
    if (ext == "ttf") return "font/ttf";
    if (ext == "txt") return "text/plain";
    if (ext == "wasm") return "application/wasm";
    return "application/octet-stream";
}

bool mime_is_no_store(const std::string& mime) {
    return mime == "text/javascript" || mime == "application/json";
}

}  // namespace draftsage
