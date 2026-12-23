# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Rotas /v1/plugins: lista, toggles, aceite para automacao e troca de pasta (spec 06)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fake_lcu.app import FakeLcu
from tests.integration.harness import running_daemon

pytestmark = pytest.mark.asyncio


def write(path: Path, text: str = "export {}") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


async def test_lista_e_toggles(tmp_path: Path) -> None:
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        root = d.core.ctx.paths.root
        write(root / "plugins" / "tema" / "index.js", "/** @name Tema */\nimport './t.css'")
        write(
            root / "plugins" / "auto-accept.js",
            "fetch('/lol-matchmaking/v1/ready-check/accept', {method: 'POST'})",
        )
        write(root / "plugins" / "draftsage" / "index.js")

        assert (await d.api.get("/v1/plugins", headers={"Authorization": ""})).status_code == 401

        r = await d.api.get("/v1/plugins")
        assert r.status_code == 200
        body = r.json()
        assert body["source"] == "draftsage"
        ids = [p["id"] for p in body["plugins"]]
        assert ids == ["auto-accept.js", "tema/index.js"]
        assert not any(p["enabled"] for p in body["plugins"])
        auto = body["plugins"][0]
        assert auto["automation"] == ["aceita partida"]

        r = await d.api.put("/v1/plugins/tema%2Findex.js", json={"enabled": True})
        assert r.status_code == 200
        assert r.json()["enabled"] is True
        assert r.json()["name"] == "Tema"
        saved = json.loads((root / "plugins.json").read_text(encoding="utf-8"))
        assert saved["enabled"] == ["tema/index.js"]

        r = await d.api.put("/v1/plugins/auto-accept.js", json={"enabled": True})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "risk_ack_required"
        r = await d.api.put("/v1/plugins/auto-accept.js", json={"enabled": True, "ack_risk": True})
        assert r.status_code == 200

        r = await d.api.put("/v1/plugins/draftsage/index.js", json={"enabled": True})
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "not_found"

        listing = (await d.api.get("/v1/plugins")).json()
        assert listing["restart_required"] is True
        assert [p["id"] for p in listing["plugins"] if p["enabled"]] == [
            "auto-accept.js",
            "tema/index.js",
        ]


async def test_troca_de_pasta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    write(tmp_path / "local" / "PenguLoader" / "plugins" / "x" / "index.js")
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        r = await d.api.patch("/v1/plugins", json={"source": "pengu"})
        assert r.status_code == 200
        body = r.json()
        assert body["source"] == "pengu"
        assert body["plugins_dir"] == str(tmp_path / "local" / "PenguLoader" / "plugins")
        assert [p["id"] for p in body["plugins"]] == ["x/index.js"]
        r = await d.api.patch("/v1/plugins", json={"source": "outra"})
        assert r.status_code == 422
