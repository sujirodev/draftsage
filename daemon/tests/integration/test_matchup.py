# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Matchup com o daemon inteiro contra o FakeLcu (spec 05 CA-M08 a CA-M12).

A sessao parte do formato real gravado (`practice_tool_champ_select.jsonl`, que tem
`theirTeam: []`): o time inimigo e montado com as mesmas chaves das linhas de `myTeam`.
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest

from draftsage.builds.lolalytics_matchup import parse_matchup
from draftsage.builds.matchup_cache import MatchupCache
from draftsage.builds.matchup_chain import MatchupChain
from draftsage.builds.matchup_models import MatchupData
from draftsage.builds.models import Position
from draftsage.builds.static_data import StaticData, StaticDataLoader
from draftsage.core.supervisor import Context
from draftsage.matchup.lane_priors import LanePriors
from tests.fake_lcu import scenario
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import (
    ITEM_SETS,
    PHASE,
    SESSION,
    USER_SETS,
    Running,
    running_daemon,
    seed,
    until,
)

pytestmark = pytest.mark.asyncio

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "matchup"
YASUO, MORDE, LEE, AHRI, GAREN = 157, 82, 64, 103, 86
PICK_PAGE = [8008, 9101, 9104, 8299, 8451, 8473, 5005, 5008, 5001]
LANE_META = (FIXTURES / "opgg_mcp/16.24/lane_meta_all.txt").read_text(encoding="utf-8")
TOP_FIXTURE = json.loads(
    (FIXTURES / "lolalytics/yasuo_top_vs_mordekaiser_top.json").read_text(encoding="utf-8")
)


def static_data() -> StaticData:
    files = ("champion-summary", "perkstyles", "summoner-spells", "items")
    raw = {n: json.loads((FIXTURES / f"static/16.24/{n}.json").read_text("utf-8")) for n in files}
    return StaticData.from_raw("16.24", raw)


STATIC = static_data()


def recorded_session() -> dict[str, Any]:
    for it in scenario.load("practice_tool_champ_select.jsonl"):
        if it.get("uri") == SESSION and isinstance(it.get("data"), dict):
            return dict(it["data"])
    raise AssertionError("cenario sem sessao")


BASE = recorded_session()


def ranked_session(
    *,
    enemies: list[tuple[int, int]],
    my_hover: int = YASUO,
    position: str = "top",
    queue: int = 420,
    left_ms: int = 30000,
) -> dict[str, Any]:
    """Sessao real com `theirTeam` preenchido; `enemies` = [(championId, championPickIntent)]."""
    s = copy.deepcopy(BASE)
    s.update({"id": "cs-matchup", "queueId": queue, "isCustomGame": queue == 3140})
    me = s["myTeam"][0]
    me["assignedPosition"] = position
    s["actions"] = [
        [
            {
                **s["actions"][0][0],
                "id": 1,
                "championId": my_hover,
                "isInProgress": True,
                "completed": False,
            }
        ]
    ]
    s["theirTeam"] = [
        {
            **me,
            "assignedPosition": "",
            "cellId": 5 + i,
            "championId": champ,
            "championPickIntent": intent,
            "spell1Id": 0,
            "spell2Id": 0,
            "team": 2,
        }
        for i, (champ, intent) in enumerate(enemies)
    ]
    s["timer"] = {**s["timer"], "adjustedTimeLeftInPhase": left_ms}
    return s


class FixtureMatchup:
    """Fonte 'lolalytics' que responde com o parser real sobre a fixture de yasuo top."""

    name = "lolalytics"
    breaker_name = "lolalytics_matchup"
    fixed_tier: str | None = None

    def __init__(self) -> None:
        self.calls: list[int] = []
        self.gates: dict[int, asyncio.Event] = {}

    async def get_matchup(
        self, champion_id: int, position: Position, vs: int, tier: str, patch: str
    ) -> MatchupData:
        self.calls.append(vs)
        gate = self.gates.get(vs)
        if gate is not None:
            await gate.wait()
        payload = copy.deepcopy(TOP_FIXTURE)
        payload["header"]["wr"] = 40 + vs / 10  # marca o adversario no resumo
        lane = {"utility": "support"}.get(position, position)
        payload["header"]["lane"] = payload["header"]["vsLane"] = lane
        return parse_matchup(
            payload,
            STATIC,
            champion_id=champion_id,
            vs_champion_id=vs,
            position=position,
            tier=tier,
            patch=patch,
        )


