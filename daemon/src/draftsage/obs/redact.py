# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Redacao de segredos e dados pessoais em logs (spec 01 secao 8.4)."""

from __future__ import annotations

import re
import threading
from collections.abc import MutableMapping
from typing import Any

REDACTED = "[redacted]"

# Chaves normalizadas (minusculas, sem "_" e "-").
SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "password",
        "remotingauthtoken",
        "token",
        "apikey",
        "anthropicapikey",
        "xapikey",
        "puuid",
        "summonerid",
        "gamename",
        "tagline",
    }
)

_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]+"),
    re.compile(r"(?i)(\b(?:bearer|basic)\s+)[A-Za-z0-9._~+/=\-]+"),
    re.compile(r"(?i)(--remoting-auth-token=)\S+"),
    re.compile(
        r"(?i)(\"?(?:puuid|token|password|summoner_?id|game_?name|tag_?line)\"?\s*[:=]\s*\"?)"
        r"[^\s\",}]+"
    ),
]

_secrets: set[str] = set()
_lock = threading.Lock()


def register_secret(value: str | None) -> None:
    """Registra um valor literal (senha do lockfile, token) para sumir de qualquer log."""
    if value and len(value) >= 6:
        with _lock:
            _secrets.add(value)


def clear_secrets() -> None:
    with _lock:
        _secrets.clear()


def _norm(key: str) -> str:
    return key.lower().replace("_", "").replace("-", "")


def redact_text(text: str) -> str:
    with _lock:
        secrets = sorted(_secrets, key=len, reverse=True)
    for s in secrets:
        text = text.replace(s, REDACTED)
    for p in _PATTERNS:
        text = p.sub(lambda m: (m.group(1) if m.groups() else "") + REDACTED, text)
    return text


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {
            k: REDACTED if isinstance(k, str) and _norm(k) in SENSITIVE_KEYS else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(redact(v) for v in value)
    return value


def redact_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Processor do structlog; roda depois de format_exc_info para pegar tracebacks."""
    for k in list(event_dict):
        v = event_dict[k]
        if _norm(k) in SENSITIVE_KEYS:
            event_dict[k] = REDACTED
        elif isinstance(v, str | dict | list | tuple):
            event_dict[k] = redact(v)
        elif isinstance(v, BaseException):
            event_dict[k] = redact_text(repr(v))
    return event_dict
