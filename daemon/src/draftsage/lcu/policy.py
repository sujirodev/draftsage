# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""PolicyGuard: allowlist de escritas na LCU em codigo (spec 01 secao 8.1, ADR-07).

Ajustada aos endpoints verificados ao vivo (00-visao-geral V-05): runas so em pagina propria
(`[draftsage]`), item sets com o documento inteiro (o gateway confere o merge), hover sem
`completed`. Nao ha DELETE: o daemon nunca apaga pagina de runas nem item set.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

RUNE_PAGE_PREFIX = "[draftsage]"
ITEM_SET_PREFIX = "[draftsage]"
# Nota historica: o projeto se chamava lol-agent. Paginas e sets com o prefixo antigo continuam
# sendo nossos e sao renomeados para o prefixo novo quando reutilizados.
LEGACY_PREFIX = "[lol-agent]"
OWNED_PREFIXES = (RUNE_PAGE_PREFIX, LEGACY_PREFIX)


def is_owned_name(name: Any) -> bool:
    return str(name or "").startswith(OWNED_PREFIXES)


# Fases em que nenhuma escrita sai, nem da allowlist.
BLOCKED_PHASES = frozenset({"InProgress", "Reconnect", "GameStart", "WaitingForStats"})

# Lista negra por prefixo e rotas de dodge/quit/decline (checada antes da allowlist).
DENY_PREFIXES = ("/lol-login", "/riotclient", "/process-control", "/lol-lobby")
DENY_PATTERNS = (
    re.compile(r"^/lol-matchmaking/v1/ready-check/decline$"),
    re.compile(r"^/lol-champ-select/v1/session/actions/\d+/complete$"),
)

# Aceite de convite de amigo (AJ-26). A VERIFICAR AO VIVO: o POST que o client faz ao aceitar
# nao aparece na gravacao (o gravador so ve eventos); este e o caminho candidato. Unica excecao
# ao bloqueio de /lol-lobby, so nas fases sem fila e com a automacao ligada.
INVITE_ACCEPT_PATH = "/lol-lobby/v2/received-invitations/{invitation_id}/accept"
_INV_HEAD, _INV_TAIL = INVITE_ACCEPT_PATH.split("{invitation_id}")
INVITE_ACCEPT_RE = re.compile(
    "^" + re.escape(_INV_HEAD) + r"[0-9A-Za-z-]{1,64}" + re.escape(_INV_TAIL) + "$"
)
INVITE_PHASES = frozenset({"None", "Lobby"})


def invite_accept_path(invitation_id: str) -> str:
    return INVITE_ACCEPT_PATH.format(invitation_id=invitation_id)


@dataclass(frozen=True)
class Rule:
    method: str
    pattern: re.Pattern[str]
    kinds: frozenset[str]
    phase: str | None = None  # fase de gameflow exigida


ALLOWLIST: tuple[Rule, ...] = (
    Rule(
        "POST",
        re.compile(r"^/lol-matchmaking/v1/ready-check/accept$"),
        frozenset({"accept"}),
        "ReadyCheck",
    ),
    Rule(
        "PATCH",
        re.compile(r"^/lol-champ-select/v1/session/actions/\d+$"),
        frozenset({"hover", "ban", "lock"}),
        "ChampSelect",
    ),
    Rule(
        "PATCH",
        re.compile(r"^/lol-champ-select/v1/session/my-selection$"),
        frozenset({"spells"}),
        "ChampSelect",
    ),
    Rule("POST", INVITE_ACCEPT_RE, frozenset({"invite_accept"})),
    Rule("POST", re.compile(r"^/lol-perks/v1/pages$"), frozenset({"runes"})),
    Rule("PUT", re.compile(r"^/lol-perks/v1/pages/\d+$"), frozenset({"runes"})),
    Rule("PUT", re.compile(r"^/lol-perks/v1/currentpage$"), frozenset({"runes"})),
    Rule("PUT", re.compile(r"^/lol-item-sets/v1/item-sets/\d+/sets$"), frozenset({"item_sets"})),
)

ITEM_SETS_PATH = re.compile(r"^/lol-item-sets/v1/item-sets/(\d+)/sets$")
RUNE_PAGE_PATH = re.compile(r"^/lol-perks/v1/pages/(\d+)$")

# Automacoes que podem mandar `completed: true` (feature que precisa estar ativa).
_COMPLETING_KINDS = {"ban": "auto_ban", "lock": "auto_lock"}


