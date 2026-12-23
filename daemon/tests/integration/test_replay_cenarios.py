# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Replay das partidas reais de 2026-12-22 (tests/scenarios/real) com o daemon inteiro.

Cada cenario toca fila -> ready-check -> champ select -> GameStart -> InProgress no FakeLcu,
com pausas longas encurtadas. Os testes basicos cobrem o que ja funciona ao vivo; o que
depende de ajuste pendente fica `xfail(strict=True)` com o id do ajuste (`AJ-nn`, um arquivo
por item em docs/backlog/): quando o ajuste entrar o teste passa a passar e o xfail tem de sair.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest

from draftsage.builds.arena import (
    ArenaChampion,
    ArenaData,
    ArenaTierRow,
    parse_arena_full,
    parse_tierlist_html,
)
from draftsage.builds.lolalytics_matchup import parse_matchup
from draftsage.builds.matchup_cache import MatchupCache
from draftsage.builds.matchup_chain import MatchupChain
from draftsage.builds.matchup_models import MatchupData
from draftsage.builds.models import Position
from draftsage.builds.provider import NoBuildData, ProviderError
from draftsage.builds.static_data import StaticDataLoader
from draftsage.core.supervisor import Context
from draftsage.features.base import Suggestion
from draftsage.matchup.lane_priors import LanePriors
from tests.fake_lcu.app import FakeLcu, serve
from tests.fake_lcu.replay import apply_snapshot, load_dir, replay
from tests.fake_lcu.scenario import SCENARIOS
from tests.integration.harness import PHASE, SESSION, Running, running_daemon, seed, until
from tests.integration.test_matchup import FIXTURES, LANE_META, STATIC, TOP_FIXTURE

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(90)]

REAL = SCENARIOS / "real"
SLUGS = sorted(p.name for p in REAL.iterdir() if (p / "lcu.jsonl").exists())


def _modo(slug: str) -> str:
    exp = json.loads((REAL / slug / "expected.json").read_text(encoding="utf-8"))
    return str(exp.get("modo", "rift"))


# Summoner's Rift (01..03); Arena, ARAM e convite tem testes proprios no fim (AJ-25, AJ-26).
RIFT = [s for s in SLUGS if _modo(s) == "rift"]
ARENA = next(s for s in SLUGS if _modo(s) == "arena")
ARAM = next(s for s in SLUGS if _modo(s) == "aram")
CONVITE = next(s for s in SLUGS if _modo(s) == "lobby")
SPEED = 40
MAX_GAP_MS = 2500
ITEM_SETS_PREFIX = "/lol-item-sets/v1/item-sets/"
# Rotas dos campeoes do pool (maestria) que apareceram nas sugestoes ao vivo e, com o filtro de
# rota (AJ-03), nas sugestoes dos replays.
POOL_LANES: dict[int, set[str]] = {
    75: {"top", "jungle"},  # Nasus
    58: {"top"},  # Renekton
    25: {"utility", "middle"},  # Morgana
    51: {"bottom"},  # Caitlyn
    412: {"utility"},  # Thresh
    53: {"utility"},  # Blitzcrank
    235: {"utility", "bottom"},  # Senna
    222: {"bottom"},  # Jinx
    29: {"bottom", "jungle"},  # Twitch
    15: {"bottom"},  # Sivir
    157: {"middle", "top", "bottom"},  # Yasuo
}


