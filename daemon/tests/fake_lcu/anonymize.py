# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Extrator e anonimizador de cenarios reais (gravacoes de spikes/record_session.py).

Gera `tests/scenarios/real/<nn>-<slug>/` com:
  lcu.jsonl        eventos WAMP relevantes, `t` em ms desde o inicio do cenario
  snapshot.json    estado REST no inicio (o FakeLcu parte dele)
  live.jsonl.gz    Live Client Data amostrada (fase de partida)
  expected.json    o que o daemon fez ao vivo (daemon.jsonl), so como referencia

Anonimizacao deterministica: cada valor real (puuid, summonerId, nomes, ids de partida, chat,
party, ip...) vira um falso estavel dentro do cenario; cellIds, championIds e posicoes ficam.

Uso (dev, a gravacao bruta NUNCA entra no repo):
    uv run python -m tests.fake_lcu.anonymize gerar <dir da gravacao>
    uv run python -m tests.fake_lcu.anonymize cenario <dir da gravacao> <saida> \
        --de 15:41:30 --ate 16:18:45
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REAL_DIR = Path(__file__).resolve().parents[1] / "scenarios" / "real"

# Eventos que o daemon ou o painel usam (ou que explicam o cenario). Resto: chat, amigos,
# hovercard, patcher, loja, telemetria... fica de fora.
RELEVANT_URIS = frozenset(
    {
        "/lol-gameflow/v1/gameflow-phase",
        "/lol-gameflow/v1/session",
        "/lol-lobby/v2/lobby",
        "/lol-lobby/v2/lobby/members",
        "/lol-lobby/v2/lobby/countdown",
        "/lol-lobby/v2/lobby/matchmaking/search-state",
        "/lol-matchmaking/v1/search",
        "/lol-matchmaking/v1/ready-check",
        "/lol-champ-select/v1/session",
        "/lol-champ-select/v1/pickable-champion-ids",
        "/lol-champ-select/v1/bannable-champion-ids",
        "/lol-champ-select/v1/current-champion",
        "/lol-champ-select/v1/ongoing-position-swap",
        "/lol-champ-select/v1/ongoing-pick-order-swap",
        "/lol-champ-select/v1/ongoing-trade",
        "/lol-perks/v1/currentpage",
        "/lol-perks/v1/pages",
        "/lol-perks/v1/inventory",
        "/lol-end-of-game/v1/eog-stats-block",
        # Arena: augments escolhidos por jogador (AJ-25); o eog-stats-block comum nao vem.
        "/lol-end-of-game/v1/gameclient-eog-stats-block",
        # Convites recebidos (AJ-26).
        "/lol-lobby/v2/received-invitations",
    }
)
ITEM_SETS_RE = re.compile(r"^/lol-item-sets/v1/item-sets/\d+/sets$")
SUMMONER = "/lol-summoner/v1/current-summoner"
MASTERY = "/lol-champion-mastery/v1/local-player/champion-mastery"
FRIENDS = "/lol-chat/v1/friends"
# Estado inicial: ultimo valor antes do inicio (eventos ou snapshots); sem valor, o primeiro
# depois (item sets sem os conjuntos que o proprio daemon criou).
SNAPSHOT_URIS = (
    SUMMONER,
    "/lol-gameflow/v1/gameflow-phase",
    "/lol-gameflow/v1/session",
    "/lol-lobby/v2/lobby",
    "/lol-matchmaking/v1/search",
    "/lol-perks/v1/currentpage",
    "/lol-perks/v1/pages",
    "/lol-perks/v1/inventory",
    MASTERY,
    "item-sets",
)
SYNTHETIC_REST = {
    "/riotclient/region-locale": {"region": "BR", "locale": "pt_BR"},
    "/lol-patch/v1/game-version": "16.24.1+branch.releases-16-24",
}

_URI_RE = re.compile(r'"uri": "([^"]*)"')
_TS_RE = re.compile(r'"ts": "([^"]+)"')
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


# Anonimizador -----------------------------------------------------------------------------

