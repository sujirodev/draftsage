# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from draftsage.__main__ import main
from draftsage.config.settings import Paths, atomic_write_text
from draftsage.core import instance
from tests.conftest import MemoryKeyring


def test_config_get_e_set(paths: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    root = str(paths.root)
    assert main(["--data-dir", root, "config", "set", "features.runes", "false"]) == 0
    assert main(["--data-dir", root, "config", "get", "features.runes"]) == 0
    assert capsys.readouterr().out.strip() == "false"
    assert main(["--data-dir", root, "config", "get", "nao.existe"]) == 2
    assert main(["--data-dir", root, "config", "set", "api.host", "0.0.0.0"]) == 3


def test_run_com_config_invalida_sai_3(paths: Paths) -> None:
    atomic_write_text(paths.config, "[api\n")
    assert main(["run", "--data-dir", str(paths.root)]) == 3


def test_run_com_schema_novo_sai_5(paths: Paths) -> None:
    atomic_write_text(paths.config, "schema_version = 7\n")
    assert main(["run", "--data-dir", str(paths.root)]) == 5


def test_print_e_rotate_token(paths: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    root = str(paths.root)
    assert main(["--data-dir", root, "print-token"]) == 0
    first = capsys.readouterr().out.strip()
    assert main(["--data-dir", root, "rotate-token"]) == 0
    capsys.readouterr()
    assert main(["--data-dir", root, "print-token"]) == 0
    assert capsys.readouterr().out.strip() != first


def test_secrets_clear(memory_keyring: MemoryKeyring, capsys: pytest.CaptureFixture[str]) -> None:
    memory_keyring.store[("draftsage", "anthropic_api_key")] = "sk-ant-x"
    assert main(["secrets", "clear"]) == 0
    assert memory_keyring.store == {}


def _spawn(root: Path) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-m", "draftsage", "run", "--idle", "--data-dir", str(root)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_run_sobe_para_com_evento_e_segunda_instancia_sai_0(paths: Paths) -> None:
    probe = instance.InstanceLock()
    if not probe.acquire():
        pytest.skip("ha um daemon draftsage rodando nesta maquina")
    probe.release()

    first = _spawn(paths.root)
    try:
        log = paths.logs / "daemon.log"
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if log.exists() and "supervisor.start" in log.read_text(encoding="utf-8"):
                break
            time.sleep(0.1)
        else:
            pytest.fail("daemon nao subiu")
        second = _spawn(paths.root)
        assert second.wait(15) == 0
        assert first.poll() is None
        assert instance.signal_shutdown()
        assert first.wait(10) == 0
    finally:
        if first.poll() is None:
            first.kill()
    events = [json.loads(line)["event"] for line in log.read_text(encoding="utf-8").splitlines()]
    assert "daemon.already_running" in events
    assert events[-1] == "daemon.stopped"
    assert paths.token.exists()


def _free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_run_api_bridge_shutdown_e_segunda_instancia(paths: Paths) -> None:
    """CA-01 (health em ate 3 s), CA-20 (segunda instancia nao mexe no bridge.json) e CA-21."""
    import httpx2

    from draftsage.core.instance import read_bridge

    probe = instance.InstanceLock()
    if not probe.acquire():
        pytest.skip("ha um daemon draftsage rodando nesta maquina")
    probe.release()

    port = _free_port()
    cmd = [sys.executable, "-m", "draftsage", "run", "--idle", "--data-dir", str(paths.root)]
    t0 = time.monotonic()
    first = subprocess.Popen([*cmd, "--port", str(port)])
    try:
        health = None
        while time.monotonic() - t0 < 10 and health is None:
            try:
                health = httpx2.get(f"http://127.0.0.1:{port}/v1/health", timeout=0.5).json()
            except httpx2.TransportError:
                time.sleep(0.05)
        assert health is not None, "API nao subiu"
        elapsed = time.monotonic() - t0
        assert health["name"] == "draftsage"
        # O python.exe do venv no Windows e um lancador: o pid real e o do filho.
        # Meta de 3 s (RNF-05) medida aqui com o interpretador, nao com o binario.
        assert elapsed < 3, f"health em {elapsed:.2f} s"
        bridge_path = paths.bridge
        bridge = read_bridge(bridge_path)
        assert bridge is not None and bridge["port"] == port and bridge["pid"] == health["pid"]
        before = bridge_path.read_bytes()

        second = subprocess.Popen([*cmd, "--port", str(port + 1)])
        assert second.wait(15) == 0
        assert bridge_path.read_bytes() == before

        auth = {"Authorization": f"Bearer {bridge['token']}"}
        state = httpx2.get(f"http://127.0.0.1:{port}/v1/state", headers=auth).json()
        assert state["connection"]["state"] in ("waiting_client", "connecting", "connected")
        t1 = time.monotonic()
        r = httpx2.post(f"http://127.0.0.1:{port}/v1/shutdown", headers=auth, json={})
        assert r.status_code == 202
        assert first.wait(5) == 0
        assert time.monotonic() - t1 < 5
        assert not bridge_path.exists()
    finally:
        if first.poll() is None:
            first.kill()
