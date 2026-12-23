# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio

from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context
from draftsage.lcu.discovery import Discovery, ProcInfo
from tests.fake_lcu.app import FakeLcu, serve


@pytest_asyncio.fixture
async def fake_lcu() -> AsyncIterator[FakeLcu]:
    async with serve(FakeLcu()) as fake:
        yield fake


def fake_discovery(league_dir: Path, procs: list[ProcInfo]) -> Discovery:
    """Discovery real lendo o lockfile do FakeLcu, com a lista de processos controlada."""
    return Discovery(
        str(league_dir),
        installs_path=league_dir / "nada.json",
        processes=lambda: procs,
        poll_idle_s=0.05,
        poll_active_s=0.05,
    )


def make_ctx(tmp_path: Path) -> Context:
    return Context(settings=Settings(), paths=Paths(tmp_path / "data"))
