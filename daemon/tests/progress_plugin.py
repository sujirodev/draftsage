# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Progresso e previsao de fim da suite (AJ-31).

Grava `.test-progress.json` (na raiz do daemon) a cada teste, com `done`, `total`, `failed`,
`current`, `elapsed_s`, `eta_s`, `started_at` e `finished`, para quem acompanha a suite em
segundo plano (`scripts/test-progress.ps1`). As duracoes de cada teste ficam em
`.test-durations.json`; o ETA e a soma das duracoes conhecidas dos testes que faltam, e os sem
historico contam pela media dos ja executados nesta rodada.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

PROGRESS_FILE = ".test-progress.json"
DURATIONS_FILE = ".test-durations.json"


def write_atomic(path: Path, data: dict[str, Any]) -> bool:
    """Escreve num temporario e troca de uma vez; leitor nunca ve JSON pela metade.

    No Windows a troca falha se outro processo estiver com o arquivo aberto: pula esta escrita
    (a proxima atualiza) em vez de derrubar a suite.
    """
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        return False
    return True


def load_durations(path: Path) -> dict[str, float]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: float(v) for k, v in raw.items() if isinstance(v, int | float)}


class Eta:
    """Soma das duracoes dos que faltam, atualizada em O(1) por teste."""

    def __init__(self, nodeids: Iterable[str], history: dict[str, float]) -> None:
        self.history = history
        self.pending = set(nodeids)
        self.known_s = sum(history[n] for n in self.pending if n in history)
        self.unknown = sum(1 for n in self.pending if n not in history)
        self.run_s = 0.0
        self.runs = 0

    def finish(self, nodeid: str, duration_s: float) -> None:
        if nodeid in self.pending:
            self.pending.discard(nodeid)
            if nodeid in self.history:
                self.known_s -= self.history[nodeid]
            else:
                self.unknown -= 1
        self.run_s += duration_s
        self.runs += 1

    def remaining_s(self) -> float | None:
        if not self.pending:
            return 0.0
        if self.unknown == 0:
            return max(0.0, self.known_s)
        if self.runs == 0:
            return None  # sem historico e nada executado ainda: sem previsao
        return max(0.0, self.known_s) + self.unknown * (self.run_s / self.runs)


class ProgressPlugin:
    def __init__(self, root: Path) -> None:
        self.progress_path = root / PROGRESS_FILE
        self.durations_path = root / DURATIONS_FILE
        self.started_at = datetime.now(UTC).isoformat(timespec="seconds")
        self.t0 = time.monotonic()
        self.history = load_durations(self.durations_path)
        self.durations: dict[str, float] = {}
        self.failed: set[str] = set()
        self.eta = Eta([], self.history)
        self.total = 0
        self.done = 0
        self.current: str | None = None

    def snapshot(self, finished: bool = False) -> dict[str, Any]:
        eta = self.eta.remaining_s()
        return {
            "done": self.done,
            "total": self.total,
            "failed": len(self.failed),
            "current": self.current,
            "elapsed_s": round(time.monotonic() - self.t0, 2),
            "eta_s": 0.0 if finished else (None if eta is None else round(eta, 1)),
            "started_at": self.started_at,
            "finished": finished,
        }

    def write(self, finished: bool = False) -> None:
        write_atomic(self.progress_path, self.snapshot(finished))

    @pytest.hookimpl(trylast=True)
    def pytest_collection_finish(self, session: pytest.Session) -> None:
        ids = [item.nodeid for item in session.items]
        self.total = len(ids)
        self.eta = Eta(ids, self.history)
        self.write()

    def pytest_runtest_logstart(self, nodeid: str) -> None:
        current = nodeid.split("::", 1)[0]
        if current != self.current:  # novo arquivo: aparece ja no inicio dele
            self.current = current
            self.write()

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.durations[report.nodeid] = self.durations.get(report.nodeid, 0.0) + report.duration
        if report.failed:
            self.failed.add(report.nodeid)

    def pytest_runtest_logfinish(self, nodeid: str) -> None:
        self.done += 1
        self.eta.finish(nodeid, self.durations.get(nodeid, 0.0))
        self.write()

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        self.current = None
        self.write(finished=True)
        if self.durations:
            write_atomic(self.durations_path, {**self.history, **self.durations})


def pytest_configure(config: pytest.Config) -> None:
    if config.option.collectonly or hasattr(config, "workerinput"):
        return
    if not config.pluginmanager.has_plugin("draftsage-progress"):
        config.pluginmanager.register(ProgressPlugin(config.rootpath), "draftsage-progress")
