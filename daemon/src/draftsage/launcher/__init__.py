# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Launcher da etapa 4 (spec 04): ativacao do injetor, auto-start, modo Pengu e bandeja."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from draftsage import __version__


def frozen() -> bool:
    """True no executavel do PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    r"""Pasta da instalacao ({app}). Empacotado: {app}\daemon\draftsage.exe -> {app}."""
    if frozen():
        return Path(sys.executable).resolve().parent.parent
    return Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "draftsage"


def version_dir() -> Path:
    return app_dir() / "versions" / __version__


def daemon_exe() -> Path:
    """draftsage.exe (sem console) ao lado do executavel atual."""
    return Path(sys.executable).resolve().with_name("draftsage.exe")
