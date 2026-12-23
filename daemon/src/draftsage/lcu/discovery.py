# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Descoberta do client: RiotClientInstalls.json + psutil + lockfile, fallback cmdline (C-24)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import psutil
import structlog
from pydantic import SecretStr

from draftsage.core.clock import Clock, RealClock
from draftsage.obs import redact

log = structlog.stdlib.get_logger(__name__)

RIOT_CLIENT_INSTALLS = Path(r"C:\ProgramData\Riot Games\RiotClientInstalls.json")
LCUX = "leagueclientux.exe"
GAME = "league of legends.exe"
RIOT_CLIENT = frozenset({"riotclientservices.exe", "leagueclient.exe", "riot client.exe"})

ClientState = Literal["closed", "riot_client", "lcux"]


@dataclass(frozen=True)
class ClientInfo:
    install_dir: Path
    pid: int
    port: int
    password: SecretStr
    protocol: str
    source: Literal["lockfile", "cmdline"]


class ClientWatch(Protocol):
    async def wait_up(self) -> ClientInfo: ...
    async def wait_down(self) -> None: ...
    def state(self) -> ClientState: ...


@dataclass(frozen=True)
class Lockfile:
    name: str
    pid: int
    port: int
    password: str
    protocol: str


def parse_lockfile(text: str) -> Lockfile:
    """Formato `name:pid:port:password:protocol`."""
    parts = text.strip().split(":")
    if len(parts) != 5:
        raise ValueError("lockfile com formato inesperado")
    name, pid, port, password, protocol = parts
    return Lockfile(name, int(pid), int(port), password, protocol)


def parse_cmdline(args: Iterable[str]) -> tuple[int, str] | None:
    """Extrai `--app-port` e `--remoting-auth-token` da linha de comando do LCUX."""
    port: int | None = None
    token: str | None = None
    for a in args:
        if a.startswith("--app-port="):
            port = int(a.split("=", 1)[1])
        elif a.startswith("--remoting-auth-token="):
            token = a.split("=", 1)[1]
    if port is None or not token:
        return None
    return port, token


def league_dirs_from_installs(path: Path = RIOT_CLIENT_INSTALLS) -> list[Path]:
    """Pastas do LoL listadas em `associated_client` (as que tem LeagueClient.exe)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    assoc = data.get("associated_client") or {}
    return [Path(d) for d in assoc if (Path(d) / "LeagueClient.exe").exists()]


@dataclass(frozen=True)
class ProcInfo:
    pid: int
    name: str
    exe: str | None


def _iter_processes() -> list[ProcInfo]:
    out = []
    for p in psutil.process_iter(["pid", "name", "exe"]):
        info: dict[str, Any] = p.info
        name = info.get("name") or ""
        if name.lower() == LCUX or name.lower() in RIOT_CLIENT:
            out.append(ProcInfo(info["pid"], name, info.get("exe")))
    return out


def game_running() -> bool:
    """Processo do jogo aberto? So le nomes de processo (nunca abre handle no jogo)."""
    return any((p.info.get("name") or "").lower() == GAME for p in psutil.process_iter(["name"]))


def _cmdline(pid: int) -> list[str]:
    try:
        return list(psutil.Process(pid).cmdline())
    except (psutil.Error, OSError):
        return []


class Discovery:
    """Implementa ClientWatch com polling adaptativo (5 s ocioso, 1 s com Riot Client aberto)."""

    def __init__(
        self,
        league_dir: str = "",
        *,
        clock: Clock | None = None,
        poll_idle_s: float = 5.0,
        poll_active_s: float = 1.0,
        installs_path: Path = RIOT_CLIENT_INSTALLS,
        processes: Callable[[], list[ProcInfo]] = _iter_processes,
        cmdline: Callable[[int], list[str]] = _cmdline,
    ) -> None:
        self._league_dir = Path(league_dir) if league_dir else None
        self._clock = clock or RealClock()
        self._idle = poll_idle_s
        self._active = poll_active_s
        self._installs = installs_path
        self._processes = processes
        self._cmdline = cmdline
        self._state: ClientState = "closed"

    def state(self) -> ClientState:
        return self._state

    def _candidate_dirs(self, lcux: ProcInfo | None) -> list[Path]:
        dirs: list[Path] = []
        if self._league_dir:
            dirs.append(self._league_dir)
        if lcux and lcux.exe:
            dirs.append(Path(lcux.exe).parent)
        dirs.extend(league_dirs_from_installs(self._installs))
        return list(dict.fromkeys(dirs))

    def probe(self) -> ClientInfo | None:
        """Uma varredura sincrona (rodar via asyncio.to_thread)."""
        procs = self._processes()
        lcux = next((p for p in procs if p.name.lower() == LCUX), None)
        if lcux is None:
            self._state = "riot_client" if procs else "closed"
            return None
        self._state = "lcux"
        dirs = self._candidate_dirs(lcux)
        for d in dirs:
            try:
                lf = parse_lockfile((d / "lockfile").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            redact.register_secret(lf.password)
            return ClientInfo(d, lcux.pid, lf.port, SecretStr(lf.password), lf.protocol, "lockfile")
        parsed = parse_cmdline(self._cmdline(lcux.pid))
        if parsed is None:
            return None
        port, token = parsed
        redact.register_secret(token)
        install = dirs[0] if dirs else Path()
        return ClientInfo(install, lcux.pid, port, SecretStr(token), "https", "cmdline")

    def _interval(self) -> float:
        return self._active if self._state != "closed" else self._idle

    async def wait_up(self) -> ClientInfo:
        while True:
            info = await asyncio.to_thread(self.probe)
            if info is not None:
                log.info("lcu.discovered", pid=info.pid, port=info.port, source=info.source)
                return info
            await self._clock.sleep(self._interval())

    async def wait_down(self) -> None:
        while True:
            info = await asyncio.to_thread(self.probe)
            if info is None:
                return
            await self._clock.sleep(self._active)
