# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Teste ao vivo das fontes de build (rede real, sem LCU): `uv run pytest -m live -k providers`.

Uma chamada por fonte (Ahri meio), respeitando 1 req/s por fonte.
"""

from __future__ import annotations

from pathlib import Path

import httpx2
import pytest

from draftsage.builds.lolalytics import LolalyticsProvider
from draftsage.builds.mobalytics import MobalyticsProvider
from draftsage.builds.opgg_mcp import OpggMcpProvider, mcp_tool_caller
from draftsage.builds.provider import BuildProvider, user_agent
from draftsage.builds.static_data import StaticDataLoader

pytestmark = [pytest.mark.live, pytest.mark.asyncio]


async def test_live_providers_return_valid_builds(tmp_path: Path) -> None:
    headers = {"User-Agent": user_agent("draftsage/<versao> (+uso pessoal)")}
    async with httpx2.AsyncClient(headers=headers, timeout=20) as client:
        static = StaticDataLoader(client, tmp_path / "static")
        patch = (await static.patches())[0]
        providers: list[BuildProvider] = [
            OpggMcpProvider(static, mcp_tool_caller(timeout_s=20)),
            LolalyticsProvider(client, static),
            MobalyticsProvider(client, static),
        ]
        for p in providers:
            b = await p.get_build(103, "middle", "emerald_plus", patch)
            assert b.source == p.name
            assert len(b.runes.perk_ids) == 9
            assert len(b.spells) == 2
            assert b.items.core
            assert b.stats.games > 0