class FakeSource:
    """Fonte de matchup com o parser real da Lolalytics; `fail` imita a falha vista ao vivo."""

    fixed_tier: str | None = None

    def __init__(
        self,
        name: str,
        *,
        fail: bool = False,
        sem_summary: frozenset[tuple[int, int]] = frozenset(),
    ) -> None:
        self.name = name
        self.breaker_name = "lolalytics_matchup" if name == "lolalytics" else name
        self.fail = fail
        self.sem_summary = sem_summary  # (campeao, oponente) cujo payload vem sem `summary`
        self.calls: list[tuple[int, int, str]] = []

    async def get_matchup(
        self, champion_id: int, position: Position, vs: int, tier: str, patch: str
    ) -> MatchupData:
        self.calls.append((champion_id, vs, position))
        if self.fail:
            raise ProviderError("payload invalido (como ao vivo)")
        payload = copy.deepcopy(TOP_FIXTURE)
        lane = {"utility": "support"}.get(position, position)
        payload["header"]["lane"] = payload["header"]["vsLane"] = lane
        if (champion_id, vs) in self.sem_summary:
            del payload["summary"]
        data = parse_matchup(
            payload,
            STATIC,
            champion_id=champion_id,
            vs_champion_id=vs,
            position=position,
            tier=tier,
            patch=patch,
        )
        return data.model_copy(update={"source": self.name})


@dataclass
class Sources:
    lola_fails: bool
    sem_summary: frozenset[tuple[int, int]] = frozenset()
    lola: FakeSource = field(init=False)
    opgg: FakeSource = field(init=False)
    built: MatchupChain | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        self.lola = FakeSource("lolalytics", fail=self.lola_fails, sem_summary=self.sem_summary)
        self.opgg = FakeSource("opgg_mcp")
        self.offline = httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda r: httpx2.Response(404))
        )

    def chain(self, ctx: Context) -> MatchupChain:
        self.built = MatchupChain(
            [self.lola, self.opgg],
            MatchupCache(None, ctx.clock, 12),
            ctx.clock,
            lambda: ctx.settings,
        )
        return self.built

    def priors(self, ctx: Context) -> LanePriors:
        async def caller(name: str, args: dict[str, Any]) -> str:
            return LANE_META

        loader = StaticDataLoader(self.offline, FIXTURES / "static")
        return LanePriors(loader, ctx.clock, lambda: ctx.settings, call_tool=caller)


MODES_FIXTURES = Path(__file__).parents[1] / "fixtures" / "modes" / "lolalytics"


class FixtureArena:
    """Fonte da Arena com as fixtures reais da Lolalytics (tier list e arena-full do Nautilus)."""

    name = "lolalytics"

    def __init__(self) -> None:
        self.calls: list[int] = []

    async def tier_list(self, patch: str) -> list[ArenaTierRow]:
        html = (MODES_FIXTURES / "tierlist_arena_qwik_16.24.html").read_text(encoding="utf-8")
        return parse_tierlist_html(html)

    async def champion(self, champion_id: int, patch: str, tier: str) -> ArenaChampion:
        self.calls.append(champion_id)
        if champion_id != ARENA_LOCK:
            raise NoBuildData(f"fixture sem arena-full de {champion_id}")
        raw = json.loads(
            (MODES_FIXTURES / "arena_full_nautilus_16.24.json").read_text(encoding="utf-8")
        )
        return parse_arena_full(raw, champion_id, patch, tier)


@dataclass
class Obs:
    """O que o daemon publicou durante o replay."""

    expected: dict[str, Any]
    slices: list[tuple[str, Any]] = field(default_factory=list)
    writes: list[dict[str, Any]] = field(default_factory=list)
    build_calls: list[tuple[str | None, int, str | None]] = field(default_factory=list)
    breakers: dict[str, str] = field(default_factory=dict)

    def values(self, name: str) -> list[Any]:
        return [v for s, v in self.slices if s == name]

    def phases(self) -> list[str]:
        out: list[str] = []
        for v in self.values("gameflow"):
            p = (v or {}).get("phase")
            if p and (not out or out[-1] != p):
                out.append(p)
        return out

    def suggestions(self, action_type: str) -> list[dict[str, Any]]:
        return [
            v for v in self.values("suggestions") if (v or {}).get("action_type") == action_type
        ]

    def item_set_uids(self) -> list[str]:
        uids: list[str] = []
        for w in self.writes:
            if w["method"] == "PUT" and w["uri"].startswith(ITEM_SETS_PREFIX):
                uids += [
                    s["uid"] for s in w["body"]["itemSets"] if s["uid"].startswith("draftsage")
                ]
        return uids


