# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from pathlib import Path

import httpx2
import pytest
from pydantic import ValidationError

from draftsage.builds.provider import ProviderError
from draftsage.builds.static_data import Champion, StaticDataLoader, short_patch
from tests.contract.conftest import PATCH, FakeWeb


def test_short_patch() -> None:
    assert short_patch("16.24.1") == "16.24"
    assert short_patch("16.3.2") == "16.3"


@pytest.mark.parametrize(
    ("name", "alias", "slug", "opgg"),
    [
        ("Ahri", "Ahri", "ahri", "AHRI"),
        ("Wukong", "MonkeyKing", "wukong", "MONKEY_KING"),
        ("Nunu & Willump", "Nunu", "nunu", "NUNU"),
        ("Kai'Sa", "Kaisa", "kaisa", "KAISA"),
        ("Dr. Mundo", "DrMundo", "drmundo", "DR_MUNDO"),
        ("Renata Glasc", "Renata", "renataglasc", "RENATA"),
    ],
)
def test_champion_names(name: str, alias: str, slug: str, opgg: str) -> None:
    c = Champion(1, name, alias)
    assert c.slug == slug
    assert c.opgg_name == opgg


@pytest.mark.asyncio
async def test_load_maps_ids_and_caches_on_disk(
    loader: StaticDataLoader, web: FakeWeb, client: httpx2.AsyncClient, tmp_path: Path
) -> None:
    data = await loader.load(PATCH)
    assert data.champion(103).name == "Ahri"
    assert -1 not in data.champions
    assert data.rune_styles([8112, 8139, 8140, 8106, 8226, 8210, 5005, 5008, 5001]) == (8100, 8200)
    assert {5005, 5008, 5001} <= data.stat_mod_ids
    assert data.spells[4] == "Flash"
    assert data.items
    assert web.hits("raw.communitydragon.org") == 4
    assert (tmp_path / "static" / PATCH / "perkstyles.json").exists()

    again = await loader.load(PATCH)
    assert again is data
    fresh = StaticDataLoader(client, tmp_path / "static")
    await fresh.load(PATCH)
    assert web.hits("raw.communitydragon.org") == 4  # veio do disco


@pytest.mark.asyncio
async def test_unknown_champion_and_runes(loader: StaticDataLoader) -> None:
    data = await loader.load(PATCH)
    with pytest.raises(ProviderError):
        data.champion(99999)
    with pytest.raises(ProviderError):
        data.rune_styles([1, 2, 3, 4, 5, 6, 7, 8, 9])


@pytest.mark.asyncio
async def test_missing_patch_raises(loader: StaticDataLoader) -> None:
    with pytest.raises(ProviderError):
        await loader.load("1.1")


@pytest.mark.asyncio
async def test_invalid_payload_is_not_cached(
    loader: StaticDataLoader, web: FakeWeb, tmp_path: Path
) -> None:
    web.overrides[
        "https://raw.communitydragon.org/16.24/plugins/rcp-be-lol-game-data/global/"
        "default/v1/perkstyles.json"
    ] = lambda r: httpx2.Response(200, json={"x": 1})
    with pytest.raises(ValidationError):
        await loader.load(PATCH)
    assert not (tmp_path / "static" / PATCH).exists()


@pytest.mark.asyncio
async def test_patches_online_then_offline(loader: StaticDataLoader, web: FakeWeb) -> None:
    assert (await loader.patches())[:2] == ["16.24", "16.23"]
    web.overrides["https://ddragon"] = lambda r: httpx2.Response(503)
    assert (await loader.patches())[0] == "16.24"  # copia em disco


@pytest.mark.asyncio
async def test_patches_offline_without_copy(loader: StaticDataLoader, web: FakeWeb) -> None:
    web.overrides["https://ddragon"] = lambda r: httpx2.Response(503)
    with pytest.raises(ProviderError):
        await loader.patches()
