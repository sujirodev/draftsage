# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest
from aiolimiter import AsyncLimiter
from mcp.server.mcpserver import MCPServer
from pydantic import ValidationError

from draftsage.builds import lolalytics, mobalytics
from draftsage.builds.lolalytics import LolalyticsProvider
from draftsage.builds.mobalytics import MobalyticsProvider
from draftsage.builds.opgg_mcp import (
    FIELDS,
    TOOL,
    OpggMcpProvider,
    mcp_tool_caller,
    parse_compact,
)
from draftsage.builds.provider import NoBuildData, ProviderError
from draftsage.builds.static_data import StaticDataLoader
from tests.contract.conftest import FIXTURES, PATCH, FakeWeb

OPGG_TEXT = (FIXTURES / "providers/opgg_mcp/16.24/ahri_middle.txt").read_text(encoding="utf-8")
AHRI_PERKS = [8112, 8139, 8140, 8106, 8226, 8210, 5005, 5008, 5001]


# --- OP.GG MCP ------------------------------------------------------------------------------


def test_parse_compact_positional_classes() -> None:
    text = 'class A: x,y\nclass B: z\n\nA([1,-2.5e1],B("q\\"r"))'
    assert parse_compact(text) == {"x": [1, -25.0], "y": {"z": 'q"r'}}
    assert parse_compact('{"a": 1}') == {"a": 1}
    assert parse_compact("class A: v\n\nA(null)") == {"v": None}


@pytest.mark.parametrize(
    "bad",
    ["class A: x,y\n\nA(1)", "class A: x\n\nA(1", "class A: x\n\nA(1) 2", "class A: x\n\nA(1;)"],
)
def test_parse_compact_rejects_malformed(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_compact(bad)


def test_parse_compact_fixture() -> None:
    raw = parse_compact(OPGG_TEXT)
    assert raw["champion"] == "AHRI"
    assert raw["data"]["runes"]["primary_page_id"] == 8100


def fake_caller(text: str, calls: list[dict[str, Any]] | None = None) -> Any:
    async def call(name: str, args: dict[str, Any]) -> str:
        if calls is not None:
            calls.append({"name": name, **args})
        return text

    return call


@pytest.mark.asyncio
async def test_opgg_builds_model(loader: StaticDataLoader) -> None:
    calls: list[dict[str, Any]] = []
    p = OpggMcpProvider(loader, fake_caller(OPGG_TEXT, calls))
    b = await p.get_build(103, "middle", "emerald_plus", PATCH)
    assert calls[0]["name"] == TOOL
    assert calls[0]["champion"] == "AHRI"
    assert calls[0]["position"] == "mid"
    assert calls[0]["desired_output_fields"] == FIELDS
    assert b.source == "opgg_mcp"
    assert b.runes.primary_style_id == 8100
    assert b.runes.sub_style_id == 8200
    assert b.runes.perk_ids == [8112, 8139, 8140, 8106, 8210, 8226, 5005, 5008, 5001]
    assert b.spells == [4, 14]
    assert b.items.start == [1056, 2003, 2003]
    assert b.items.core == [3118, 4645, 3157, 3020]
    assert b.items.situational == [3089, 3041]
    assert b.skill_order[:3] == ["W", "Q", "E"]
    assert b.stats.games == 242659
    assert b.stats.win_rate == pytest.approx(0.51)


@pytest.mark.asyncio
async def test_opgg_position_mismatch_is_no_data(loader: StaticDataLoader) -> None:
    p = OpggMcpProvider(loader, fake_caller(OPGG_TEXT.replace('"MID"', '"TOP"')))
    with pytest.raises(NoBuildData):
        await p.get_build(103, "middle", "emerald_plus", PATCH)


@pytest.mark.asyncio
async def test_opgg_changed_shape_fails_validation(loader: StaticDataLoader) -> None:
    text = 'class R: champion,position\n\nR("AHRI","MID")'
    with pytest.raises(ValidationError):
        await OpggMcpProvider(loader, fake_caller(text)).get_build(
            103, "middle", "emerald_plus", PATCH
        )
    with pytest.raises(ProviderError):
        await OpggMcpProvider(loader, fake_caller("<html>")).get_build(
            103, "middle", "emerald_plus", PATCH
        )


def fake_opgg_server() -> MCPServer:
    server = MCPServer("fake-opgg")

    @server.tool(name=TOOL)
    async def analysis(
        game_mode: str,
        champion: str,
        position: str,
        desired_output_fields: list[str],
        tier: str = "",
        lang: str = "en_US",
        client_app: str = "",
    ) -> str:
        if champion != "AHRI":
            raise ValueError("Unknown champion provided.")
        return OPGG_TEXT

    return server


@pytest.mark.asyncio
async def test_mcp_tool_caller_in_process(loader: StaticDataLoader) -> None:
    call = mcp_tool_caller(fake_opgg_server(), timeout_s=5)
    p = OpggMcpProvider(loader, call)
    b = await p.get_build(103, "middle", "emerald_plus", PATCH)
    assert b.runes.perk_ids[0] == 8112
    with pytest.raises(ProviderError):
        await call(
            TOOL,
            {
                "game_mode": "ranked",
                "champion": "X",
                "position": "mid",
                "desired_output_fields": ["champion"],
            },
        )


# --- Lolalytics -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lolalytics_builds_model(
    client: httpx2.AsyncClient, loader: StaticDataLoader, web: FakeWeb
) -> None:
    b = await LolalyticsProvider(client, loader).get_build(103, "middle", "emerald_plus", PATCH)
    req = next(r for r in web.requests if r.url.host == "a1.lolalytics.com")
    assert req.url.params["c"] == "ahri"
    assert req.url.params["tier"] == "emerald_plus"
    assert b.source == "lolalytics"
    assert (b.runes.primary_style_id, b.runes.sub_style_id) == (8100, 8200)
    assert b.runes.perk_ids == AHRI_PERKS
    assert b.spells == [4, 14]
    assert b.items.start == [1056, 2003, 2003]
    assert b.items.core == [3118, 3020, 4645]
    assert b.skill_order[:6] == ["W", "Q", "E", "Q", "Q", "R"]
    assert len(b.skill_order) == 15
    assert b.stats.games == 268897
    assert 0 < b.stats.win_rate < 1


