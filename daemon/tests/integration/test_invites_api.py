# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Rotas de amigos do aceite de convites (AJ-26): lista da LCU e marcacao por puuid."""

from __future__ import annotations

from pathlib import Path

import pytest

from draftsage.config.settings import read_user_config
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import running_daemon, seed

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(30)]

FRIENDS = [
    {"puuid": "puuid-b", "gameName": "Bruno", "gameTag": "BR1", "availability": "chat"},
    {"puuid": "puuid-a", "gameName": "Ana", "gameTag": "BR1", "availability": "offline"},
]


async def test_lista_amigos_e_marca_por_puuid(tmp_path: Path) -> None:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        fake.set("/lol-chat/v1/friends", FRIENDS)
        async with running_daemon(tmp_path, fake) as d:
            r = await d.api.get("/v1/invites/friends")
            assert r.status_code == 200
            assert [(f["name"], f["auto_accept"]) for f in r.json()] == [
                ("Ana#BR1", False),
                ("Bruno#BR1", False),
            ]
            r = await d.api.put("/v1/invites/friends/puuid-b", json={"auto_accept": True})
            assert r.status_code == 200 and r.json()["friends"] == ["puuid-b"]
            opts = d.core.ctx.settings.features.auto_accept_invites_opts
            assert opts.friends == ["puuid-b"]
            user = read_user_config(d.core.ctx.paths.config)
            assert user["features"]["auto_accept_invites_opts"]["friends"] == ["puuid-b"]
            first = (await d.api.get("/v1/invites/friends")).json()[0]
            assert (first["puuid"], first["auto_accept"], first["availability"]) == (
                "puuid-b",
                True,
                "chat",
            )
            r = await d.api.put("/v1/invites/friends/puuid-b", json={"auto_accept": False})
            assert r.json()["friends"] == []
            # A marcacao nao liga a automacao: ela continua exigindo PUT com aceite de risco.
            feats = {f["id"]: f for f in (await d.api.get("/v1/features")).json()}
            assert feats["auto_accept_invites"]["enabled"] is False
            assert feats["auto_accept_invites"]["risk"] == "automation"
            r = await d.api.put("/v1/features/auto_accept_invites", json={"enabled": True})
            assert r.status_code == 409