class Sources:
    def __init__(self) -> None:
        self.lola = FixtureMatchup()
        self.prior_calls = 0
        # StaticDataLoader so le da copia em disco; a rede (versions.json) responde 404.
        self.offline = httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda r: httpx2.Response(404))
        )

    def chain(self, ctx: Context) -> MatchupChain:
        return MatchupChain(
            [self.lola], MatchupCache(None, ctx.clock, 12), ctx.clock, lambda: ctx.settings
        )

    def priors(self, ctx: Context) -> LanePriors:
        async def caller(name: str, args: dict[str, Any]) -> str:
            self.prior_calls += 1
            return LANE_META

        loader = StaticDataLoader(self.offline, FIXTURES / "static")
        return LanePriors(loader, ctx.clock, lambda: ctx.settings, call_tool=caller)


def count_matchup_patches(d: Running) -> list[dict[str, Any]]:
    published: list[dict[str, Any]] = []
    store = d.core.ctx.state
    original = store.set_slice

    async def spy(name: str, value: Any) -> Any:
        patch = await original(name, value)
        if name == "matchup" and patch is not None:
            published.append(value)
        return patch

    store.set_slice = spy  # type: ignore[method-assign]
    return published


def matchup(d: Running) -> dict[str, Any]:
    return d.core.ctx.state.snapshot.matchup


async def start(d: Running, session: dict[str, Any]) -> None:
    await d.fake.emit(PHASE, "Update", "ChampSelect")
    await d.fake.emit(SESSION, "Update", session)


@asynccontextmanager
async def daemon_with(tmp_path: Path, fake: FakeLcu, src: Sources) -> AsyncIterator[Running]:
    offline = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r: httpx2.Response(404)))
    async with offline:
        loader = StaticDataLoader(offline, FIXTURES / "static")
        async with running_daemon(
            tmp_path, fake, matchup_chain=src.chain, priors=src.priors, static=loader
        ) as d:
            yield d


async def test_matchup_pronto_debounce_e_aplicar(tmp_path: Path) -> None:
    src = Sources()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            published = count_matchup_patches(d)
            enemies = [(MORDE, 0), (LEE, 0), (AHRI, 0), (0, 0), (0, 0)]
            await d.fake.emit(PHASE, "Update", "ChampSelect")
            for i in range(20):  # CA-M08: so o timer muda
                await d.fake.emit(
                    SESSION, "Update", ranked_session(enemies=enemies, left_ms=30000 - i)
                )
                await asyncio.sleep(0.04)
            await until(lambda: matchup(d)["status"] == "ready")
            await asyncio.sleep(0.4)
            assert [p["status"] for p in published] == ["loading", "ready"]
            assert src.lola.calls == [MORDE]

            m = matchup(d)
            assert (m["my_position"], m["position_source"], m["my_champion_id"]) == (
                "top",
                "assigned",
                YASUO,
            )
            assert [o["champion_id"] for o in m["opponents"]] == [MORDE, LEE, AHRI]
            assert m["opponents"][0]["p_lane"] == pytest.approx(0.978, abs=0.005)
            assert m["p_unknown"] == pytest.approx(0.021, abs=0.005)
            assert m["primary_opponent"] == {
                "champion_id": MORDE,
                "p_lane": m["opponents"][0]["p_lane"],
                "pinned": False,
            }
            assert (m["scope"], m["source"], m["patch"]) == ("matchup", "lolalytics", "16.24")
            assert [c["item_id"] for c in m["arsenal"]["core_order"]] == [
                3153,
                6673,
                3031,
                6333,
                3026,
            ]
            assert m["arsenal"]["boots"]["slot"] == 2
            assert {o["id"] for o in m["runes_options"]} == {"lolalytics:pick", "lolalytics:win"}
            assert src.prior_calls == 1
            text = json.dumps(m).lower()
            assert "puuid" not in text and "summonerid" not in text and "gamename" not in text

            # CA-M10: runas pela pagina [draftsage], origem user.
            body = {
                "champion_id": YASUO,
                "vs": MORDE,
                "position": "top",
                "parts": ["runes"],
                "rune_option_id": "lolalytics:pick",
            }
            r = await d.api.post("/v1/matchup/apply", json=body)
            assert r.status_code == 200
            assert r.json() == {
                "results": [{"part": "runes", "status": "applied", "reason": None, "message": None}]
            }
            page = next(w for w in d.writes() if w["uri"] == "/lol-perks/v1/pages")
            assert page["body"]["selectedPerkIds"] == PICK_PAGE
            assert page["body"]["name"] == "[draftsage] Yasuo vs Mord"
            row = await d.core.db.fetchone(  # type: ignore[union-attr]
                "SELECT action, origin FROM audit_log WHERE kind='action.executed'"
            )
            assert row is not None and (row["action"], row["origin"]) == ("runes", "user")

            r = await d.api.post("/v1/matchup/apply", json={**body, "rune_option_id": "nope"})
            assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
            r = await d.api.post("/v1/matchup/apply", json={**body, "rune_option_id": None})
            assert r.status_code == 422

            # CA-M11: item set proprio do confronto, sets do usuario intactos.
            r = await d.api.post(
                "/v1/matchup/apply", json={**body, "parts": ["items"], "rune_option_id": None}
            )
            assert r.status_code == 200 and r.json()["results"][0]["status"] == "applied"
            put = [w for w in d.writes() if w["uri"] == ITEM_SETS][-1]["body"]
            uids = [s["uid"] for s in put["itemSets"]]
            assert uids[: len(USER_SETS)] == [s["uid"] for s in USER_SETS]
            assert "draftsage-157-top-vs-82" in uids
            own = next(s for s in put["itemSets"] if s["uid"] == "draftsage-157-top-vs-82")
            assert own["title"] == "[draftsage] Yasuo vs Mordekaiser"
            labels = [b["type"] for b in own["blocks"]]
            assert labels[0] == "Inicio 49,5%" and labels[1] == "Botas 49,6%"
            assert labels[2].startswith("Ordem: 1) 47,7% 2) 49,5%")
            assert [i["id"] for i in own["blocks"][2]["items"]] == [
                "3153",
                "6673",
                "3031",
                "6333",
                "3026",
            ]

            # GET avulso sai do cache (sem nova chamada).
            r = await d.api.get(
                "/v1/matchup", params={"champion_id": YASUO, "vs": MORDE, "position": "top"}
            )
            assert r.status_code == 200 and r.json()["summary"]["games"] == 1464
            assert src.lola.calls == [MORDE]
            r = await d.api.get(
                "/v1/matchup", params={"champion_id": YASUO, "vs": YASUO, "position": "top"}
            )
            assert r.status_code == 422

            # Fim da champ select: fatia volta a idle.
            await d.fake.emit(SESSION, "Delete", None)
            await until(lambda: matchup(d) == {"status": "idle"})


