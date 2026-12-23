# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import json
from pathlib import Path

import pytest

from draftsage.core.clock import FakeClock
from draftsage.lcu.discovery import (
    Discovery,
    ProcInfo,
    league_dirs_from_installs,
    parse_cmdline,
    parse_lockfile,
)
from draftsage.obs import redact


def test_parse_lockfile() -> None:
    lf = parse_lockfile("LeagueClient:1234:51515:s3nha-secreta:https\n")
    assert (lf.name, lf.pid, lf.port, lf.password, lf.protocol) == (
        "LeagueClient",
        1234,
        51515,
        "s3nha-secreta",
        "https",
    )
    with pytest.raises(ValueError):
        parse_lockfile("quebrado:1")


def test_parse_cmdline() -> None:
    args = ["LeagueClientUx.exe", "--app-port=51515", "--remoting-auth-token=abcdef123", "--x"]
    assert parse_cmdline(args) == (51515, "abcdef123")
    assert parse_cmdline(["--app-port=1"]) is None


def test_installs_json(tmp_path: Path) -> None:
    lol = tmp_path / "League of Legends"
    lol.mkdir()
    (lol / "LeagueClient.exe").write_bytes(b"")
    installs = tmp_path / "RiotClientInstalls.json"
    installs.write_text(
        json.dumps({"associated_client": {f"{lol}/": "rc.exe", str(tmp_path / "x"): "rc.exe"}})
    )
    assert league_dirs_from_installs(installs) == [Path(f"{lol}/")]
    assert league_dirs_from_installs(tmp_path / "nao-existe.json") == []


def _discovery(tmp_path: Path, procs: list[ProcInfo], cmd: list[str] | None = None) -> Discovery:
    return Discovery(
        clock=FakeClock(),
        installs_path=tmp_path / "nada.json",
        processes=lambda: procs,
        cmdline=lambda pid: cmd or [],
    )


def test_probe_estados_e_lockfile(tmp_path: Path) -> None:
    d = _discovery(tmp_path, [])
    assert d.probe() is None
    assert d.state() == "closed"

    d = _discovery(tmp_path, [ProcInfo(1, "RiotClientServices.exe", None)])
    assert d.probe() is None
    assert d.state() == "riot_client"

    lol = tmp_path / "lol"
    lol.mkdir()
    (lol / "lockfile").write_text("LeagueClient:9:50001:senha-do-lockfile:https")
    ux = ProcInfo(77, "LeagueClientUx.exe", str(lol / "LeagueClientUx.exe"))
    d = _discovery(tmp_path, [ux])
    info = d.probe()
    assert info is not None
    assert d.state() == "lcux"
    assert (info.pid, info.port, info.protocol, info.source) == (77, 50001, "https", "lockfile")
    assert info.password.get_secret_value() == "senha-do-lockfile"
    assert "senha-do-lockfile" not in repr(info)
    assert redact.redact_text("x senha-do-lockfile y") == "x [redacted] y"


def test_probe_fallback_cmdline(tmp_path: Path) -> None:
    ux = ProcInfo(77, "LeagueClientUx.exe", str(tmp_path / "sem-lockfile" / "LeagueClientUx.exe"))
    d = _discovery(tmp_path, [ux], ["--app-port=50002", "--remoting-auth-token=tok-cmdline"])
    info = d.probe()
    assert info is not None
    assert (info.port, info.source, info.protocol) == (50002, "cmdline", "https")
    assert _discovery(tmp_path, [ux]).probe() is None


@pytest.mark.asyncio
async def test_wait_up_e_wait_down_com_polling(tmp_path: Path) -> None:
    lol = tmp_path / "lol"
    lol.mkdir()
    ux = ProcInfo(5, "LeagueClientUx.exe", str(lol / "LeagueClientUx.exe"))
    procs: list[ProcInfo] = []
    clock = FakeClock()
    d = Discovery(
        clock=clock,
        installs_path=tmp_path / "nada.json",
        processes=lambda: procs,
        poll_idle_s=5,
        poll_active_s=1,
    )
    assert d._interval() == 5
    procs.append(ux)
    (lol / "lockfile").write_text("LeagueClient:9:50003:pw-123456:https")
    info = await d.wait_up()
    assert info.port == 50003
    assert d._interval() == 1
    procs.clear()
    await d.wait_down()
    assert d.state() == "closed"
