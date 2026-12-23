# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Instancia unica, evento de parada, token e bridge.json (00-visao-geral C-07, C-08, C-22)."""

from __future__ import annotations

import asyncio
import ctypes
import json
import os
import secrets
from ctypes import wintypes
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from draftsage import API_VERSION, __version__
from draftsage.config.settings import Paths, atomic_write_text
from draftsage.obs.redact import register_secret

MUTEX_NAME = r"Local\draftsage-daemon"
SHUTDOWN_EVENT_NAME = r"Local\draftsage-shutdown"
BRIDGE_SCHEMA = 1

_ERROR_ALREADY_EXISTS = 183
_EVENT_MODIFY_STATE = 0x0002
_WAIT_OBJECT_0 = 0

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_k32.OpenEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.SetEvent.restype = wintypes.BOOL
_k32.ResetEvent.argtypes = [wintypes.HANDLE]
_k32.ResetEvent.restype = wintypes.BOOL
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_k32.OpenMutexW.restype = wintypes.HANDLE
_SYNCHRONIZE = 0x00100000


class InstanceLock:
    """Mutex nomeado do Windows. acquire() devolve False se outra instancia ja o possui."""

    def __init__(self, name: str = MUTEX_NAME) -> None:
        self.name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        handle = _k32.CreateMutexW(None, False, self.name)
        err = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(err)
        if err == _ERROR_ALREADY_EXISTS:
            _k32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle:
            _k32.CloseHandle(self._handle)
            self._handle = None

    def __enter__(self) -> InstanceLock:
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


class ShutdownEvent:
    """Evento nomeado de parada (Local\\draftsage-shutdown), manual reset."""

    def __init__(self, name: str = SHUTDOWN_EVENT_NAME) -> None:
        self.name = name
        handle = _k32.CreateEventW(None, True, False, name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle: int | None = handle
        _k32.ResetEvent(handle)

    def is_set(self, timeout_ms: int = 0) -> bool:
        if not self._handle:
            return False
        return bool(_k32.WaitForSingleObject(self._handle, timeout_ms) == _WAIT_OBJECT_0)

    async def wait(self, poll_ms: int = 500) -> None:
        while not await asyncio.to_thread(self.is_set, poll_ms):
            pass

    def close(self) -> None:
        if self._handle:
            _k32.CloseHandle(self._handle)
            self._handle = None


def signal_shutdown(name: str = SHUTDOWN_EVENT_NAME) -> bool:
    """Sinaliza o evento de parada de uma instancia ativa. False se nao ha instancia."""
    handle = _k32.OpenEventW(_EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(_k32.SetEvent(handle))
    finally:
        _k32.CloseHandle(handle)


def instance_running(name: str = MUTEX_NAME) -> bool:
    """True se algum daemon desta sessao possui o mutex."""
    handle = _k32.OpenMutexW(_SYNCHRONIZE, False, name)
    if not handle:
        return False
    _k32.CloseHandle(handle)
    return True


def load_or_create_token(path: Path) -> str:
    """Token persistente (C-08): gerado no primeiro start e reaproveitado."""
    token = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    if not token:
        token = secrets.token_urlsafe(32)
        atomic_write_text(path, token)
    register_secret(token)
    return token


def rotate_token(paths: Paths) -> str:
    """Gera token novo e regrava token e bridge.json (se existir)."""
    token = secrets.token_urlsafe(32)
    atomic_write_text(paths.token, token)
    register_secret(token)
    bridge = read_bridge(paths.bridge)
    if bridge is not None:
        bridge["token"] = token
        atomic_write_text(paths.bridge, json.dumps(bridge, ensure_ascii=False))
    return token


def bridge_payload(
    *, port: int, token: str, started_at: datetime, pid: int | None = None
) -> dict[str, Any]:
    return {
        "schema": BRIDGE_SCHEMA,
        "name": "draftsage",
        "host": "127.0.0.1",
        "port": port,
        "token": token,
        "pid": pid if pid is not None else os.getpid(),
        "version": __version__,
        "api_version": API_VERSION,
        "started_at": started_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def write_bridge(path: Path, *, port: int, token: str, started_at: datetime) -> dict[str, Any]:
    data = bridge_payload(port=port, token=token, started_at=started_at)
    atomic_write_text(path, json.dumps(data, ensure_ascii=False))
    return data


def read_bridge(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def remove_bridge(path: Path, pid: int | None = None) -> bool:
    """Remove o bridge.json no shutdown limpo, so se ele for deste processo."""
    data = read_bridge(path)
    if data is None or data.get("pid") != (pid if pid is not None else os.getpid()):
        return False
    path.unlink(missing_ok=True)
    return True