Hook = Callable[[Running], Awaitable[None]]


def _index(items: list[dict[str, Any]], pred: Callable[[dict[str, Any]], bool]) -> int:
    return next(i for i, it in enumerate(items) if pred(it))


def _phase(name: str) -> Callable[[dict[str, Any]], bool]:
    return lambda it: it["uri"] == PHASE and it["data"] == name


def expected(slug: str) -> dict[str, Any]:
    return dict(json.loads((REAL / slug / "expected.json").read_text(encoding="utf-8")))


async def run(
    tmp_path: Path,
    slug: str,
    *,
    before: Hook | None = None,
    on_first_session: Hook | None = None,
    after_champ_select: Hook | None = None,
    ranker: Any = None,
    sem_summary: frozenset[tuple[int, int]] = frozenset(),
) -> Obs:
    exp = expected(slug)
    rest, items = load_dir(REAL / slug)
    game_start = _index(items, _phase("GameStart"))
    in_progress = _index(items, _phase("InProgress"))
    final = exp["matchup_final"]  # None fora do Rift (Arena, ARAM)
    lola_fails = final is not None and final["source"] != "lolalytics" and not sem_summary
    src = Sources(lola_fails=lola_fails, sem_summary=sem_summary)
    obs = Obs(exp)
    async with serve(FakeLcu()) as fake, src.offline:
        seed(fake)
        apply_snapshot(fake, rest)
        loader = StaticDataLoader(src.offline, FIXTURES / "static")
        async with running_daemon(
            tmp_path,
            fake,
            matchup_chain=src.chain,
            priors=src.priors,
            static=loader,
            ranker=ranker,
            arena=lambda ctx: ArenaData(FixtureArena(), ctx.clock),
        ) as d:
            store = d.core.ctx.state
            commit = store._commit

            async def spy(changes: dict[str, Any]) -> Any:
                patches = await commit(changes)
                obs.slices += [(p.slice, copy.deepcopy(p.value)) for p in patches]
                return patches

            store._commit = spy  # type: ignore[method-assign]
            builds_get = d.core.builds.get

            async def spy_get(champion_id: int, position: str | None = None, **kw: Any) -> Any:
                phase = d.core.ctx.state.snapshot.gameflow.phase
                obs.build_calls.append((phase, champion_id, position))
                return await builds_get(champion_id, position, **kw)

            d.core.builds.get = spy_get  # type: ignore[method-assign]

            if before is not None:
                await before(d)
            pre = items[:game_start]
            if on_first_session is not None:
                k = _index(pre, lambda it: it["uri"] == SESSION)
                await replay(fake, pre[: k + 1], SPEED, max_gap_ms=MAX_GAP_MS)
                await on_first_session(d)
                pre = pre[k + 1 :]
            await replay(fake, pre, SPEED, max_gap_ms=MAX_GAP_MS)
            if final is not None:
                uid = f"draftsage-{exp['champ_select']['campeao_travado']}-{final['my_position']}"
                with contextlib.suppress(TimeoutError):
                    await until(
                        lambda: (
                            uid in _uids(d)
                            and (d.core.ctx.state.snapshot.matchup or {}).get("status") == "ready"
                        ),
                        within=5,
                    )
            else:
                await asyncio.sleep(1)  # imports do lock, se houver
            obs.writes = d.writes()
            if after_champ_select is not None:
                await after_champ_select(d)
                obs.writes = d.writes()
            await replay(fake, items[game_start : in_progress + 1], 0)
            await until(lambda: d.core.ctx.state.snapshot.gameflow.phase == "InProgress")
            obs.breakers = dict(src.built.health()) if src.built else {}
    return obs


_CACHE: dict[str, Obs] = {}


async def observed(tmp_path: Path, slug: str) -> Obs:
    """Replay sem interferencia, uma vez por cenario (os testes so leem o resultado)."""
    if slug not in _CACHE:
        _CACHE[slug] = await run(tmp_path, slug)
    return _CACHE[slug]


