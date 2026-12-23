# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from draftsage.config.settings import Paths
from draftsage.obs import redact

# Progresso e ETA da suite em .test-progress.json (AJ-31); vale para qualquer selecao de testes.
pytest_plugins = ["tests.progress_plugin"]


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()  # type: ignore[no-untyped-call]
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.store:
            raise PasswordDeleteError("ausente")
        del self.store[(service, username)]


@pytest.fixture
def memory_keyring(monkeypatch: pytest.MonkeyPatch) -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    kr = MemoryKeyring()
    keyring.set_keyring(kr)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield kr
    keyring.set_keyring(previous)


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    return Paths(tmp_path / "data")


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    import os

    for k in list(os.environ):
        if k.upper().startswith("DRAFTSAGE_"):
            monkeypatch.delenv(k)
    # o CLI real do Claude Code nunca entra nos testes; quem precisa injeta um falso
    monkeypatch.setattr("draftsage.llm.claude_cli.find_claude_cli", lambda configured="": None)
    yield
    redact.clear_secrets()
