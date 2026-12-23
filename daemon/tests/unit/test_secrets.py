# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import pytest

from draftsage.config import secrets
from tests.conftest import MemoryKeyring


def test_set_get_clear(memory_keyring: MemoryKeyring) -> None:
    assert secrets.anthropic_key_status() == "missing"
    secrets.set_anthropic_key("  sk-ant-abc123  ")
    assert memory_keyring.store[("draftsage", "anthropic_api_key")] == "sk-ant-abc123"
    assert secrets.get_anthropic_key() == "sk-ant-abc123"
    assert secrets.anthropic_key_status() == "configured"
    assert secrets.clear_anthropic_key() is True
    assert secrets.clear_anthropic_key() is False
    assert secrets.get_anthropic_key() is None


def test_fallback_env(memory_keyring: MemoryKeyring, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-env")
    assert secrets.get_anthropic_key() == "sk-ant-env"


def test_chave_vazia_rejeitada(memory_keyring: MemoryKeyring) -> None:
    with pytest.raises(ValueError):
        secrets.set_anthropic_key("   ")