def _xfail(ajuste: str, motivo: str) -> pytest.MarkDecorator:
    return pytest.mark.xfail(strict=True, reason=f"{ajuste}: {motivo}")


# O que ja funciona -------------------------------------------------------------------------


@pytest.mark.parametrize("slug", RIFT)
async def test_cenario_real_fase_champ_select_matchup_e_import(tmp_path: Path, slug: str) -> None:
    obs = await observed(tmp_path, slug)
    exp = obs.expected
    live_phases = exp["fases"][: exp["fases"].index("InProgress") + 1]
    assert obs.phases()[-len(live_phases) :] == live_phases

    cs = [v for v in obs.values("champ_select") if v]
    assert cs, "champ select nao projetada"
    want = exp["champ_select"]
    assert {(v["queue_kind"], v["local_cell_id"]) for v in cs} == {
        (want["queue_kind"], want["local_cell_id"])
    }
    positions: list[str] = []
    for v in cs:
        if v["my_position"] and (not positions or positions[-1] != v["my_position"]):
            positions.append(v["my_position"])
    assert positions == want["posicoes"]
    locked = [v for v in cs if v.get("locked")]
    assert locked and locked[-1]["my_champion_id"] == want["campeao_travado"]

    ready = [v for v in obs.values("matchup") if (v or {}).get("status") == "ready"]
    assert ready, "matchup nunca ficou pronto"
    last = ready[-1]
    final = exp["matchup_final"]
    assert (last["my_position"], last["my_champion_id"], last["source"]) == (
        final["my_position"],
        final["my_champion_id"],
        final["source"],
    )
    assert last["primary_opponent"]["champion_id"] == final["opponent_id"]

    # Import ao lock: runas, feiticos e item set da rota final, como ao vivo.
    live_kinds = {a["kind"] for a in exp["acoes"]}
    assert live_kinds == {"runes", "spells", "item_sets"}
    uris = {(w["method"], w["uri"]) for w in obs.writes}
    assert ("PATCH", "/lol-champ-select/v1/session/my-selection") in uris
    assert any(u.startswith("/lol-perks/v1/") for _, u in uris)
    live_uid = next(a["details"]["uid"] for a in exp["acoes"] if a["kind"] == "item_sets")
    assert obs.item_set_uids()[-1] == live_uid
    assert not any("ready-check" in u for _, u in uris)  # auto-accept desligado por padrao

    picks = [v for v in obs.suggestions("pick") if v.get("items")]
    assert picks, "sem sugestoes de pick"


# Ajustes pendentes -------------------------------------------------------------------------


@pytest.mark.parametrize("slug", RIFT)
async def test_aj02_sugestoes_de_ban_nao_vazias(tmp_path: Path, slug: str) -> None:
    obs = await observed(tmp_path, slug)
    bans = obs.suggestions("ban")
    assert bans and all(v.get("items") for v in bans)
    # Fora dos ja banidos/escolhidos no momento da publicacao, com motivo.
    taken: set[int] = set()
    for name, v in obs.slices:
        if name == "champ_select" and v:
            taken = {
                *(v.get("banned_champion_ids") or []),
                *(v.get("ally_champion_ids") or []),
                *(v.get("enemy_champion_ids") or []),
            }
        elif name == "suggestions" and v and v.get("action_type") == "ban":
            for item in v["items"]:
                assert item["champion_id"] not in taken and item["reason"], item


@pytest.mark.parametrize("slug", RIFT)
async def test_aj03_sugestoes_de_pick_respeitam_a_rota(tmp_path: Path, slug: str) -> None:
    obs = await observed(tmp_path, slug)
    position: str | None = None
    checked = 0
    for name, v in obs.slices:
        if name == "champ_select" and v:
            position = v.get("my_position")
        elif name == "suggestions" and v and v.get("action_type") == "pick" and position:
            for item in v.get("items") or []:
                lanes = POOL_LANES.get(item["champion_id"])
                if lanes is not None:
                    checked += 1
                    assert position in lanes, (item["champion_id"], position)
    assert checked


