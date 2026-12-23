# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Fonte OP.GG pelo MCP oficial (ADR-09), com o SDK `mcp` como cliente Streamable HTTP.

Verificado em 2026-12-22 contra https://mcp-api.op.gg/mcp (protocolo 2025-06-18):
- tool `lol_get_champion_analysis` com `game_mode`, `champion` (UPPER_SNAKE_CASE), `position`
  (top|mid|jungle|adc|support), `tier` e `desired_output_fields` (obrigatorio);
- a resposta vem em texto num formato compacto proprio (`class X: campos` + construtores
  posicionais), nao em JSON; outras tools (ex.: `lol_get_lane_matchup_guide`) devolvem JSON;
- campeao desconhecido vira erro JSON-RPC (`MCPError`), nao `isError`.
A tool nao recebe patch: a build e sempre do patch atual da OP.GG.

ARAM (AJ-25, verificado em 2026-12-22): `game_mode=aram` exige `position` mesmo assim (vai
`support`) e a resposta volta com posicao `NONE`, sem `skills`. Nao ha parametro de fila: nao
se sabe se agrega ARAM normal e ARAM: Desordem.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from aiolimiter import AsyncLimiter
from pydantic import BaseModel, ConfigDict

from draftsage import __version__
from draftsage.builds.models import (
    BuildMode,
    BuildModel,
    BuildStats,
    Items,
    Position,
    Runes,
)
from draftsage.builds.provider import NoBuildData, ProviderError, unique
from draftsage.builds.static_data import StaticDataLoader

if TYPE_CHECKING:
    from mcp import MCPError

OPGG_MCP_URL = "https://mcp-api.op.gg/mcp"
TOOL = "lol_get_champion_analysis"
_POSITIONS: dict[str, str] = {
    "top": "top",
    "jungle": "jungle",
    "middle": "mid",
    "bottom": "adc",
    "utility": "support",
}
FIELDS = [
    "champion",
    "position",
    "data.summary.average_stats.{play,win_rate,pick_rate}",
    "data.runes.{primary_page_id,primary_rune_ids[],secondary_page_id,"
    "secondary_rune_ids[],stat_mod_ids[],play,win}",
    "data.summoner_spells.{ids[],play,win}",
    "data.starter_items.{ids[],play,win}",
    "data.core_items.{ids[],play,win}",
    "data.boots.{ids[],play,win}",
    "data.fourth_items[].{ids[],play,win}",
    "data.skills.{order[],play,win}",
]

ToolCaller = Callable[[str, dict[str, Any]], Awaitable[str]]


def mcp_tool_caller(server: Any = OPGG_MCP_URL, timeout_s: float = 8.0) -> ToolCaller:
    """Uma sessao MCP por chamada (o cache de builds torna as chamadas raras)."""

    async def call(name: str, args: dict[str, Any]) -> str:
        # Import tardio: o SDK leva ~1 s para carregar e atrasaria o start (RNF-05).
        import mcp_types
        from mcp import Client, MCPError

        err: MCPError | None = None
        result: mcp_types.CallToolResult | None = None
        info = mcp_types.Implementation(name="draftsage", version=__version__)
        async with Client(server, read_timeout_seconds=timeout_s, client_info=info) as c:
            try:
                result = await c.call_tool(name, args)
            except MCPError as e:
                # Relancar dentro do `async with` faria o anyio embrulhar num ExceptionGroup.
                err = e
        if err is not None:
            if "unknown champion" in str(err).lower():
                raise NoBuildData(f"OP.GG: {err}")
            raise ProviderError(f"OP.GG MCP: {err}")
        if result is None:
            raise ProviderError(f"OP.GG MCP sem resultado para {name}")
        texts = [b.text for b in result.content if isinstance(b, mcp_types.TextContent)]
        if result.is_error or not texts:
            raise ProviderError(f"OP.GG MCP erro na tool {name}: {' '.join(texts)[:200]}")
        return texts[0]

    return call


def limited(call: ToolCaller, limiter: AsyncLimiter) -> ToolCaller:
    """Mesmo caller, no maximo no ritmo do limitador (1 req/s por dominio, RNF-M01)."""

    async def wrapped(name: str, args: dict[str, Any]) -> str:
        async with limiter:
            return await call(name, args)

    return wrapped


# --- formato compacto --------------------------------------------------------------------

_TOKEN = re.compile(
    r'\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'
    r"|(?P<name>[A-Za-z_]\w*)|(?P<punct>[()\[\],]))"
)
_CONSTS: dict[str, Any] = {"null": None, "None": None, "true": True, "false": False}


def parse_compact(text: str) -> Any:
    """Converte a resposta da OP.GG (JSON ou formato compacto de classes) em dict/list."""
    body = text.strip()
    if body.startswith(("{", "[")):
        return json.loads(body)
    classes: dict[str, list[str]] = {}
    lines = body.splitlines()
    i = 0
    while i < len(lines) and (lines[i].startswith("class ") or not lines[i].strip()):
        if lines[i].strip():
            name, _, fields = lines[i][len("class ") :].partition(":")
            classes[name.strip()] = [f.strip() for f in fields.split(",") if f.strip()]
        i += 1
    tokens = _tokenize("\n".join(lines[i:]))
    value, pos = _parse_value(tokens, 0, classes)
    if pos != len(tokens):
        raise ValueError("texto extra depois do valor")
    return value