class PolicyBlocked(Exception):
    """Escrita recusada pelo PolicyGuard. `code` e o codigo estavel da API."""

    def __init__(self, message: str, code: str = "policy_blocked") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PolicyGuard:
    def check(
        self,
        method: str,
        path: str,
        body: Any,
        *,
        kind: str,
        phase: str,
        read_only: bool,
        automation: Collection[str],
    ) -> None:
        """Levanta PolicyBlocked se a escrita nao for permitida. GET sempre passa."""
        method = method.upper()
        if method == "GET":
            return
        if read_only:
            raise PolicyBlocked("Modo somente leitura ligado.", "read_only")
        if phase in BLOCKED_PHASES:
            raise PolicyBlocked(f"Nenhuma escrita durante a fase {phase}.")
        # Escrita vai com o caminho exato: sem query, fragmento ou quebra de linha (o `$` do re
        # aceita "\n" no fim, e o gateway confere o merge pelo mesmo caminho).
        if any(c in path for c in "?#\r\n"):
            raise PolicyBlocked(f"Caminho de escrita com sufixo: {method} {path!r}.")
        denied = path.startswith(DENY_PREFIXES) and not INVITE_ACCEPT_RE.fullmatch(path)
        if denied or any(p.fullmatch(path) for p in DENY_PATTERNS):
            raise PolicyBlocked(f"Rota bloqueada: {method} {path}.")
        rule = next(
            (r for r in ALLOWLIST if r.method == method and r.pattern.fullmatch(path)), None
        )
        if rule is None:
            raise PolicyBlocked(f"Rota fora da allowlist: {method} {path}.")
        if kind not in rule.kinds:
            raise PolicyBlocked(f"Acao {kind} nao pode usar {method} {path}.")
        if rule.phase is not None and phase != rule.phase:
            raise PolicyBlocked(f"{method} {path} so na fase {rule.phase} (atual: {phase}).")
        if kind == "accept" and "auto_accept" not in automation:
            raise PolicyBlocked("Aceitar partida exige a automacao ligada com aceite de risco.")
        if kind == "invite_accept":
            if "auto_accept_invites" not in automation:
                raise PolicyBlocked("Aceitar convite exige a automacao ligada com aceite de risco.")
            if phase not in INVITE_PHASES:
                raise PolicyBlocked(f"Aceitar convite so fora de fila (fase atual: {phase}).")
        if rule.kinds == {"hover", "ban", "lock"}:
            self._check_action_body(body, kind, automation)
        elif kind == "runes" and method in ("POST", "PUT") and "/pages" in path:
            name = body.get("name") if isinstance(body, dict) else None
            if not isinstance(name, str) or not name.startswith(RUNE_PAGE_PREFIX):
                raise PolicyBlocked("So paginas de runas [draftsage] podem ser gravadas.")

    @staticmethod
    def _check_action_body(body: Any, kind: str, automation: Collection[str]) -> None:
        if not isinstance(body, dict) or not isinstance(body.get("championId"), int):
            raise PolicyBlocked("Corpo de action sem championId.")
        if kind == "hover":
            if set(body) != {"championId"}:
                raise PolicyBlocked("Hover so pode mandar championId.")
            return
        feature = _COMPLETING_KINDS[kind]
        if feature not in automation:
            raise PolicyBlocked(f"{kind} exige {feature} ligado com aceite de risco.")
        if set(body) != {"championId", "completed"} or body["completed"] is not True:
            raise PolicyBlocked(f"{kind} manda championId e completed:true.")


def check_item_sets_merge(existing: Any, body: Any) -> None:
    """O PUT de item sets sobrescreve tudo: todo set do usuario lido antes precisa continuar."""
    if not isinstance(body, dict) or not isinstance(body.get("itemSets"), list):
        raise PolicyBlocked("Corpo de item sets sem itemSets.")
    before = existing.get("itemSets") if isinstance(existing, dict) else None
    if not isinstance(before, list):
        raise PolicyBlocked("Item sets atuais ilegiveis; escrita cancelada.")
    after = body["itemSets"]
    for s in before:
        if not isinstance(s, dict) or is_owned_name(s.get("title")):
            continue
        # O set do usuario tem que voltar igual, nao so com o mesmo uid.
        if s not in after:
            raise PolicyBlocked("O PUT apagaria item sets do usuario; escrita cancelada.")


def check_rune_page_owned(pages: Any, page_id: int) -> None:
    """PUT em pagina existente so se ela ja for [draftsage]: o nome novo nao basta."""
    page = (
        next(
            (p for p in pages if isinstance(p, dict) and p.get("id") == page_id),
            None,
        )
        if isinstance(pages, list)
        else None
    )
    if page is None or not is_owned_name(page.get("name")):
        raise PolicyBlocked("So paginas de runas [draftsage] podem ser regravadas.")