@_xfail("AJ-07", "preferencias do lobby nao pre-carregam builds durante a fila")
@pytest.mark.parametrize("slug", RIFT[:2])
async def test_aj07_fila_pre_carrega_builds_das_rotas_do_lobby(tmp_path: Path, slug: str) -> None:
    obs = await observed(tmp_path, slug)
    queue = {"Lobby", "Matchmaking", "ReadyCheck"}
    assert any(phase in queue for phase, _, _ in obs.build_calls)


async def test_aj06_troca_de_rota_depois_do_lock_reaplica_build(tmp_path: Path) -> None:
    """Variante do cenario 01: a troca real foi antes do lock; aqui ela vem depois."""
    slug = RIFT[0]

    async def swap_after_lock(d: Running) -> None:
        cs = d.fake.rest[SESSION][1]
        moved = copy.deepcopy(cs)
        me = next(m for m in moved["myTeam"] if m["cellId"] == moved["localPlayerCellId"])
        me["assignedPosition"] = "middle"
        await d.fake.emit(SESSION, "Update", moved)
        await until(
            lambda: (d.core.ctx.state.snapshot.champ_select or {}).get("my_position") == "middle"
        )
        with contextlib.suppress(TimeoutError):
            await until(lambda: "draftsage-412-middle" in _uids(d), within=3)
        after_swap.extend(d.writes()[before_swap:])
        # Mesma rota de novo: idempotente, nada e reaplicado.
        count = len(d.writes())
        await d.fake.emit(SESSION, "Update", copy.deepcopy(moved))
        await asyncio.sleep(0.5)
        repeated.extend(d.writes()[count:])

    async def mark(d: Running) -> None:
        nonlocal before_swap
        before_swap = len(d.writes())
        await swap_after_lock(d)

    before_swap = 0
    after_swap: list[dict[str, Any]] = []
    repeated: list[dict[str, Any]] = []
    obs = await run(tmp_path, slug, after_champ_select=mark)
    assert "draftsage-412-middle" in obs.item_set_uids()
    assert any(w["uri"].startswith("/lol-perks/v1/pages") for w in after_swap), after_swap
    assert repeated == []


def _uids(d: Running) -> list[str]:
    return Obs({}, writes=d.writes()).item_set_uids()


async def test_aj08_rota_atribuida_vence_a_manual_em_ranqueada(tmp_path: Path) -> None:
    slug = RIFT[0]

    async def pick_middle(d: Running) -> None:
        await until(lambda: d.core.ctx.state.snapshot.champ_select is not None)
        r = await d.api.post("/v1/matchup/pin", json={"position": "middle"})
        assert r.status_code == 200

    obs = await run(tmp_path, slug, on_first_session=pick_middle)
    last = [v for v in obs.values("matchup") if v and v.get("status") != "idle"][-1]
    assert (last["my_position"], last["position_source"]) == ("top", "assigned")
    assert last["manual_ignored"] is True


class AlternatingRanker:
    """Imita o que se viu ao vivo: advisor responde num recalculo, cai no ranqueador no seguinte."""

    def __init__(self) -> None:
        self.calls = 0

    async def suggest(
        self,
        champ_select: dict[str, Any],
        action_type: str,
        candidates: Any,
        *,
        limit: int = 3,
    ) -> list[Suggestion]:
        self.calls += 1
        source = "advisor" if self.calls % 2 == 1 else "ranker"
        return [
            Suggestion(champion_id=c, score=1.0 - i / 10, reason="x", source=source)
            for i, c in enumerate(list(candidates)[:limit])
        ]