@pytest.mark.asyncio
async def test_lolalytics_errors(
    client: httpx2.AsyncClient, loader: StaticDataLoader, web: FakeWeb
) -> None:
    p = LolalyticsProvider(client, loader, AsyncLimiter(1000, 1))
    web.overrides[lolalytics.URL] = lambda r: httpx2.Response(200, text="invalid end point")
    with pytest.raises(ProviderError):
        await p.get_build(103, "middle", "emerald_plus", PATCH)
    web.overrides[lolalytics.URL] = lambda r: httpx2.Response(500)
    with pytest.raises(ProviderError):
        await p.get_build(103, "middle", "emerald_plus", PATCH)
    data = json.loads(fixture_text("providers/lolalytics/16.24/ahri_middle.json"))
    data["header"]["lane"] = "top"
    web.overrides[lolalytics.URL] = lambda r: httpx2.Response(200, json=data)
    with pytest.raises(NoBuildData):
        await p.get_build(103, "middle", "emerald_plus", PATCH)
    del data["summary"]
    with pytest.raises(ValidationError):
        await p.get_build(103, "top", "emerald_plus", PATCH)


def fixture_text(rel: str) -> str:
    return (FIXTURES / rel).read_text(encoding="utf-8")


# --- Mobalytics -----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mobalytics_builds_model(
    client: httpx2.AsyncClient, loader: StaticDataLoader, web: FakeWeb
) -> None:
    b = await MobalyticsProvider(client, loader).get_build(103, "middle", "emerald_plus", PATCH)
    req = next(r for r in web.requests if r.url.host == "mobalytics.gg")
    body = json.loads(req.content)
    assert body["variables"] == {
        "slug": "ahri",
        "role": "MID",
        "patch": PATCH,
        "rank": "EmeraldPlus",
    }
    assert b.source == "mobalytics"
    assert (b.runes.primary_style_id, b.runes.sub_style_id) == (8100, 8200)
    assert b.runes.perk_ids == AHRI_PERKS
    assert b.spells == [4, 14]
    assert b.items.core == [3118, 3020, 4645]
    assert 3157 in b.items.situational
    assert len(b.skill_order) == 18
    assert b.stats.pick_rate is None
    assert b.stats.games > 0


@pytest.mark.asyncio
async def test_mobalytics_errors(
    client: httpx2.AsyncClient, loader: StaticDataLoader, web: FakeWeb
) -> None:
    p = MobalyticsProvider(client, loader, AsyncLimiter(1000, 1))
    with pytest.raises(NoBuildData):  # sem fixture para top: champion null
        await p.get_build(103, "top", "emerald_plus", PATCH)
    data = json.loads(fixture_text("providers/mobalytics/16.24/ahri_middle.json"))
    data["data"]["lol"]["champion"]["activeFilters"]["patch"] = "16.23"
    web.overrides[mobalytics.URL] = lambda r: httpx2.Response(200, json=data)
    with pytest.raises(NoBuildData):
        await p.get_build(103, "middle", "emerald_plus", PATCH)
    web.overrides[mobalytics.URL] = lambda r: httpx2.Response(
        200, json={"errors": [{"message": "x"}], "data": None}
    )
    with pytest.raises(ProviderError):
        await p.get_build(103, "middle", "emerald_plus", PATCH)
    data["data"]["lol"]["champion"]["build"]["skillOrder"] = [9]
    data["data"]["lol"]["champion"]["activeFilters"]["patch"] = PATCH
    web.overrides[mobalytics.URL] = lambda r: httpx2.Response(200, json=data)
    with pytest.raises(ProviderError):
        await p.get_build(103, "middle", "emerald_plus", PATCH)
