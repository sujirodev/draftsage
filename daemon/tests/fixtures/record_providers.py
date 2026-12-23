# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Grava as fixtures de providers e dados estaticos (uso manual, faz rede).

    uv run python tests/fixtures/record_providers.py 16.24

Respostas cruas, reduzidas ao que os adaptadores leem (sem nomes de jogadores).
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import httpx2

from draftsage import __version__
from draftsage.builds import lolalytics, mobalytics, opgg_mcp, static_data

HERE = Path(__file__).resolve().parent
UA = f"draftsage/{__version__} (+uso pessoal)"
CHAMPS = {103, 62, 20}  # Ahri, Wukong, Nunu


def dump(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


async def main(patch: str) -> None:
    async with httpx2.AsyncClient(headers={"User-Agent": UA}, timeout=20) as c:
        st = HERE / "static" / patch
        r = await c.get(static_data.DDRAGON_VERSIONS_URL)
        dump(HERE / "static" / "versions.json", r.json()[:5])
        raw: dict[str, Any] = {}
        for name in static_data.FILES:
            r = await c.get(static_data.CDRAGON_URL.format(patch=patch, name=name))
            r.raise_for_status()
            raw[name] = r.json()
        dump(
            st / "champion-summary.json",
            [
                {k: ch[k] for k in ("id", "name", "alias")}
                for ch in raw["champion-summary"]
                if ch["id"] in CHAMPS or ch["id"] == -1
            ],
        )
        dump(
            st / "perkstyles.json",
            {
                "styles": [
                    {
                        "id": s["id"],
                        "name": s["name"],
                        "slots": [{"type": x["type"], "perks": x["perks"]} for x in s["slots"]],
                    }
                    for s in raw["perkstyles"]["styles"]
                ]
            },
        )
        dump(
            st / "summoner-spells.json",
            [{"id": s["id"], "name": s["name"]} for s in raw["summoner-spells"]],
        )
        dump(st / "items.json", [{"id": i["id"], "name": i["name"]} for i in raw["items"]][:40])

        prov = HERE / "providers"
        r = await c.get(
            lolalytics.URL,
            params={
                "ep": "build-full",
                "v": "1",
                "patch": patch,
                "c": "ahri",
                "lane": "middle",
                "tier": "emerald_plus",
                "queue": "ranked",
                "region": "all",
            },
        )
        full = r.json()
        dump(
            prov / "lolalytics" / patch / "ahri_middle.json",
            {k: full[k] for k in ("header", "summary", "n", "response")},
        )
        await asyncio.sleep(1)
        r = await c.post(
            mobalytics.URL,
            json={
                "query": mobalytics.QUERY,
                "variables": {"slug": "ahri", "role": "MID", "patch": patch, "rank": "EmeraldPlus"},
            },
        )
        dump(prov / "mobalytics" / patch / "ahri_middle.json", r.json())

    call = opgg_mcp.mcp_tool_caller(timeout_s=30)
    text = await call(
        opgg_mcp.TOOL,
        {
            "game_mode": "ranked",
            "champion": "AHRI",
            "position": "mid",
            "tier": "emerald_plus",
            "lang": "en_US",
            "desired_output_fields": opgg_mcp.FIELDS,
            "client_app": f"draftsage/{__version__}",
        },
    )
    out = prov / "opgg_mcp" / patch / "ahri_middle.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "16.24"))
