# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Modo replay (AJ-05): FakeLcu tocando um cenario gravado, com controle de dev.

`draftsage run --replay <pasta>` sobe o FakeLcu nesta mesma instancia e liga o conector a ele
por `ReplayWatch` (nada de lockfile nem processo: a LCU real nunca e procurada). O
`ReplayPlayer` toca o cenario como servico do supervisor, publica a fatia `replay` do estado
(cenario, posicao, velocidade) e aceita pausar, continuar, pular para t e reiniciar. Escritas
do daemon ficam no FakeLcu e num arquivo JSONL.

Cenario em pasta (`tests/scenarios/real/<nn>-<slug>/`): `snapshot.json` vira o estado REST
inicial e `lcu.jsonl` (ou `.jsonl.gz`) e tocado. Tambem aceita um `.jsonl(.gz)` solto.
"""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import json
import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import structlog
from pydantic import SecretStr

from draftsage.config.settings import Paths
from draftsage.core.supervisor import Context
from draftsage.dev.fake_lcu import FakeLcu, serve
from draftsage.lcu.discovery import ClientInfo, ClientState
from draftsage.lcu.wamp import DEFAULT_TOPICS

log = structlog.stdlib.get_logger(__name__)

PHASE = "/lol-gameflow/v1/gameflow-phase"
# Estado REST minimo antes do snapshot do cenario (o conector le isto ao conectar).
BASE_REST: dict[str, Any] = {
    PHASE: "None",
    "/lol-summoner/v1/current-summoner": {"summonerId": 1},
    "/riotclient/region-locale": {"region": "BR", "locale": "pt_BR"},
    "/lol-patch/v1/game-version": "16.24.1+branch",
}
TICK_S = 1.0
# Ultimo topico que o conector assina: com ele assinado, nenhum evento tocado se perde.
LAST_TOPIC = DEFAULT_TOPICS[-1]
Status = Literal["waiting", "playing", "paused", "finished"]


def read_recording(path: Path) -> Iterator[dict[str, Any]]:
    """Linhas JSONL; aceita `.jsonl.gz`."""
    with (
        gzip.open(path, "rt", encoding="utf-8")
        if path.suffix == ".gz"
        else path.open(encoding="utf-8") as f
    ):
        for line in f:
            if line.strip():
                yield json.loads(line)


def load_dir(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Cenario em pasta: (estado REST inicial, eventos)."""
    snap = json.loads((path / "snapshot.json").read_text(encoding="utf-8"))
    lcu = path / "lcu.jsonl"
    items = list(read_recording(lcu if lcu.exists() else path / "lcu.jsonl.gz"))
    return dict(snap.get("rest") or {}), items