_SECRET_KEYS = ("jwt", "password", "token", "spectatorkey", "encryptionkey")
_INT_ID_KEYS = ("summonerid", "accountid", "playerid", "dodgerid", "gameid", "declinerids")
_NAME_KEYS = frozenset(
    {
        "gamename",
        "riotidgamename",
        "summonername",
        "summonerinternalname",
        "internalname",
        "playeralias",
        "tosummonername",
        "displayname",
        "killername",
        "victimname",
        "assisters",
    }
)
_TAG_KEYS = frozenset({"tagline", "riotidtagline"})
_RIOTID_KEYS = frozenset({"riotid"})
_STR_ID_KEYS = frozenset(
    {"partyid", "lobbyid", "multiuserchatid", "channelclaim", "chatroomid", "invitationid"}
)
_IP_KEYS = frozenset({"serverip", "observerserverip"})
_PORT_KEYS = frozenset({"serverport", "observerserverport"})
# displayName/killerName na Live Client Data sao nomes de item, runa ou monstro: so viram falso
# se o valor ja for um nome real conhecido.
_LIVE_GENERIC = frozenset({"displayname", "killername", "victimname", "assisters"})


@dataclass
class Reals:
    """Valores reais conhecidos: `exact` compara o valor inteiro, `embedded` vale dentro de
    textos (ids longos, riotId completo), `ids` sao inteiros (summonerId, gameId...)."""

    exact: set[str]
    embedded: set[str]
    ids: set[int]


# Tipos de string que aparecem dentro de outros textos (chat, channelClaim, uri).
_EMBEDDED = frozenset({"puuid", "uuid", "email", "riotid", "chat"})
_MIN_INT_ID = 100_000


