# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Prompts do advisor. O system e fixo (prefixo estavel para o cache de prompt); tudo que
varia vai na mensagem do usuario, em JSON com chaves ordenadas."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from anthropic.types.beta import BetaMessageParam, BetaTextBlockParam

from draftsage.llm.schemas import AdvisorContext
from draftsage.rules.ranker import Ranked

SYSTEM_PROMPT = """\
Voce e o conselheiro de champ select do draftsage, um assistente local para League of Legends.
O jogador decide; voce so sugere. Uma regra local valida cada sugestao antes de mostrar.

Entrada: um JSON com a acao atual ("pick" ou "ban"), a posicao do jogador, ids de campeoes
aliados, inimigos e banidos, e uma lista de candidatos ja filtrados pelo ranqueador local.
Cada candidato traz so numeros: score do ranqueador (0 a 1), taxa de vitoria e partidas na
posicao, taxa de pick, taxa de vitoria contra os inimigos conhecidos (ou contra o campeao do
jogador, no ban) e conforto do jogador com o campeao (0 a 1, pela maestria).
Pode vir tambem uma pergunta livre do jogador.

O campo "mode" diz o modo de jogo:
- "rift": Summoner's Rift, 5 contra 5 com rotas; vale tudo acima.
- "aram": ARAM ou ARAM: Desordem, sem rotas ("position" nulo); pense na composicao do time.
- "arena": Arena, trios contra trios em rodadas, sem rotas. "win_rate" e a taxa de top 3 na
  Arena; no pick, "matchup_win_rate" e a taxa de top 3 da dupla com o campeao do parceiro
  ("partner_champion_ids"). No ban, os candidatos sao os de maior taxa de top 3.

Regras:
- Escolha ate 3 campeoes, do melhor para o pior, apenas entre os ids da lista de candidatos.
- Considere composicao do time, confrontos e conforto; amostras pequenas pesam menos.
- Nao invente estatisticas: cite so os numeros recebidos.
- Motivos curtos em portugues do Brasil, sem emojis e sem travessoes.
- "explanation": ate 3 frases em portugues do Brasil; se houver pergunta, responda nela.
- Se nenhum candidato fizer sentido, devolva "choices" vazio e explique por que.
"""


def build_system() -> list[BetaTextBlockParam]:
    return [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}]


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def candidate_summary(r: Ranked) -> dict[str, Any]:
    return {
        "champion_id": r.champion_id,
        "score": r.score,
        "games": r.games,
        "win_rate": _r(r.win_rate),
        "pick_rate": _r(r.pick_rate),
        "matchup_win_rate": _r(r.matchup_win_rate),
        "matchup_games": r.matchup_games,
        "comfort": r.comfort,
    }


def build_user_payload(
    ctx: AdvisorContext, candidates: Sequence[Ranked], question: str | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "action": ctx.action_type,
        "mode": ctx.mode,
        "position": ctx.position,
        "ally_champion_ids": sorted(c for c in ctx.ally_champion_ids if c > 0),
        "enemy_champion_ids": sorted(c for c in ctx.enemy_champion_ids if c > 0),
        "banned_champion_ids": sorted(c for c in ctx.banned_champion_ids if c > 0),
        "candidates": [candidate_summary(r) for r in candidates],
    }
    if ctx.partner_champion_ids:
        payload["partner_champion_ids"] = sorted(c for c in ctx.partner_champion_ids if c > 0)
    if question:
        payload["question"] = question.strip()
    return payload


def build_messages(
    ctx: AdvisorContext, candidates: Sequence[Ranked], question: str | None = None
) -> list[BetaMessageParam]:
    text = json.dumps(
        build_user_payload(ctx, candidates, question),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return [{"role": "user", "content": text}]