async def test_aj04_sugestoes_do_advisor_nao_piscam_para_o_ranqueador(tmp_path: Path) -> None:
    obs = await run(tmp_path, RIFT[0], ranker=AlternatingRanker())
    # A rota entra na chave: troca de rota (cenario 01, utility -> top) nao reaproveita a lista.
    seen_advisor: set[tuple[str, str, str | None]] = set()
    after = 0
    position: str | None = None
    for name, v in obs.slices:
        if name == "champ_select" and v:
            position = v.get("my_position")
        if name != "suggestions" or not v or not v.get("items"):
            continue
        key = (v["champ_select_id"], v["action_type"], position)
        has_advisor = any(i["source"] == "advisor" for i in v["items"])
        if key in seen_advisor:
            after += 1
            assert has_advisor or v.get("stale") is True, v
        if has_advisor:
            seen_advisor.add(key)
    assert after, "nenhum recalculo depois de uma resposta do advisor"


ACK = {"enabled": True, "ack_risk": True, "ack_text_version": 1}


async def _liga_auto_accept(d: Running) -> None:
    opts = {"auto_accept_opts": {"min_delay_ms": 300, "max_delay_ms": 500}}
    assert (await d.api.patch("/v1/config", json={"features": opts})).status_code == 200
    assert (await d.api.put("/v1/features/auto_accept", json=ACK)).status_code == 200


async def test_aj10_auto_accept_publica_o_motivo_do_pulo(tmp_path: Path) -> None:
    """Cenario 02: o usuario aceitou antes do atraso; o daemon pula com ready_check_over."""
    obs = await run(tmp_path, RIFT[1], before=_liga_auto_accept)
    assert not any("ready-check/accept" in w["uri"] for w in obs.writes)
    reasons = [((v or {}).get("last") or {}).get("reason") for v in obs.values("auto_accept")]
    assert "ready_check_over" in reasons


async def test_aj11_payload_sem_summary_nao_abre_o_breaker(tmp_path: Path) -> None:
    obs = await run(tmp_path, RIFT[0], sem_summary=frozenset({(412, 157)}))
    last = [v for v in obs.values("matchup") if (v or {}).get("status") == "ready"][-1]
    assert (last["primary_opponent"]["champion_id"], last["source"]) == (157, "opgg_mcp")
    assert obs.breakers["lolalytics_matchup"] == "closed"


# Arena e ARAM (AJ-25), cenarios 04 e 05 -----------------------------------------------------

ARENA_LOCK = 111  # Nautilus
ARAM_LOCK = 25  # Morgana, depois da troca com o aliado (atribuido: Aurelion Sol 136)
SUMMONERS_RIFT = 11
ARAM_MAP = 12
EOG_ARENA = "/lol-end-of-game/v1/gameclient-eog-stats-block"
MY_SELECTION = "/lol-champ-select/v1/session/my-selection"


async def _liga_auto_accept_ja(d: Running) -> None:
    """Sem atraso: o replay comprime o tempo e o aceite gravado chegaria antes do sorteio."""
    opts = {"auto_accept_opts": {"min_delay_ms": 0, "max_delay_ms": 0}}
    assert (await d.api.patch("/v1/config", json={"features": opts})).status_code == 200
    assert (await d.api.put("/v1/features/auto_accept", json=ACK)).status_code == 200


_MODE_CACHE: dict[str, Obs] = {}


async def observed_mode(tmp_path: Path, slug: str) -> Obs:
    """Replay de Arena/ARAM com auto-accept ligado (como ao vivo), uma vez por cenario."""
    if slug not in _MODE_CACHE:
        _MODE_CACHE[slug] = await run(tmp_path, slug, before=_liga_auto_accept_ja)
    return _MODE_CACHE[slug]


def _champ_selects(obs: Obs) -> list[dict[str, Any]]:
    return [v for v in obs.values("champ_select") if v]


def _our_item_sets(obs: Obs) -> list[dict[str, Any]]:
    """Set gravado em cada PUT (o merge poe o novo no fim). Os outros draftsage do documento
    podem ser os que o daemon ao vivo gravou: o cenario 05 toca esses eventos de item set."""
    return [
        w["body"]["itemSets"][-1]
        for w in obs.writes
        if w["method"] == "PUT"
        and w["uri"].startswith(ITEM_SETS_PREFIX)
        and w["body"]["itemSets"][-1]["uid"].startswith("draftsage")
    ]