@dataclass
class Anonymizer:
    """Duas passadas: `collect` registra os valores reais, `apply` troca em todo lugar.

    Nomes e tags so trocam quando o valor inteiro bate (tag real pode ser "br1" ou "end");
    ids longos, riotId completo e numeros de 6+ digitos trocam tambem dentro de textos.
    """

    strings: dict[str, str] = field(default_factory=dict)
    kinds: dict[str, str] = field(default_factory=dict)
    ints: dict[int, int] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    _regex: re.Pattern[str] | None = None

    def _next(self, kind: str) -> int:
        self.counters[kind] = self.counters.get(kind, 0) + 1
        return self.counters[kind]

    def fake_str(self, real: str, kind: str) -> str:
        if real in self.strings:
            return self.strings[real]
        if kind == "riotid":
            name, _, tag = real.partition("#")
            fake = f"{self.fake_str(name, 'name')}#{self.fake_str(tag, 'tag')}"
        else:
            n = self._next(kind)
            fake = {
                "puuid": f"00000000-0000-4000-a000-{n:012d}",
                "uuid": f"00000000-0000-4000-b000-{n:012d}",
                "name": f"Jogador{n}",
                "tag": f"TAG{n}",
                "ip": f"10.0.0.{n}",
                "email": f"jogador{n}@example.invalid",
            }.get(kind, f"id-{kind}-{n}")
        self.strings[real] = fake
        self.kinds[real] = kind
        self._regex = None
        return fake

    def fake_int(self, real: int, kind: str) -> int:
        if real in self.ints:
            return self.ints[real]
        n = self._next(kind)
        fake = {"game": 9_900_000_000 + n, "port": 5000 + n}.get(kind, 9_100_000 + n)
        self.ints[real] = fake
        self._regex = None
        return fake

    # Passada 1 ----------------------------------------------------------------------------

    def collect(self, value: Any, *, live: bool = False, key: str = "") -> None:
        k = key.lower()
        if isinstance(value, dict):
            for kk, v in value.items():
                self.collect(v, live=live, key=kk)
        elif isinstance(value, list):
            for v in value:
                self.collect(v, live=live, key=key)
        elif isinstance(value, bool) or value is None:
            return
        elif isinstance(value, int):
            if value and any(s in k for s in _INT_ID_KEYS):
                self.fake_int(value, "game" if "gameid" in k else "id")
            elif value and k in _PORT_KEYS:
                self.fake_int(value, "port")
        elif isinstance(value, str) and value:
            self._collect_str(value, k, live)

    def _collect_str(self, value: str, k: str, live: bool) -> None:
        if any(s in k for s in _SECRET_KEYS):
            return
        if live and k in _LIVE_GENERIC:
            return
        if k in _RIOTID_KEYS or (k in _NAME_KEYS and "#" in value):
            if value.strip("#"):
                self.fake_str(value, "riotid")
        elif k in _NAME_KEYS:
            self.fake_str(value, "name")
        elif k in _TAG_KEYS:
            self.fake_str(value, "tag")
        elif "puuid" in k:
            self.fake_str(value, "puuid" if _UUID_RE.fullmatch(value) else "chat")
        elif k in _IP_KEYS:
            self.fake_str(value, "ip")
        elif (
            k in _STR_ID_KEYS
            and not _UUID_RE.fullmatch(value)
            and not value.isdigit()
            and not self._known_inside(value)
        ):
            self.fake_str(value, "chat")
        for m in _UUID_RE.findall(value):
            self.fake_str(m, "uuid")
        for m in _EMAIL_RE.findall(value):
            if not _UUID_RE.search(m):  # jid de chat (<puuid>@...): o uuid ja troca
                self.fake_str(m, "email")

    def _known_inside(self, value: str) -> bool:
        return any(str(i) in value for i in self.ints if i >= _MIN_INT_ID) or any(
            s in value for s, kind in self.kinds.items() if kind in _EMBEDDED
        )

    # Passada 2 ----------------------------------------------------------------------------

    def _pattern(self) -> re.Pattern[str]:
        if self._regex is None:
            emb = [s for s, kind in self.kinds.items() if kind in _EMBEDDED and len(s) >= 8]
            nums = [str(i) for i in self.ints if i >= _MIN_INT_ID]
            parts = [_UUID_RE.pattern, _EMAIL_RE.pattern]
            if emb:
                parts.append("|".join(re.escape(s) for s in sorted(emb, key=len, reverse=True)))
            if nums:
                nums.sort(key=len, reverse=True)
                parts.append(r"(?<!\d)(?:" + "|".join(nums) + r")(?!\d)")
            self._regex = re.compile("|".join(f"(?:{p})" for p in parts))
        return self._regex

    def _sub(self, m: re.Match[str]) -> str:
        s = m.group(0)
        if s in self.strings:
            return self.strings[s]
        if s.isdigit():
            return str(self.ints.get(int(s), s))
        return self.fake_str(s, "uuid" if _UUID_RE.fullmatch(s) else "email")

    def text(self, value: str) -> str:
        if not value:
            return value
        if value in self.strings:
            return self.strings[value]
        return self._pattern().sub(self._sub, value)

    def apply(self, value: Any, *, key: str = "") -> Any:
        k = key.lower()
        if isinstance(value, dict):
            return {self.text(kk): self.apply(v, key=kk) for kk, v in value.items()}
        if isinstance(value, list):
            return [self.apply(v, key=key) for v in value]
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, int):
            if value >= _MIN_INT_ID or k in _PORT_KEYS:
                return self.ints.get(value, value)
            return value
        if isinstance(value, str):
            if value and any(s in k for s in _SECRET_KEYS):
                return "REDACTED"
            return self.text(value)
        return value

    def reals(self) -> Reals:
        exact = set(self.strings)
        embedded = {s for s, kind in self.kinds.items() if kind in _EMBEDDED and len(s) >= 8}
        return Reals(exact, embedded, {i for i in self.ints if i >= _MIN_INT_ID})


def find_leaks(value: Any, reals: Reals, path: str = "$") -> list[str]:
    """Caminhos JSON onde um valor real aparece (inteiro, texto igual ou embutido)."""
    if isinstance(value, dict):
        out: list[str] = []
        for k, v in value.items():
            out += find_leaks(k, reals, f"{path}.<chave>")
            out += find_leaks(v, reals, f"{path}.{k}")
        return out
    if isinstance(value, list):
        return [leak for i, v in enumerate(value) for leak in find_leaks(v, reals, f"{path}[{i}]")]
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, int):
        return [path] if value in reals.ids else []
    if isinstance(value, str):
        if value in reals.exact:
            return [path]
        if any(int(n) in reals.ids for n in re.findall(r"\d{6,}", value)):
            return [path]
        if len(value) >= 8 and any(s in value for s in reals.embedded):
            return [path]
    return []


