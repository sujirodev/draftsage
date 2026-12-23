# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Limpeza de sala custom nos testes ao vivo: garante que nao sobra partida no servidor.

So stdlib, para o `spikes/demo_practice.py` (rodado com `python -I`) importar tambem.

Regras aprendidas na pratica (2026-12-22):
- Matar o jogo (TerminateProcess / Stop-Process -Force) deixa a partida viva no servidor e o
  client fica em `Reconnect` por minutos. Fechar com WM_CLOSE (Alt+F4) encerra direito; na tela
  de carregamento o jogo ignora o WM_CLOSE, entao repetimos a cada ~10 s.
- Sair da champ select custom com hover ativo e deixar o timer acabar trava o campeao sozinho
  e inicia a partida. Por isso limpamos o hover e cancelamos a sala logo no inicio.
- `Reconnect` sem o jogo: POST /lol-gameflow/v1/reconnect, esperar a janela, fechar com
  WM_CLOSE, dispensar o fim de jogo e conferir a fase `None`.

Nunca entra em fila de matchmaking nem aceita ready-check.
"""

from __future__ import annotations

import base64
import csv
import ctypes
import json
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any

GAME_EXE = "League of Legends.exe"
LOCKFILE = Path(r"C:\Riot Games\League of Legends\lockfile")
RIOT_PEM = Path(__file__).resolve().parents[2] / "src" / "draftsage" / "lcu" / "riotgames.pem"
WM_CLOSE = 0x0010
GW_OWNER = 4
END_OF_GAME = ("WaitingForStats", "PreEndOfGame", "EndOfGame")

Log = Callable[[str], None]


class Lcu:
    """Cliente REST minimo da LCU (urllib), com TLS ancorado no riotgames.pem."""

    def __init__(self, port: int, password: str) -> None:
        self.base = f"https://127.0.0.1:{port}"
        self.auth = "Basic " + base64.b64encode(f"riot:{password}".encode()).decode()
        self.ctx = ssl.create_default_context(cafile=str(RIOT_PEM))
        self.ctx.check_hostname = False
        self.ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT

    @classmethod
    def from_lockfile(cls, path: Path = LOCKFILE) -> Lcu:
        _, _, port, password, _ = path.read_text(encoding="utf-8").strip().split(":")
        return cls(int(port), password)

    def __call__(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(  # noqa: S310 - so https://127.0.0.1
            self.base + path,
            data=data,
            method=method,
            headers={"Authorization": self.auth, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=15) as resp:  # noqa: S310
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw) if raw else None
            except ValueError:
                return e.code, raw.decode(errors="replace")

    def phase(self) -> str:
        status, body = self("GET", "/lol-gameflow/v1/gameflow-phase")
        return body if status == 200 and isinstance(body, str) else f"?{status}"


# Janela do jogo -------------------------------------------------------------------------


def game_pids() -> set[int]:
    """Pids do jogo pelo tasklist (so le a lista de processos, nao abre handle)."""
    out = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {GAME_EXE}", "/FO", "CSV", "/NH"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return {
        int(row[1])
        for row in csv.reader(out.splitlines())
        if len(row) > 1 and row[0].lower() == GAME_EXE.lower() and row[1].isdigit()
    }


def _user32() -> Any:
    u = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
    u.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetWindow.restype = wintypes.HWND
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    return u


def game_windows(pids: set[int]) -> list[int]:
    """Janelas de topo (sem dono) dos pids; as visiveis primeiro, como o CloseMainWindow."""
    if not pids:
        return []
    user32 = _user32()
    found: list[tuple[int, bool]] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[attr-defined]

    def cb(hwnd: int, _: int) -> bool:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and not user32.GetWindow(hwnd, GW_OWNER):
            found.append((hwnd, bool(user32.IsWindowVisible(hwnd))))
        return True

    user32.EnumWindows(proc(cb), 0)
    visible = [h for h, v in found if v]
    return visible or [h for h, _ in found]


def close_game(log: Log = print) -> bool:
    """Manda WM_CLOSE (Alt+F4) para o jogo. Nunca mata o processo. True se havia jogo."""
    pids = game_pids()
    if not pids:
        return False
    hwnds = game_windows(pids)
    user32 = _user32() if hwnds else None
    for hwnd in hwnds:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    log(f"jogo aberto (pids {sorted(pids)}): WM_CLOSE em {len(hwnds)} janela(s)")
    return True


# Champ select e sala ----------------------------------------------------------------------


def clear_hover(lcu: Lcu, log: Log = print) -> None:
    """Tira o hover da action de pick ainda nao travada (senao o timer trava sozinho)."""
    status, cs = lcu("GET", "/lol-champ-select/v1/session")
    if status != 200 or not isinstance(cs, dict):
        return
    me = cs.get("localPlayerCellId")
    for group in cs.get("actions") or []:
        for a in group:
            if (
                a.get("actorCellId") == me
                and a.get("type") == "pick"
                and not a.get("completed")
                and a.get("championId")
            ):
                r = lcu(
                    "PATCH", f"/lol-champ-select/v1/session/actions/{a['id']}", {"championId": 0}
                )
                log(f"hover limpo na action {a['id']}: HTTP {r[0]}")


def leave_champ_select(lcu: Lcu, log: Log = print) -> None:
    clear_hover(lcu, log)
    r = lcu("POST", "/lol-lobby/v1/lobby/custom/cancel-champ-select")
    log(f"cancel-champ-select: HTTP {r[0]}")


def ensure_no_game(lcu: Lcu, *, timeout_s: float = 600, log: Log = print) -> None:
    """Leva o client de volta a `None` sem partida pendente. Falha alto se nao conseguir."""
    deadline = time.monotonic() + timeout_s
    last_close = last_reconnect = -1e9
    phase = lcu.phase()
    log(f"limpeza: fase inicial {phase}")
    while True:
        now = time.monotonic()
        has_game = bool(game_pids())
        if phase == "None" and not has_game:
            log("limpeza: fase None, sem jogo aberto")
            return
        if now > deadline:
            raise AssertionError(f"limpeza falhou: fase {phase}, jogo aberto={has_game}")
        if has_game:
            if now - last_close >= 10:
                close_game(log)
                last_close = now
        elif phase == "ChampSelect":
            leave_champ_select(lcu, log)
        elif phase == "Lobby":
            log(f"saindo da sala: HTTP {lcu('DELETE', '/lol-lobby/v2/lobby')[0]}")
        elif phase == "Matchmaking":
            r = lcu("DELETE", "/lol-lobby/v2/lobby/matchmaking/search")
            log(f"busca cancelada: HTTP {r[0]}")
        elif phase == "Reconnect" and now - last_reconnect >= 60:
            log(
                f"Reconnect sem jogo: reconnect HTTP {lcu('POST', '/lol-gameflow/v1/reconnect')[0]}"
            )
            last_reconnect = now
        elif phase in END_OF_GAME:
            r = lcu("POST", "/lol-end-of-game/v1/state/dismiss-stats")
            log(f"{phase}: dismiss-stats HTTP {r[0]}")
        time.sleep(2)
        phase = lcu.phase()


def watch_and_close(lcu: Lcu, *, until_s: float, log: Log = print) -> bool:
    """Espera ate `until_s` segundos o jogo abrir; se abrir, roda a limpeza. True se abriu."""
    deadline = time.monotonic() + until_s
    while time.monotonic() < deadline:
        if game_pids() or lcu.phase() in ("GameStart", "InProgress", "Reconnect"):
            ensure_no_game(lcu, log=log)
            return True
        time.sleep(2)
    return False
