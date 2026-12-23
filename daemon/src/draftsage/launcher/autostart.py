# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Auto-start por usuario em HKCU Run (spec 04 ADR-11). So vale no executavel instalado."""

from __future__ import annotations

import winreg

from draftsage.launcher import daemon_exe, frozen

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "draftsage"


def command() -> str:
    return f'"{daemon_exe()}" run --idle'


def enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, VALUE)
    except OSError:
        return False
    return True


def enable() -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, command())


def disable() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, VALUE)
    except FileNotFoundError:
        pass


def sync(on: bool) -> None:
    """Aplica `system.autostart`. Fora do executavel (dev via uv) nao mexe no registro."""
    if not frozen():
        return
    if on:
        enable()
    else:
        disable()