# Enxugamento ------------------------------------------------------------------------------

_EOG_STATS = ("CHAMPIONS_KILLED", "NUM_DEATHS", "ASSISTS", "MINIONS_KILLED", "GOLD_EARNED")
_EOG_PLAYER = (
    "championId",
    "championName",
    "detectedTeamPosition",
    "selectedPosition",
    "isLocalPlayer",
    "puuid",
    "summonerId",
    "riotIdGameName",
    "riotIdTagLine",
    "spell1Id",
    "spell2Id",
    "items",
    "teamId",
)


def _pick(d: Any, keys: Iterable[str]) -> dict[str, Any]:
    return {k: d[k] for k in keys if isinstance(d, dict) and k in d}


def _eog_player(p: dict[str, Any]) -> dict[str, Any]:
    return _pick(p, _EOG_PLAYER) | {"stats": _pick(p.get("stats") or {}, _EOG_STATS)}


_GAMECLIENT_EOG_PLAYER = (
    "PUUID",
    "playerId",
    "championId",
    "championName",
    "subteamId",
    "subteamStanding",
    "augmentPlatformIds",
    "itemIds",
    "summonerSpell1",
    "summonerSpell2",
    "playerKills",
    "playerDeaths",
    "playerAssists",
    "goldEarned",
)


def slim(uri: str, data: Any) -> Any:
    """Corta o que o daemon e o painel nao leem (mapa, assets, estatisticas completas)."""
    if not isinstance(data, dict):
        return data
    if uri == "/lol-gameflow/v1/session":
        gd = data.get("gameData") or {}
        return {
            "phase": data.get("phase"),
            "gameClient": data.get("gameClient"),
            "gameDodge": data.get("gameDodge"),
            "map": _pick(data.get("map"), ("id", "gameMode")),
            "gameData": _pick(
                gd, ("gameId", "isCustomGame", "teamOne", "teamTwo", "playerChampionSelections")
            )
            | {
                "queue": _pick(
                    gd.get("queue"), ("id", "type", "isRanked", "gameMode", "mapId", "description")
                )
            },
        }
    if uri == "/lol-end-of-game/v1/eog-stats-block":
        out = _pick(
            data,
            (
                "gameId",
                "gameLength",
                "gameMode",
                "gameType",
                "queueType",
                "gameEndedInEarlySurrender",
            ),
        )
        out["localPlayer"] = _eog_player(data.get("localPlayer") or {})
        out["teams"] = [
            _pick(t, ("teamId", "isPlayerTeam", "isWinningTeam"))
            | {"players": [_eog_player(p) for p in t.get("players") or []]}
            for t in data.get("teams") or []
        ]
        return out
    if uri == "/lol-end-of-game/v1/gameclient-eog-stats-block":
        sb = data.get("statsBlock") or {}
        return _pick(data, ("gameId", "gameMode", "isRanked", "queueId", "queueType")) | {
            "statsBlock": {
                "gameLengthSeconds": sb.get("gameLengthSeconds"),
                "players": [_pick(p, _GAMECLIENT_EOG_PLAYER) for p in sb.get("players") or []],
            }
        }
    return data


def slim_mastery(rows: Any) -> Any:
    if not isinstance(rows, list):
        return rows
    keys = ("championId", "championLevel", "championPoints")
    return [_pick(r, keys) for r in rows]


# Leitura da gravacao bruta ----------------------------------------------------------------