def _imports(obs: Obs) -> list[tuple[str, str]]:
    return [
        (w["method"], w["uri"])
        for w in obs.writes
        if w["uri"].startswith("/lol-perks/v1/pages")
        or (w["uri"] == MY_SELECTION and w["method"] == "PATCH")
    ]


@pytest.mark.parametrize("slug", [ARENA, ARAM])
async def test_modo_fases_champ_select_e_auto_accept(tmp_path: Path, slug: str) -> None:
    obs = await observed_mode(tmp_path, slug)
    exp = obs.expected
    live_phases = exp["fases"][: exp["fases"].index("InProgress") + 1]
    assert obs.phases()[-len(live_phases) :] == live_phases
    cs = _champ_selects(obs)
    # Arena: a primeira champ select (cell 4, pick -3) terminou sem partida; vale a ultima.
    assert cs[-1]["local_cell_id"] == exp["champ_select"]["local_cell_id"]
    locked = [v for v in cs if v.get("locked")]
    assert locked and locked[-1]["my_champion_id"] == exp["champ_select"]["campeao_travado"]
    accepts = [w for w in obs.writes if w["uri"] == "/lol-matchmaking/v1/ready-check/accept"]
    assert len(accepts) == exp["auto_accept"].get("aceites_daemon", 1)


async def test_arena_eog_traz_augments_dos_18_jogadores() -> None:
    """Formato real (AJ-25): 6 trios, 2 a 5 augments por jogador, sem eog-stats-block comum."""
    _, items = load_dir(REAL / ARENA)
    assert "/lol-end-of-game/v1/eog-stats-block" not in {it["uri"] for it in items}
    eog = next(it["data"] for it in items if it["uri"] == EOG_ARENA and it["data"])
    assert (eog["queueId"], eog["gameMode"]) == (1750, "CHERRY")
    players = eog["statsBlock"]["players"]
    assert len(players) == 18
    assert sorted({p["subteamId"] for p in players}) == [1, 2, 3, 4, 5, 6]
    assert all(2 <= len(p["augmentPlatformIds"]) <= 5 for p in players)
    assert ARENA_LOCK in {p["championId"] for p in players}


async def test_arena_trio_visivel_e_intent_do_parceiro() -> None:
    """Formato real da champ select da Arena: 18 celulas em myTeam, so o trio e VISIBLE."""
    _, items = load_dir(REAL / ARENA)
    sessions = [it["data"] for it in items if it["uri"] == SESSION and it["data"]["myTeam"]]
    last = sessions[-1]
    assert (last["queueId"], len(last["myTeam"]), last["theirTeam"]) == (1750, 18, [])
    trio = [m for m in last["myTeam"] if m["nameVisibilityType"] == "VISIBLE"]
    assert [m["cellId"] for m in trio] == [3, 4, 5] and last["localPlayerCellId"] == 3
    # Parceiro mostra intent antes do lock; -3 aparece como intent e como pick completo.
    intents = {(m["cellId"], m["championPickIntent"]) for s in sessions for m in s["myTeam"]}
    assert (5, 901) in intents and (5, -3) in intents
    assert any(
        a["championId"] == -3 and a["completed"] for s in sessions for g in s["actions"] for a in g
    )


async def test_aj25_arena_sem_rota(tmp_path: Path) -> None:
    obs = await observed_mode(tmp_path, ARENA)
    assert all(v.get("my_position") is None for v in _champ_selects(obs))
    assert all((v or {}).get("my_position") is None for v in obs.values("matchup"))


async def test_aj25_arena_sem_import_de_runas_e_feiticos(tmp_path: Path) -> None:
    obs = await observed_mode(tmp_path, ARENA)
    assert _imports(obs) == []
    assert all(SUMMONERS_RIFT not in s.get("associatedMaps", []) for s in _our_item_sets(obs))
    # Ids <= 0 (o -3 da Arena) sao "sem campeao": nenhuma fonte consultada.
    assert all(champion > 0 for _, champion, _ in obs.build_calls)


