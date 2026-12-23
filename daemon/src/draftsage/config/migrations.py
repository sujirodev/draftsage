# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Migracoes do config.toml do usuario por schema_version (RF-37)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

CURRENT_SCHEMA_VERSION = 1

# versao de origem -> funcao que leva para versao + 1
MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


class MigrationError(Exception):
    """Migracao de config falhou (codigo de saida 5)."""


def _legacy_auto_accept(data: dict[str, Any]) -> bool:
    """`features.auto_accept_opts.delay_ms` (fixo) vira a faixa min/max sorteada."""
    features = data.get("features")
    opts = features.get("auto_accept_opts") if isinstance(features, dict) else None
    if not isinstance(opts, dict) or "delay_ms" not in opts:
        return False
    delay = opts.pop("delay_ms")
    if isinstance(delay, int) and not isinstance(delay, bool) and delay >= 0:
        opts.setdefault("min_delay_ms", delay)
        opts.setdefault("max_delay_ms", max(delay, LEGACY_MAX_DELAY_MS))
    return True


LEGACY_MAX_DELAY_MS = 4500

# Ajustes sem troca de schema_version: chaves renomeadas dentro da mesma versao.
FIXUPS: tuple[Callable[[dict[str, Any]], bool], ...] = (_legacy_auto_accept,)


def migrate(data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    fixed = copy.deepcopy(data)
    touched = any([fix(fixed) for fix in FIXUPS])
    out, changed = _migrate_versions(fixed if touched else data)
    return out, changed or touched


def _migrate_versions(data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    version = data.get("schema_version", CURRENT_SCHEMA_VERSION)
    if not isinstance(version, int) or version < 1:
        raise MigrationError(f"schema_version invalido: {version!r}")
    if version > CURRENT_SCHEMA_VERSION:
        raise MigrationError(
            f"config.toml e de uma versao mais nova ({version} > {CURRENT_SCHEMA_VERSION})"
        )
    if version == CURRENT_SCHEMA_VERSION:
        return data, False
    out = copy.deepcopy(data)
    while version < CURRENT_SCHEMA_VERSION:
        step = MIGRATIONS.get(version)
        if step is None:
            raise MigrationError(f"sem migracao a partir da versao {version}")
        out = step(out)
        version += 1
        out["schema_version"] = version
    return out, True
