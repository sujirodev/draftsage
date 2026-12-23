# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Plugin de progresso da suite (AJ-31): ETA e escrita do arquivo."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from tests.progress_plugin import Eta, ProgressPlugin, load_durations, write_atomic


def test_eta_com_historico_soma_os_que_faltam() -> None:
    eta = Eta(["a", "b", "c"], {"a": 1.0, "b": 2.0, "c": 3.0, "velho": 9.0})
    assert eta.remaining_s() == 6.0
    eta.finish("a", 1.5)
    assert eta.remaining_s() == 5.0
    eta.finish("c", 2.0)
    assert eta.remaining_s() == 2.0
    eta.finish("b", 2.0)
    assert eta.remaining_s() == 0.0


def test_eta_sem_historico_usa_media_dos_executados() -> None:
    eta = Eta(["a", "b", "c", "d"], {})
    assert eta.remaining_s() is None
    eta.finish("a", 1.0)
    eta.finish("b", 3.0)
    assert eta.remaining_s() == 4.0  # 2 restantes x media 2 s


def test_eta_mistura_historico_e_media() -> None:
    eta = Eta(["a", "novo1", "novo2"], {"a": 10.0})
    eta.finish("novo1", 0.5)
    assert eta.remaining_s() == 10.5  # a (10 s) + novo2 pela media (0,5 s)


def test_write_atomic_troca_o_arquivo_sem_sobrar_temporario(tmp_path: Path) -> None:
    path = tmp_path / ".test-progress.json"
    assert write_atomic(path, {"done": 1})
    assert write_atomic(path, {"done": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"done": 2}
    assert [p.name for p in tmp_path.iterdir()] == [".test-progress.json"]


def test_write_atomic_falha_sem_derrubar(tmp_path: Path) -> None:
    assert write_atomic(tmp_path / "nao-existe" / "x.json", {"done": 1}) is False


def test_load_durations_ignora_arquivo_ausente_ou_invalido(tmp_path: Path) -> None:
    path = tmp_path / "d.json"
    assert load_durations(path) == {}
    path.write_text("{quebrado", encoding="utf-8")
    assert load_durations(path) == {}
    path.write_text(json.dumps({"a": 1.5, "b": "x"}), encoding="utf-8")
    assert load_durations(path) == {"a": 1.5}


def _report(nodeid: str, when: str, duration: float, failed: bool = False) -> pytest.TestReport:
    return cast(
        pytest.TestReport,
        SimpleNamespace(nodeid=nodeid, when=when, duration=duration, failed=failed),
    )


def _run(plugin: ProgressPlugin, nodeid: str, call_s: float, failed: bool = False) -> None:
    plugin.pytest_runtest_logstart(nodeid)
    for when, d in (("setup", 0.1), ("call", call_s), ("teardown", 0.1)):
        plugin.pytest_runtest_logreport(_report(nodeid, when, d, failed and when == "call"))
    plugin.pytest_runtest_logfinish(nodeid)


def _read(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def test_plugin_grava_progresso_a_cada_teste_e_duracoes_no_fim(tmp_path: Path) -> None:
    ids = ["tests/a.py::t1", "tests/a.py::t2", "tests/b.py::t3"]
    (tmp_path / ".test-durations.json").write_text(
        json.dumps({ids[1]: 2.0, "tests/x.py::fora": 7.0}), encoding="utf-8"
    )
    plugin = ProgressPlugin(tmp_path)
    session = cast(pytest.Session, SimpleNamespace(items=[SimpleNamespace(nodeid=i) for i in ids]))
    plugin.pytest_collection_finish(session)
    progress = tmp_path / ".test-progress.json"
    first = _read(progress)
    assert (first["done"], first["total"], first["eta_s"], first["finished"]) == (0, 3, None, False)
    assert first["started_at"].endswith("+00:00")

    _run(plugin, ids[0], 0.8)
    mid = _read(progress)
    assert (mid["done"], mid["failed"], mid["current"]) == (1, 0, "tests/a.py")
    assert mid["eta_s"] == pytest.approx(3.0)  # t2 do historico (2 s) + t3 pela media (1 s)

    _run(plugin, ids[1], 1.8, failed=True)
    _run(plugin, ids[2], 0.3)
    plugin.pytest_sessionfinish(cast(pytest.Session, None))
    end = _read(progress)
    assert (end["done"], end["failed"], end["eta_s"], end["finished"]) == (3, 1, 0.0, True)
    assert end["current"] is None
    durations = _read(tmp_path / ".test-durations.json")
    assert durations[ids[0]] == pytest.approx(1.0)
    assert durations[ids[1]] == pytest.approx(2.0)
    assert durations["tests/x.py::fora"] == 7.0  # rodada parcial nao apaga o resto