async def test_ca_m09_troca_de_oponente_durante_a_busca(tmp_path: Path) -> None:
    src = Sources()
    gate = asyncio.Event()
    src.lola.gates[MORDE] = gate
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            await start(d, ranked_session(enemies=[(MORDE, 0)]))
            await until(lambda: matchup(d)["status"] == "loading")
            await d.fake.emit(SESSION, "Update", ranked_session(enemies=[(GAREN, 0), (LEE, 0)]))
            await until(lambda: matchup(d)["status"] == "ready")
            gate.set()
            await asyncio.sleep(0.3)
            m = matchup(d)
            assert m["primary_opponent"]["champion_id"] == GAREN
            assert m["summary"]["win_rate"] == pytest.approx((40 + GAREN / 10) / 100)
            assert src.lola.calls == [MORDE, GAREN]


async def test_ca_m12_orcamento_numa_champ_select_completa(tmp_path: Path) -> None:
    src = Sources()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            await d.fake.emit(PHASE, "Update", "ChampSelect")
            picks = [MORDE, LEE, AHRI, 222, 412]
            hovers = [YASUO, YASUO, 92, 92, YASUO]  # 2 trocas do meu hover
            for n in range(1, 6):
                enemies = [(c, 0) for c in picks[:n]]
                await d.fake.emit(
                    SESSION, "Update", ranked_session(enemies=enemies, my_hover=hovers[n - 1])
                )
                await asyncio.sleep(0.35)
            await until(lambda: matchup(d)["status"] == "ready")
            assert matchup(d)["primary_opponent"]["champion_id"] == MORDE
            assert len(src.lola.calls) <= 6
            assert src.prior_calls == 1


async def test_sem_rota_infere_pin_e_rota_manual(tmp_path: Path) -> None:
    src = Sources()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            # Custom/Practice Tool: assignedPosition vazio. Yasuo joga mais no meio.
            await start(d, ranked_session(enemies=[(MORDE, 0), (AHRI, 0)], position="", queue=3140))
            await until(lambda: matchup(d).get("my_position") == "middle")
            m = matchup(d)
            assert m["position_source"] == "inferred"
            await until(lambda: matchup(d)["status"] == "ready")
            assert matchup(d)["primary_opponent"]["champion_id"] == AHRI

            r = await d.api.post("/v1/matchup/pin", json={"champion_id": None, "position": "top"})
            assert r.status_code == 200
            assert (r.json()["my_position"], r.json()["position_source"]) == ("top", "manual")
            assert r.json()["primary_opponent"]["champion_id"] == MORDE
            assert r.json()["pin"] == {"champion_id": None, "position": "top"}

            r = await d.api.post("/v1/matchup/pin", json={"champion_id": AHRI})
            primary = r.json()["primary_opponent"]
            assert (primary["champion_id"], primary["pinned"]) == (AHRI, True)
            assert r.json()["my_position"] == "top"  # position ausente: mantem a manual
            r = await d.api.post("/v1/matchup/pin", json={"champion_id": LEE})
            assert r.status_code == 422

            r = await d.api.post("/v1/matchup/pin", json={"champion_id": None, "position": None})
            assert r.json()["position_source"] == "inferred"


