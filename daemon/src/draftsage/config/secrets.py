# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Chave da Anthropic no Credential Manager via keyring (00-visao-geral C-21)."""

from __future__ import annotations

import os

import keyring
from keyring.errors import PasswordDeleteError

SERVICE = "draftsage"
ANTHROPIC_USER = "anthropic_api_key"
ENV_FALLBACK = "ANTHROPIC_API_KEY"


def get_anthropic_key() -> str | None:
    """Keyring primeiro, depois ANTHROPIC_API_KEY. Sincrono: chamar via asyncio.to_thread."""
    key = keyring.get_password(SERVICE, ANTHROPIC_USER)
    return key or os.environ.get(ENV_FALLBACK) or None


def set_anthropic_key(key: str) -> None:
    key = key.strip()
    if not key:
        raise ValueError("chave vazia")
    keyring.set_password(SERVICE, ANTHROPIC_USER, key)


def clear_anthropic_key() -> bool:
    """Remove a chave do keyring. Retorna False se nao havia chave."""
    try:
        keyring.delete_password(SERVICE, ANTHROPIC_USER)
    except PasswordDeleteError:
        return False
    return True


def anthropic_key_status() -> str:
    return "configured" if get_anthropic_key() else "missing"
