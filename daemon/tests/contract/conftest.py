# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx2
import pytest
import pytest_asyncio

from draftsage.builds import lolalytics, mobalytics
from draftsage.builds.static_data import StaticDataLoader

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PATCH = "16.24"

Handler = Callable[[httpx2.Request], httpx2.Response]


def fixture_bytes(rel: str) -> bytes:
    return (FIXTURES / rel).read_bytes()


class FakeWeb:
    """Responde DDragon, CommunityDragon, Lolalytics e Mobalytics com as fixtures gravadas."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.overrides: dict[str, Handler] = {}

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        url = request.url
        for prefix, handler in self.overrides.items():
            if str(url).startswith(prefix):
                return handler(request)
        if url.host == "ddragon.leagueoflegends.com":
            return httpx2.Response(200, content=fixture_bytes("static/versions.json"))
        if url.host == "raw.communitydragon.org":
            patch = url.path.split("/")[1]
            f = FIXTURES / "static" / patch / url.path.rsplit("/", 1)[1]
            if not f.exists():
                return httpx2.Response(404)
            return httpx2.Response(200, content=f.read_bytes())
        if str(url).startswith(lolalytics.URL):
            p = url.params
            f = FIXTURES / "providers/lolalytics" / p["patch"] / f"{p['c']}_{p['lane']}.json"
            if p["ep"] != "build-full" or not f.exists():
                return httpx2.Response(200, text="invalid end point")
            return httpx2.Response(200, content=f.read_bytes())
        if str(url).startswith(mobalytics.URL):
            body = json.loads(request.content)
            v = body["variables"]
            role = {"MID": "middle"}.get(v["role"], v["role"].lower())
            f = FIXTURES / "providers/mobalytics" / v["patch"] / f"{v['slug']}_{role}.json"
            if not f.exists():
                return httpx2.Response(200, json={"data": {"lol": {"champion": None}}})
            return httpx2.Response(200, content=f.read_bytes())
        return httpx2.Response(404)

    def hits(self, host: str) -> int:
        return sum(1 for r in self.requests if r.url.host == host)


@pytest.fixture
def web() -> FakeWeb:
    return FakeWeb()


@pytest_asyncio.fixture
async def client(web: FakeWeb) -> AsyncIterator[httpx2.AsyncClient]:
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(web)) as c:
        yield c


@pytest.fixture
def loader(client: httpx2.AsyncClient, tmp_path: Path) -> StaticDataLoader:
    return StaticDataLoader(client, tmp_path / "static")