def _parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _at(day: str, hhmmss: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{hhmmss}+00:00")


def iter_lcu(path: Path, uris: frozenset[str] | None = None) -> Iterator[dict[str, Any]]:
    """Linhas de evento; filtra pela URI antes do json.loads (a gravacao tem 100+ MB)."""
    with path.open(encoding="utf-8") as f:
        for line in f:
            m = _URI_RE.search(line, 0, 400)
            if m is None:
                continue
            uri = m.group(1)
            if uris is not None and uri not in uris and not ITEM_SETS_RE.match(uri):
                continue
            yield json.loads(line)


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _snapshot_key(uri: str) -> str | None:
    if ITEM_SETS_RE.match(uri):
        return "item-sets"
    return uri if uri in SNAPSHOT_URIS else None


@dataclass
class Window:
    slug: str
    day: str
    start: str
    end: str
    notes: list[str] = field(default_factory=list)
    auto_accept: dict[str, Any] = field(default_factory=dict)
    modo: str = "rift"  # rift, aram, arena ou lobby (sem partida); os testes filtram por ele


def _rel(ts: str, start: datetime) -> int:
    return round((_parse_ts(ts) - start).total_seconds() * 1000)


def build(rec: Path, w: Window, out: Path, *, live_every_s: float = 30.0) -> dict[str, int]:
    start, end = _at(w.day, w.start), _at(w.day, w.end)
    wanted = RELEVANT_URIS | {SUMMONER, MASTERY}

    before: dict[str, tuple[str, Any]] = {}
    before_ts: dict[str, datetime] = {}
    after: dict[str, tuple[str, Any]] = {}
    events: list[dict[str, Any]] = []
    for r in iter_lcu(rec / "lcu.jsonl", wanted):
        if r.get("kind") != "event":
            continue
        ts = _parse_ts(r["ts"])
        uri = str(r["uri"])
        key = _snapshot_key(uri)
        if key is not None:
            if ts < start and r.get("eventType") != "Delete":
                before[key] = (uri, r.get("data"))
                before_ts[key] = ts
            elif ts >= start and key not in after and r.get("eventType") != "Delete":
                after[key] = (uri, r.get("data"))
        if start <= ts <= end and (uri in RELEVANT_URIS or ITEM_SETS_RE.match(uri)):
            events.append(
                {
                    "t": _rel(r["ts"], start),
                    "kind": "wamp",
                    "uri": uri,
                    "eventType": r.get("eventType", "Update"),
                    "data": slim(uri, r.get("data")),
                }
            )
    for s in iter_jsonl(rec / "snapshots.jsonl"):
        ts = _parse_ts(s["ts"])
        if ts >= start:
            break
        for uri, body in (s.get("data") or {}).items():
            key = _snapshot_key(uri)
            # Evento mais novo que o snapshot periodico vence (ex.: lobby trocado por convite).
            if key is not None and (key not in before_ts or before_ts[key] <= ts):
                before[key] = (uri, body)
                before_ts[key] = ts

    rest: dict[str, Any] = {}
    for key in SNAPSHOT_URIS:
        if key in before:
            uri, body = before[key]
        elif key in after and key in ("item-sets", MASTERY, SUMMONER, "/lol-perks/v1/pages"):
            uri, body = after[key]
            if key == "item-sets" and isinstance(body, dict):
                sets = [s for s in body.get("itemSets") or [] if not _ours(s)]
                body = {**body, "itemSets": sets}
        else:
            continue
        if key == MASTERY:
            body = slim_mastery(body)
        rest[uri] = slim(uri, body)
    rest.update(SYNTHETIC_REST)

    live: list[dict[str, Any]] = []
    last = -1e9
    for r in iter_jsonl(rec / "live.jsonl"):
        ts = _parse_ts(r["ts"])
        if not start <= ts <= end:
            continue
        t = _rel(r["ts"], start)
        if t - last >= live_every_s * 1000:
            live.append({"t": t, "data": r.get("data")})
            last = t

    daemon = [r for r in iter_jsonl(rec / "daemon.jsonl") if start <= _parse_ts(r["ts"]) <= end]

    anon = Anonymizer()
    anon.collect(rest.get(SUMMONER))
    anon.collect(rest)
    for e in events:
        anon.collect(e["data"])
    for item in live:
        anon.collect(item["data"], live=True)
    for d in daemon:
        anon.collect(d.get("msg"))

    out.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "inicio_utc": start.isoformat().replace("+00:00", "Z"),
        "rest": anon.apply(rest),
    }
    _write_json(out / "snapshot.json", snapshot)
    _write_jsonl(
        out / "lcu.jsonl",
        (e | {"uri": anon.text(e["uri"]), "data": anon.apply(e["data"])} for e in events),
    )
    lines = "".join(_dumps({"t": i["t"], "data": anon.apply(i["data"])}) + "\n" for i in live)
    (out / "live.jsonl.gz").write_bytes(gzip.compress(lines.encode("utf-8"), mtime=0))
    expected = summarize_daemon(daemon, start, anon) | {
        "cenario": w.slug,
        "modo": w.modo,
        "inicio_utc": snapshot["inicio_utc"],
        "auto_accept": w.auto_accept,
        "notas": w.notes,
    }
    _write_json(out / "expected.json", expected)
    return {"lcu": len(events), "live": len(live), "daemon": len(daemon)}