async def test_aj25_arena_bans_por_taxa_de_vitoria(tmp_path: Path) -> None:
    obs = await observed_mode(tmp_path, ARENA)
    bans = obs.suggestions("ban")
    assert bans and all(v.get("items") for v in bans)


async def test_aj25_aram_sem_rota(tmp_path: Path) -> None:
    obs = await observed_mode(tmp_path, ARAM)
    assert all(v.get("my_position") is None for v in _champ_selects(obs))
    assert all((v or {}).get("my_position") is None for v in obs.values("matchup"))


async def test_aj25_aram_build_de_aram_no_mapa_12(tmp_path: Path) -> None:
    obs = await observed_mode(tmp_path, ARAM)
    ours = [s for s in _our_item_sets(obs) if s["uid"].startswith(f"draftsage-{ARAM_LOCK}")]
    assert ours and all(s["associatedMaps"] == [ARAM_MAP] for s in ours)
    # Teleporte (12) nao existe no ARAM.
    spells = [w["body"] for w in obs.writes if w["uri"] == MY_SELECTION and "spell2Id" in w["body"]]
    assert spells and all(12 not in (b["spell1Id"], b["spell2Id"]) for b in spells)


# Convite de amigo (AJ-26), cenario 06 -------------------------------------------------------

INVITES = "/lol-lobby/v2/received-invitations"


def _convite() -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    """Itens ate o convite pendente com o usuario sozinho no proprio lobby (antes do aceite)."""
    rest, items = load_dir(REAL / CONVITE)
    first_empty = _index(items, lambda it: it["uri"] == INVITES and it["data"] == [])
    pending = next(it["data"][0] for it in items if it["uri"] == INVITES and it["data"])
    return rest, items[:first_empty], pending


async def _toca_convite(tmp_path: Path, before: Hook | None = None) -> list[dict[str, Any]]:
    rest, items, _ = _convite()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        apply_snapshot(fake, rest)
        async with running_daemon(tmp_path, fake) as d:
            if before is not None:
                await before(d)
            await replay(fake, items, SPEED, max_gap_ms=MAX_GAP_MS)
            await until(lambda: d.core.ctx.state.snapshot.gameflow.phase == "Lobby")
            await asyncio.sleep(6)  # janela do atraso humanizado (1,5 a 4,5 s)
            return d.writes()


async def test_convite_formato_real_e_nada_acontece_sem_a_funcao(tmp_path: Path) -> None:
    _, items, pending = _convite()
    assert pending["invitationType"] == "party" and pending["state"] == "Pending"
    assert pending["canAcceptInvitation"] is True and pending["isSelfInvite"] is False
    assert pending["gameConfig"] == {
        "gameMode": "KIWI",
        "inviteGameType": "KIWI",
        "mapId": 12,
        "queueId": 2400,
    }
    # Chega no PreEndOfGame da Arena; o client cria o lobby proprio (sozinho) logo depois.
    assert [it["data"] for it in items if it["uri"] == PHASE] == ["Lobby"]
    writes = await _toca_convite(tmp_path)
    assert not any(w["uri"].startswith(INVITES) for w in writes)


async def _liga_convites(d: Running) -> None:
    _, _, pending = _convite()
    opts = {"auto_accept_invites_opts": {"friends": [pending["fromPuuid"]]}}
    assert (await d.api.patch("/v1/config", json={"features": opts})).status_code == 200
    assert (await d.api.put("/v1/features/auto_accept_invites", json=ACK)).status_code == 200


async def test_aj26_aceita_convite_de_amigo_marcado(tmp_path: Path) -> None:
    _, _, pending = _convite()
    writes = await _toca_convite(tmp_path, before=_liga_convites)
    prefix = f"{INVITES}/{pending['invitationId']}/"
    assert len([w for w in writes if w["method"] == "POST" and w["uri"].startswith(prefix)]) == 1