async def test_incerto_aram_feature_desligada_e_lcu_desconectada(tmp_path: Path) -> None:
    src = Sources()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            await start(d, ranked_session(enemies=[(YASUO, 0), (LEE, 0)], my_hover=MORDE))
            await until(lambda: matchup(d)["status"] == "uncertain")
            assert matchup(d)["p_unknown"] == pytest.approx(0.769, abs=0.005)
            assert src.lola.calls == []

            await d.fake.emit(SESSION, "Update", ranked_session(enemies=[(MORDE, 0)], queue=450))
            await until(lambda: matchup(d)["status"] == "unsupported_queue")

            r = await d.api.put("/v1/features/matchup", json={"enabled": False})
            assert r.status_code == 200
            await d.fake.emit(SESSION, "Update", ranked_session(enemies=[(MORDE, 0)]))
            await until(lambda: matchup(d) == {"status": "idle"})
            body = {"champion_id": YASUO, "vs": MORDE, "position": "top", "parts": ["items"]}
            r = await d.api.post("/v1/matchup/apply", json=body)
            assert r.status_code == 409 and r.json()["error"]["code"] == "feature_disabled"

    async with serve(FakeLcu()) as fake, running_daemon(tmp_path / "off", fake, connect=False) as d:
        r = await d.api.post("/v1/matchup/apply", json=body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "lcu_disconnected"
        r = await d.api.post("/v1/matchup/pin", json={"champion_id": None})
        assert r.status_code == 409


@pytest.mark.parametrize("queue", [3110, 3140])
async def test_rota_manual_vence_assigned_position_de_sala_custom(
    tmp_path: Path, queue: int
) -> None:
    # Sala custom de escolha alternada: a LCU poe a preferencia do lobby em assignedPosition.
    # Fila sem rota atribuida (3110) e custom (3140): a manual vale (AJ-08).
    src = Sources()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            enemies = [(MORDE, 0), (LEE, 0), (AHRI, 0)]
            await start(d, ranked_session(enemies=enemies, position="utility", queue=queue))
            await until(lambda: matchup(d).get("position_source") == "assigned")
            assert matchup(d)["my_position"] == "utility"

            r = await d.api.post("/v1/matchup/pin", json={"champion_id": None, "position": "top"})
            assert (r.json()["my_position"], r.json()["position_source"]) == ("top", "manual")
            assert r.json()["manual_ignored"] is False
            await until(lambda: matchup(d)["status"] == "ready")
            assert matchup(d)["primary_opponent"]["champion_id"] == MORDE

            r = await d.api.post("/v1/matchup/pin", json={"champion_id": None, "position": None})
            assert (r.json()["my_position"], r.json()["position_source"]) == ("utility", "assigned")


async def test_recalculo_lento_nao_publica_sessao_velha(tmp_path: Path) -> None:
    # Recalculo do pin preso nos priors enquanto a sessao muda: o debounce da sessao nova publica
    # primeiro e o recalculo velho nao pode sobrescrever a fatia com os inimigos de antes.
    src = Sources()
    waits: list[asyncio.Event] = []
    free = False

    async def caller(name: str, args: dict[str, Any]) -> str:
        if not free:
            ev = asyncio.Event()
            waits.append(ev)
            await ev.wait()
        return LANE_META

    loader = StaticDataLoader(src.offline, FIXTURES / "static")
    src.priors = lambda ctx: LanePriors(  # type: ignore[method-assign]
        loader, ctx.clock, lambda: ctx.settings, call_tool=caller
    )
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with daemon_with(tmp_path, fake, src) as d:
            await start(d, ranked_session(enemies=[(MORDE, 0)]))
            await until(lambda: len(waits) == 1)
            pin = asyncio.create_task(
                d.api.post("/v1/matchup/pin", json={"champion_id": None, "position": "top"})
            )
            await until(lambda: len(waits) == 2)
            free = True
            await d.fake.emit(SESSION, "Update", ranked_session(enemies=[(MORDE, 0), (LEE, 0)]))
            await until(lambda: LEE in [o["champion_id"] for o in matchup(d).get("opponents", [])])
            waits[1].set()
            r = await pin
            assert r.status_code == 200
            await asyncio.sleep(0.3)
            assert [o["champion_id"] for o in matchup(d)["opponents"]] == [MORDE, LEE]