def _ours(item_set: dict[str, Any]) -> bool:
    return str(item_set.get("uid", "")).startswith("draftsage-")


def summarize_daemon(
    rows: list[dict[str, Any]], start: datetime, anon: Anonymizer
) -> dict[str, Any]:
    """Linha do tempo do que o daemon publicou ao vivo, sem repetir estados iguais."""
    phases: list[str] = []
    positions: list[str] = []
    locked: int | None = None
    cs_info: dict[str, Any] = {}
    sugg: list[dict[str, Any]] = []
    builds: list[dict[str, Any]] = []
    matchup: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []

    def push(seq: list[dict[str, Any]], item: dict[str, Any], t: int) -> None:
        if not seq or {k: v for k, v in seq[-1].items() if k != "t"} != item:
            seq.append({"t": t} | item)

    for r in rows:
        msg = r.get("msg") or {}
        data = msg.get("data") or {}
        t = _rel(r["ts"], start)
        if msg.get("type") == "action.executed":
            actions.append(
                {
                    "t": t,
                    "kind": data.get("kind"),
                    "origin": data.get("origin"),
                    "details": anon.apply(data.get("details")),
                }
            )
            continue
        if msg.get("type") != "state.patch":
            continue
        sl, v = data.get("slice"), data.get("value")
        if sl == "gameflow" and isinstance(v, dict):
            if not phases or phases[-1] != v.get("phase"):
                phases.append(str(v.get("phase")))
        elif sl == "champ_select" and isinstance(v, dict):
            pos = v.get("my_position")
            if pos and (not positions or positions[-1] != pos):
                positions.append(pos)
            if v.get("locked"):
                locked = v.get("my_champion_id")
            cs_info = {
                "queue_kind": v.get("queue_kind"),
                "local_cell_id": v.get("local_cell_id"),
            }
        elif sl == "suggestions" and isinstance(v, dict) and v.get("action_type"):
            items = v.get("items") or []
            push(
                sugg,
                {
                    "action_type": v.get("action_type"),
                    "sources": sorted({i.get("source") for i in items}),
                    "champion_ids": [i.get("champion_id") for i in items],
                },
                t,
            )
        elif sl == "builds" and isinstance(v, dict):
            cur = v.get("current") or {}
            push(
                builds,
                {
                    "status": v.get("status"),
                    "champion_id": cur.get("champion_id"),
                    "position": cur.get("position"),
                    "source": cur.get("source"),
                },
                t,
            )
        elif sl == "matchup" and isinstance(v, dict) and v.get("status") != "idle":
            opp = v.get("primary_opponent") or {}
            push(
                matchup,
                {
                    "status": v.get("status"),
                    "my_position": v.get("my_position"),
                    "position_source": v.get("position_source"),
                    "my_champion_id": v.get("my_champion_id"),
                    "opponent_id": opp.get("champion_id"),
                    "source": v.get("source"),
                    "scope": v.get("scope"),
                },
                t,
            )
    final = next((m for m in reversed(matchup) if m["status"] == "ready"), None)
    return {
        "fases": phases,
        "champ_select": cs_info | {"posicoes": positions, "campeao_travado": locked},
        "matchup_final": final
        and {
            k: final[k] for k in ("my_position", "my_champion_id", "opponent_id", "source", "scope")
        },
        "acoes": actions,
        "sugestoes": sugg,
        "builds": builds,
        "matchup": matchup,
    }