def _tokenize(src: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pos = 0
    src = src.rstrip()
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m or m.end() == pos:
            raise ValueError(f"caractere inesperado na posicao {pos}")
        kind = m.lastgroup or ""
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


def _parse_value(
    tokens: list[tuple[str, str]], pos: int, classes: dict[str, list[str]]
) -> tuple[Any, int]:
    if pos >= len(tokens):
        raise ValueError("fim inesperado")
    kind, tok = tokens[pos]
    if kind == "str":
        return json.loads(tok), pos + 1
    if kind == "num":
        return (float(tok) if any(c in tok for c in ".eE") else int(tok)), pos + 1
    if tok == "[":
        items, pos = _parse_seq(tokens, pos + 1, "]", classes)
        return items, pos
    if kind == "name":
        if pos + 1 < len(tokens) and tokens[pos + 1][1] == "(":
            args, end = _parse_seq(tokens, pos + 2, ")", classes)
            fields = classes.get(tok)
            if fields is None or len(fields) != len(args):
                raise ValueError(f"classe {tok} com {len(args)} valores nao bate com a declaracao")
            return dict(zip(fields, args, strict=True)), end
        if tok in _CONSTS:
            return _CONSTS[tok], pos + 1
    raise ValueError(f"token inesperado {tok!r}")


def _parse_seq(
    tokens: list[tuple[str, str]], pos: int, close: str, classes: dict[str, list[str]]
) -> tuple[list[Any], int]:
    items: list[Any] = []
    if pos < len(tokens) and tokens[pos][1] == close:
        return items, pos + 1
    while True:
        value, pos = _parse_value(tokens, pos, classes)
        items.append(value)
        if pos >= len(tokens):
            raise ValueError("lista ou construtor sem fechamento")
        if tokens[pos][1] == ",":
            pos += 1
        elif tokens[pos][1] == close:
            return items, pos + 1
        else:
            raise ValueError(f"esperado ',' ou {close!r}")


# --- modelo da resposta ------------------------------------------------------------------


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Ids(_M):
    ids: list[int]


class _RunesRaw(_M):
    primary_page_id: int
    primary_rune_ids: list[int]
    secondary_page_id: int
    secondary_rune_ids: list[int]
    stat_mod_ids: list[int]


class _Skills(_M):
    order: list[str]


class _AvgStats(_M):
    play: int
    win_rate: float
    pick_rate: float | None = None


class _Summary(_M):
    average_stats: _AvgStats


class _Data(_M):
    summary: _Summary
    runes: _RunesRaw
    summoner_spells: _Ids
    starter_items: _Ids
    core_items: _Ids
    boots: _Ids | None = None
    fourth_items: list[_Ids] = []
    skills: _Skills | None = None  # nao vem no ARAM


class _Analysis(_M):
    champion: str
    position: str
    data: _Data


class OpggMcpProvider:
    name = "opgg_mcp"
    supports_patch = False

    def __init__(
        self,
        static: StaticDataLoader,
        call_tool: ToolCaller | None = None,
        mode: BuildMode = "rift",
    ) -> None:
        self._static = static
        self._call = call_tool or mcp_tool_caller()
        self.mode = mode

    async def get_build(
        self,
        champion_id: int,
        position: Position | None,
        tier: str,
        patch: str,
        vs_champion_id: int | None = None,
    ) -> BuildModel:
        aram = self.mode == "aram"
        if not aram and position is None:
            raise NoBuildData("OP.GG: build de Summoner's Rift sem rota")
        static = await self._static.load(patch)
        champ = static.champion(champion_id)
        want = "none" if aram or position is None else _POSITIONS[position]
        args = {
            "game_mode": "aram" if aram else "ranked",
            "champion": champ.opgg_name,
            "position": "support" if aram or position is None else _POSITIONS[position],
            "tier": tier,
            "lang": "en_US",
            "desired_output_fields": FIELDS,
            "client_app": f"draftsage/{__version__}",
        }
        text = await self._call(TOOL, args)
        try:
            raw = parse_compact(text)
        except ValueError as e:
            raise ProviderError(f"OP.GG: resposta ilegivel: {e}") from e
        a = _Analysis.model_validate(raw)
        if a.position.lower() != want:
            raise NoBuildData(f"OP.GG devolveu posicao {a.position}")
        d = a.data
        r = d.runes
        core = d.core_items.ids + (d.boots.ids if d.boots else [])
        situational = [i for f in d.fourth_items for i in f.ids]
        return BuildModel(
            champion_id=champion_id,
            position=None if aram else position,
            mode=self.mode,
            patch=patch,
            tier=tier,
            runes=Runes(
                primary_style_id=r.primary_page_id,
                sub_style_id=r.secondary_page_id,
                perk_ids=r.primary_rune_ids + r.secondary_rune_ids + r.stat_mod_ids,
            ),
            spells=d.summoner_spells.ids,
            items=Items(
                start=d.starter_items.ids,
                core=unique(core),
                situational=unique(situational, exclude=core),
            ),
            skill_order=d.skills.order if d.skills else [],
            stats=BuildStats(
                games=d.summary.average_stats.play,
                win_rate=d.summary.average_stats.win_rate,
                pick_rate=d.summary.average_stats.pick_rate,
            ),
            source=self.name,
        )
