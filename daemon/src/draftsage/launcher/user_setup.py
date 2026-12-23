# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
r"""Passos por usuario do instalador: modo de UI, fontes externas, auto-start e limpeza.

Chamados pelo setup (`setup-user`) e pelo desinstalador (`uninstall-cleanup`). O instalador
nao grava HKCU nem %LOCALAPPDATA% direto (spec 04 ADR-11): quem grava e este processo.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Literal

from draftsage.config.migrations import MigrationError
from draftsage.config.secrets import clear_anthropic_key
from draftsage.config.settings import (
    ConfigError,
    Paths,
    Settings,
    load_settings,
    set_user_value,
)
from draftsage.launcher import activation, autostart, version_dir
from draftsage.plugins import PANEL_DIR, pengu_plugins_dir

EXIT_PENGU_MISSING = 40

# Servicos de terceiros que recebem requisicoes (PRIVACY.md, "O que sai da maquina").
SOURCE_KEYS = (
    "builds.sources.opgg_mcp",
    "builds.sources.lolalytics",
    "builds.sources.mobalytics",
    "matchup.sources.lolalytics",
    "matchup.sources.opgg_mcp",
    "matchup.sources.mobalytics",
)

Mode = Literal["injector", "pengu", "keep"]


def set_external_sources(paths: Paths, on: bool) -> None:
    for key in SOURCE_KEYS:
        set_user_value(paths.config, key, on)


def pengu_panel_dir(settings: Settings) -> Path | None:
    base = pengu_plugins_dir(settings)
    return base / PANEL_DIR if base is not None else None


def pengu_install(paths: Paths, settings: Settings) -> int:
    """Copia o painel para <plugins do Pengu>\\draftsage\\ (C-19) e liga o modo pengu."""
    base = pengu_plugins_dir(settings)
    panel = version_dir() / "panel"
    if base is None or not base.parent.is_dir() or not (panel / "index.js").is_file():
        return EXIT_PENGU_MISSING
    shutil.copytree(panel, base / PANEL_DIR, dirs_exist_ok=True)
    set_user_value(paths.config, "system.mode", "pengu")
    activation.deactivate(paths)
    return 0


def pengu_uninstall(settings: Settings) -> None:
    target = pengu_panel_dir(settings)
    if target is not None and target.is_dir():
        shutil.rmtree(target, ignore_errors=True)


def setup_user(paths: Paths, mode: Mode, sources: bool, autostart_on: bool) -> int:
    settings = load_settings(paths.config)
    set_external_sources(paths, sources)
    set_user_value(paths.config, "system.autostart", autostart_on)
    autostart.sync(autostart_on)
    if mode == "injector":
        pengu_uninstall(settings)
        set_user_value(paths.config, "system.mode", "injector")
        return activation.activate(paths)
    if mode == "pengu":
        return pengu_install(paths, settings)
    return 0


def uninstall_cleanup(paths: Paths, purge: bool) -> int:
    """HKCU Run, ponteiro e pasta do painel no Pengu; com purge, dados e chave da Anthropic."""
    autostart.sync(False)
    activation.deactivate(paths)
    try:
        settings = load_settings(paths.config)
    except (ConfigError, MigrationError):
        settings = Settings()
    pengu_uninstall(settings)
    if purge:
        clear_anthropic_key()
        shutil.rmtree(paths.root, ignore_errors=True)
    return 0