def _dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def _write_jsonl(path: Path, items: Iterable[Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(_dumps(it) + "\n")


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# Valores reais (para o teste de vazamento) ------------------------------------------------


_LCU_CONSTANTS = frozenset({"br1", "BR1", "BR"})


def real_values(rec: Path) -> Reals:
    """Valores reais da gravacao bruta: LCU relevante, amigos, perfil e Live Client Data."""
    anon = Anonymizer()
    for r in iter_lcu(rec / "lcu.jsonl", RELEVANT_URIS | {SUMMONER, MASTERY, FRIENDS}):
        anon.collect(r.get("data"))
    for r in iter_jsonl(rec / "live.jsonl"):
        anon.collect(r.get("data"), live=True)
    for r in iter_jsonl(rec / "daemon.jsonl"):
        anon.collect(r.get("msg"))
    reals = anon.reals()
    # Tag real igual a constante da LCU (regiao do chat): nao e vazamento.
    reals.exact -= _LCU_CONSTANTS
    # O daemon.jsonl da gravacao tambem pega o log do daemon em replay (AJ-05), que ja mostra os
    # valores falsos dos cenarios: esses nao sao reais.
    reals.exact = {s for s in reals.exact if not _FAKE_STR.search(s)}
    reals.embedded = {s for s in reals.embedded if not _FAKE_STR.search(s)}
    reals.ids = {i for i in reals.ids if not _is_fake_int(i)}
    return reals


_FAKE_STR = re.compile(
    r"00000000-0000-4000-[ab]000-\d{12}|^Jogador\d+$|^TAG\d+$|^10\.0\.0\.\d+$"
    r"|^jogador\d+@example\.invalid$|^id-[a-z]+-\d+$"
)


def _is_fake_int(i: int) -> bool:
    return 9_100_000 < i < 9_200_000 or 9_900_000_000 < i < 9_900_100_000


# Cenarios desta gravacao ------------------------------------------------------------------

RECORDING_IDS = ("20261222-121700", "20261222-160318")
WINDOWS = (
    Window(
        "01-solo-troca-rota-thresh",
        "2026-12-22",
        "15:41:30",
        "16:18:45",
        notes=[
            "Ranqueada solo (420), rota sorteada utility (prefs do lobby UTILITY/TOP).",
            "Troca de posicao pedida em +154 s e efetivada em +158 s para top, antes do lock.",
            "Lock Thresh (412) top; matchup vs Yasuo (157): Lolalytics invalid_payload, "
            "fallback OP.GG (AJ-11).",
            "Sugestoes de pick para suporte vieram so por maestria (AJ-03).",
        ],
        auto_accept={
            "daemon_aceitou": False,
            "aceite_manual_ms": 2957,
            "obs": "Fila anterior (15:34:51Z, fora do cenario) nao foi aceita pelo daemon: AJ-01.",
        },
    ),
    Window(
        "02-flex-grupo-caitlyn",
        "2026-12-22",
        "16:18:45",
        "17:04:10",
        notes=[
            "Flex (440) em grupo: amigos entram, rota muda no lobby, duas filas canceladas.",
            "Rota bottom, lock Caitlyn (51); matchup vs Kai'Sa (145): parser Lolalytics quebrou "
            "(startSet vazio, AJ-09, corrigido em 9d568a9) e fallback OP.GG.",
        ],
        auto_accept={
            "daemon_aceitou": False,
            "aceite_manual_ms": 1516,
            "obs": "Daemon agendou e pulou com ready_check_over: usuario aceitou antes (AJ-10).",
        },
    ),
    Window(
        "03-flex-ezreal-jinx",
        "2026-12-22",
        "17:04:10",
        "17:19:05",
        notes=[
            "Flex (440) em grupo, rota bottom, lock Ezreal (81).",
            "Matchup vs Jinx (222) pela Lolalytics.",
        ],
        auto_accept={"daemon_aceitou": False, "aceite_manual_ms": 1082},
    ),
)

# Gravacao 20261222-160318: Arena, convite de amigo e ARAM: Desordem.
WINDOWS_2 = (
    Window(
        "04-arena-nautilus",
        "2026-12-22",
        "19:05:20",
        "19:40:29",
        modo="arena",
        notes=[
            "Arena (1750, CHERRY, mapa 30), 18 jogadores em 6 trios; o trio do usuario sao as "
            "unicas celulas VISIBLE de myTeam, theirTeam vem vazio.",
            "Seis ready-checks aceitos pelo daemon; quatro voltaram a fila (StrangerNotReady) e "
            "uma champ select (com pick -3) terminou sem partida.",
            "Ban simultaneo por celula (acao ban) com bans.numBans 0; lock Nautilus (111); "
            "feiticos da Arena 2201/2202.",
            "Ao vivo: bans vazios, builds error para -3 e para 111, matchup inferiu utility.",
            "Fim de jogo: gameclient-eog-stats-block com augmentPlatformIds dos 18 jogadores.",
        ],
        auto_accept={
            "daemon_aceitou": True,
            "aceites_daemon": 6,
            "obs": "Aceites pelo daemon a partir de 19:06:24Z (AJ-10 ao vivo).",
        },
    ),
    Window(
        "05-aram-desordem-morgana",
        "2026-12-22",
        "19:40:37",
        "20:03:00",
        modo="aram",
        notes=[
            "ARAM: Desordem (2400, KIWI, mapa 12) em grupo de 2 (convite aceito no cenario 06).",
            "Campeao atribuido Aurelion Sol (136), troca com aliado (trades SENT, depois "
            "AVAILABLE) para Morgana (25); banco (benchChampions) e allowRerolling.",
            "Ao vivo: rota inferida middle e import de runas, feiticos [4,12] e item set de "
            "mapa 11 duas vezes (draftsage-136-middle, draftsage-25-middle).",
        ],
        auto_accept={
            "daemon_aceitou": False,
            "obs": "Ready-check aceito ~1,9 s depois, sem action.executed do daemon.",
        },
    ),
    Window(
        "06-convite-amigo",
        "2026-12-22",
        "19:40:20",
        "19:40:45",
        modo="lobby",
        notes=[
            "Convite de amigo (received-invitations, invitationType party, state Pending) "
            "chega em PreEndOfGame da Arena; aceito manualmente ~6 s depois.",
            "Depois do aceite: received-invitations vazio e lobby troca para o grupo do amigo "
            "(2400, KIWI, mapa 12, 2 membros, local nao e lider).",
        ],
    ),
)
RECORDINGS = {RECORDING_IDS[0]: WINDOWS, RECORDING_IDS[1]: WINDOWS_2}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="anonymize", description="Cenarios reais anonimizados.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gerar", help="gera os cenarios da gravacao (RECORDINGS)")
    g.add_argument("gravacao")
    g.add_argument("--saida", default=str(REAL_DIR))
    c = sub.add_parser("cenario", help="gera um cenario avulso")
    c.add_argument("gravacao")
    c.add_argument("saida")
    c.add_argument("--dia", default="2026-12-22")
    c.add_argument("--de", required=True, help="hora UTC inicial HH:MM:SS")
    c.add_argument("--ate", required=True, help="hora UTC final HH:MM:SS")
    args = ap.parse_args(argv)
    rec = Path(args.gravacao)
    if args.cmd == "gerar":
        windows = RECORDINGS.get(rec.name)
        if windows is None:
            ap.error(f"gravacao sem cenarios definidos: {rec.name}")
        for w in windows:
            out = Path(args.saida) / w.slug
            print(w.slug, build(rec, w, out))
        return 0
    w = Window(Path(args.saida).name, args.dia, args.de, args.ate)
    print(build(rec, w, Path(args.saida)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