def load_any(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Pasta de cenario ou arquivo `.jsonl(.gz)` solto (sem snapshot)."""
    return load_dir(path) if path.is_dir() else ({}, list(read_recording(path)))


def apply_snapshot(fake: FakeLcu, rest: dict[str, Any]) -> None:
    for uri, body in rest.items():
        fake.set(uri, body)


def normalize(item: dict[str, Any]) -> dict[str, Any]:
    """Aceita linha de gravacao bruta ou de cenario."""
    if "t_ms" in item:
        return {
            "t": int(item["t_ms"]),
            "kind": "wamp" if item.get("kind") == "event" else str(item.get("kind")),
            "uri": item.get("uri"),
            "eventType": item.get("eventType", "Update"),
            "data": item.get("data"),
        }
    return item


async def apply_item(fake: FakeLcu, it: dict[str, Any], muted: set[str] | frozenset[str]) -> bool:
    """Aplica um item no FakeLcu; True se mandou evento WAMP."""
    if it["kind"] == "rest":
        fake.set(it["uri"], it.get("body"), it.get("status", 200))
    elif it["kind"] == "wamp" and it["uri"] in muted:
        if it.get("eventType") == "Delete":
            fake.delete(it["uri"])
        else:
            fake.set(it["uri"], it.get("data"))
    elif it["kind"] == "wamp":
        await fake.emit(it["uri"], it.get("eventType", "Update"), it.get("data"))
        return True
    return False


async def replay(
    fake: FakeLcu,
    items: Iterable[dict[str, Any]],
    speed: float = 1.0,
    *,
    mute: Iterable[str] = (),
    max_gap_ms: int | None = None,
) -> int:
    """Toca no FakeLcu. speed=1 tempo real, 10 = dez vezes mais rapido, 0 = sem esperar.

    `mute`: URIs que so atualizam o REST, sem evento WAMP (evento perdido no caminho).
    `max_gap_ms`: encurta pausas longas (fila, partida) para no maximo esse intervalo.
    """
    muted = set(mute)
    loop = asyncio.get_running_loop()
    start = loop.time()
    prev: int | None = None
    elapsed = 0
    n = 0
    for raw in items:
        it = normalize(raw)
        if prev is not None:
            gap = it["t"] - prev
            elapsed += gap if max_gap_ms is None else min(gap, max_gap_ms)
        prev = it["t"]
        if speed > 0:
            due = start + elapsed / 1000 / speed
            await asyncio.sleep(max(0.0, due - loop.time()))
        n += await apply_item(fake, it, muted)
        await asyncio.sleep(0)
    return n


class ReplayWatch:
    """ClientWatch que aponta o conector para o FakeLcu (substitui a Discovery)."""

    def __init__(self, fake: FakeLcu) -> None:
        self.fake = fake

    async def wait_up(self) -> ClientInfo:
        return ClientInfo(
            install_dir=Path("."),
            pid=os.getpid(),
            port=self.fake.port,
            password=SecretStr(self.fake.password),
            protocol="http",
            source="lockfile",
        )

    async def wait_down(self) -> None:
        await asyncio.Event().wait()

    def state(self) -> ClientState:
        return "lcux"


@dataclass(frozen=True)
class _Item:
    t: int  # ms do cenario
    c: float  # ms na linha do tempo tocada (pausas longas encurtadas)
    raw: dict[str, Any]


class ReplayPlayer:
    """Toca o cenario no FakeLcu como servico do supervisor (`name = "replay"`).

    A posicao e medida em ms do cenario original (`t_ms`); a velocidade se aplica a linha do
    tempo com as pausas longas encurtadas (`max_gap_ms`). Controles: pause, resume, seek,
    restart. Voltar no tempo reinicia (REST inicial, derruba o WAMP para o daemon ressincronizar)
    e avanca sem esperar ate o instante pedido.
    """

    name = "replay"

    def __init__(
        self,
        fake: FakeLcu,
        scenario: str,
        rest: dict[str, Any],
        items: Iterable[dict[str, Any]],
        *,
        speed: float = 1.0,
        max_gap_ms: int | None = None,
        pause_at_ms: int | None = None,
        writes_file: Path | None = None,
        subscribe_timeout_s: float = 120.0,
    ) -> None:
        if speed <= 0:
            raise ValueError("velocidade precisa ser maior que zero")
        self.fake = fake
        self.scenario = scenario
        self.rest = dict(rest)
        self.speed = speed
        self.max_gap_ms = max_gap_ms
        self.pause_at_ms = pause_at_ms
        self.writes_file = writes_file
        self.subscribe_timeout_s = subscribe_timeout_s
        norm = [normalize(i) for i in items]
        # A linha interna comeca no primeiro evento; `t_ms`, `--pausar-em` e seek usam o `t` do
        # cenario (o do README), por isso somam/subtraem `t0`.
        self.t0 = int(norm[0]["t"]) if norm else 0
        self.items = self._timeline(norm)
        self.duration_ms = self.t0 + (self.items[-1].t if self.items else 0)
        self.status: Status = "waiting"
        self.idx = 0
        self._paused = False
        self._anchor_c = 0.0
        self._anchor_real = 0.0
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._ctx: Context | None = None
        self._writes_fp: Any = None
        fake.on_write = self._log_write

    def _timeline(self, items: list[dict[str, Any]]) -> list[_Item]:
        out: list[_Item] = []
        t0 = items[0]["t"] if items else 0
        c = 0.0
        for it in items:
            if out:
                gap = it["t"] - t0 - out[-1].t
                c += gap if self.max_gap_ms is None else min(gap, self.max_gap_ms)
            out.append(_Item(it["t"] - t0, c, it))
        return out

    # Posicao ---------------------------------------------------------------------------------

    def _now(self) -> float:
        return asyncio.get_running_loop().time()

    def _cpos(self) -> float:
        if self._paused or self.status != "playing":
            return self._anchor_c
        return self._anchor_c + (self._now() - self._anchor_real) * 1000 * self.speed

    def _c_to_t(self, c: float) -> int:
        """Linha tocada -> ms do cenario (interpola dentro da pausa encurtada)."""
        if not self.items or c <= 0:
            return 0
        prev = self.items[0]
        for it in self.items[1:]:
            if it.c >= c:
                span = it.c - prev.c
                frac = (c - prev.c) / span if span > 0 else 1.0
                return int(prev.t + frac * (it.t - prev.t))
            prev = it
        return self.items[-1].t

    def _t_to_c(self, t: int) -> float:
        if not self.items or t <= 0:
            return 0.0
        prev = self.items[0]
        for it in self.items[1:]:
            if it.t >= t:
                return prev.c + min(t - prev.t, it.c - prev.c)
            prev = it
        return self.items[-1].c

    @property
    def t_ms(self) -> int:
        return self.t0 + self._c_to_t(self._cpos())

    def info(self) -> dict[str, Any]:
        return {
            "active": True,
            "scenario": self.scenario,
            "status": self.status,
            "t_ms": min(self.t_ms, self.duration_ms),
            "duration_ms": self.duration_ms,
            "speed": self.speed,
            "max_gap_ms": self.max_gap_ms,
            "events": self.idx,
            "events_total": len(self.items),
            "writes": len(self.fake.writes),
            "writes_file": str(self.writes_file) if self.writes_file else None,
        }

    # Escritas --------------------------------------------------------------------------------

    def _log_write(self, write: dict[str, Any]) -> None:
        log.info("replay.write", method=write["method"], uri=write["uri"], t_ms=self.t_ms)
        if self.writes_file is None:
            return
        if self._writes_fp is None:
            self.writes_file.parent.mkdir(parents=True, exist_ok=True)
            self._writes_fp = self.writes_file.open("a", encoding="utf-8", newline="\n")
        line = {"scenario": self.scenario, "t_ms": self.t_ms, **write}
        self._writes_fp.write(json.dumps(line, ensure_ascii=False) + "\n")
        self._writes_fp.flush()

    # Laco ------------------------------------------------------------------------------------

    def reset_rest(self) -> None:
        self.fake.rest.clear()
        for uri, body in BASE_REST.items():
            self.fake.set(uri, body)
        apply_snapshot(self.fake, self.rest)

    async def _publish(self) -> None:
        if self._ctx is not None:
            await self._ctx.state.set_slice("replay", self.info())

    async def _wait_daemon(self) -> None:
        """Espera o conector assinar (primeira conexao ou depois de reiniciar)."""
        self.status = "waiting"
        await self._publish()
        await self.fake.wait_subscribed(LAST_TOPIC, self.subscribe_timeout_s)
        self._anchor_real = self._now()
        self.status = "playing"

    async def run(self, ctx: Context) -> None:
        self._ctx = ctx
        self.reset_rest()
        try:
            await self._wait_daemon()
            while True:
                async with self._lock:
                    self._wake.clear()
                    wait = await self._step()
                    await self._publish()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), wait)
        finally:
            if self._writes_fp is not None:
                self._writes_fp.close()
                self._writes_fp = None

    async def _step(self) -> float | None:
        """Aplica o que ja venceu; devolve quanto esperar (None = ate um controle)."""
        c = self._cpos()
        stop_c = self._t_to_c(self.pause_at_ms - self.t0) if self.pause_at_ms is not None else None
        if stop_c is not None and c >= stop_c:
            c = stop_c
        while self.idx < len(self.items) and self.items[self.idx].c <= c:
            await apply_item(self.fake, self.items[self.idx].raw, frozenset())
            self.idx += 1
        if stop_c is not None and c >= stop_c:
            log.info("replay.paused_at", t_ms=self.pause_at_ms)
            self.pause_at_ms = None
            self._freeze(c)
        if self.idx >= len(self.items):
            self._anchor_c = self.items[-1].c if self.items else 0.0
            self.status = "finished"
            return None
        if self._paused:
            return None
        wait = (self.items[self.idx].c - c) / 1000 / self.speed
        if stop_c is not None:
            wait = min(wait, max(0.0, (stop_c - c) / 1000 / self.speed))
        return min(max(wait, 0.0), TICK_S)

    def _freeze(self, c: float) -> None:
        self._anchor_c = c
        self._paused = True
        self.status = "paused"

    # Controles -------------------------------------------------------------------------------

    async def pause(self) -> dict[str, Any]:
        async with self._lock:
            if self.status == "playing":
                self._freeze(self._cpos())
            await self._publish()
            self._wake.set()
            return self.info()

    async def resume(self) -> dict[str, Any]:
        async with self._lock:
            if self.status == "paused":
                self._paused = False
                self._anchor_real = self._now()
                self.status = "playing"
            await self._publish()
            self._wake.set()
            return self.info()

    async def seek(self, t_ms: int) -> dict[str, Any]:
        """Pula para t (ms do cenario). Para tras reinicia e avanca; mantem pausado/tocando."""
        target = max(0, min(int(t_ms), self.duration_ms))
        async with self._lock:
            if self.status == "waiting":
                return self.info()
            paused = self._paused or self.status == "finished"
            if target < self.t_ms:
                await self._restart_locked()
            c = self._t_to_c(target - self.t0)
            while self.idx < len(self.items) and self.items[self.idx].c <= c:
                await apply_item(self.fake, self.items[self.idx].raw, frozenset())
                self.idx += 1
                await asyncio.sleep(0)
            self._anchor_c = c
            self._anchor_real = self._now()
            self._paused = paused
            self.status = "paused" if paused else "playing"
            await self._publish()
            self._wake.set()
            return self.info()

    async def restart(self) -> dict[str, Any]:
        async with self._lock:
            await self._restart_locked()
            await self._publish()
            self._wake.set()
            return self.info()

    async def _restart_locked(self) -> None:
        """REST inicial, WAMP derrubado (o conector reconecta e ressincroniza por GET)."""
        self.idx = 0
        self._anchor_c = 0.0
        self._paused = False
        self.reset_rest()
        await self.fake.drop_clients()
        await self.fake.wait_subscribed(LAST_TOPIC, self.subscribe_timeout_s)
        self._anchor_real = self._now()
        self.status = "playing"


def default_writes_file(logs_dir: Path, scenario: str) -> Path:
    return logs_dir / f"replay-{scenario}-escritas.jsonl"


def scenario_name(path: Path) -> str:
    name = path.name
    for suffix in (".gz", ".jsonl"):
        name = name.removesuffix(suffix)
    return name


async def open_replay(
    stack: contextlib.AsyncExitStack, args: Any, paths: Paths
) -> tuple[ReplayWatch, ReplayPlayer]:
    """Sobe o FakeLcu (fechado pelo `stack`) e monta o player a partir das opcoes do `run`.

    `args`: `replay`, `velocidade`, `pausa_max_ms`, `porta_fake`, `pausar_em`, `escritas`.
    """
    path = Path(args.replay)
    rest, items = load_any(path)
    if not items:
        raise ValueError(f"cenario sem eventos: {path}")
    name = scenario_name(path)
    fake = await stack.enter_async_context(serve(FakeLcu(), args.porta_fake))
    writes = Path(args.escritas) if args.escritas else default_writes_file(paths.logs, name)
    player = ReplayPlayer(
        fake,
        name,
        rest,
        items,
        speed=args.velocidade,
        max_gap_ms=args.pausa_max_ms,
        pause_at_ms=args.pausar_em,
        writes_file=writes,
    )
    log.info(
        "replay.ready", scenario=name, fake_port=fake.port, events=len(items), writes=str(writes)
    )
    return ReplayWatch(fake), player
