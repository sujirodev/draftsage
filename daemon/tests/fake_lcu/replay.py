# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Replay de gravacoes reais (spikes/record_session.py) no FakeLcu.

Gravacao bruta: uma linha `{t_ms, ts, kind: "event", uri, eventType, data}` por evento WAMP.
`extract` recorta um trecho, filtra as URIs que interessam e anonimiza; `replay` toca a
gravacao (ou um cenario ja extraido) respeitando os tempos, com fator de velocidade.

Tocar, ler e aplicar cenarios vive em `draftsage.dev.replay` (tambem usado por
`draftsage run --replay`, AJ-05); aqui ficam extracao, anonimizacao e o `tocar` com lockfile.

Uso (dev):
    uv run python -m tests.fake_lcu.replay extrair <lcu.jsonl> <saida.jsonl> \
        --de 15:34:30 --ate 15:35:05
    uv run python -m tests.fake_lcu.replay tocar <arquivo.jsonl> --velocidade 1 --league-dir <dir>
    uv run python -m tests.fake_lcu.replay tocar tests/scenarios/real/01-solo-troca-rota-thresh
        --velocidade 20 --pausa-max-ms 2500 --league-dir <dir>

Cenario em pasta (tests/scenarios/real/<nn>-<slug>/, gerado por anonymize.py): `snapshot.json`
vira o estado REST inicial e `lcu.jsonl` (ou `.jsonl.gz`) e tocado.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from draftsage.dev.fake_lcu import FakeLcu, serve
from draftsage.dev.replay import (
    BASE_REST,
    apply_snapshot,
    load_any,
    load_dir,
    normalize,
    read_recording,
    replay,
)
from tests.fake_lcu.scenario import redact

__all__ = [
    "DEFAULT_URIS",
    "FakeLcu",
    "anonymize",
    "apply_snapshot",
    "load_dir",
    "normalize",
    "read_recording",
    "replay",
    "to_scenario",
]

# URIs que o daemon assina (lcu/wamp.py) mais as de fila que ajudam a ler o cenario.
DEFAULT_URIS = (
    "/lol-gameflow/v1/gameflow-phase",
    "/lol-matchmaking/v1/ready-check",
    "/lol-matchmaking/v1/search",
    "/lol-champ-select/v1/session",
    "/lol-champ-select/v1/pickable-champion-ids",
    "/lol-champ-select/v1/bannable-champion-ids",
)
# Chaves (minusculas) com ids de jogadores, chat ou partida: viram 0 / lista de 1.
_ID_KEYS = ("gameid", "declinerids", "playerid", "summonerid", "puuid", "obfuscated", "chat")


def anonymize(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if any(s in k.lower() for s in _ID_KEYS):
                if isinstance(v, list):
                    out[k] = [1 for _ in v]
                elif isinstance(v, int) and not isinstance(v, bool):
                    out[k] = 0
                else:
                    out[k] = "REDACTED"
            else:
                out[k] = anonymize(v)
        return redact(out)
    if isinstance(value, list):
        return [anonymize(v) for v in value]
    return value


def to_scenario(
    records: Iterable[dict[str, Any]],
    *,
    since: str | None = None,
    until: str | None = None,
    uris: Iterable[str] = DEFAULT_URIS,
) -> list[dict[str, Any]]:
    """Recorta por hora UTC (`HH:MM:SS`, prefixo de `ts[11:]`) e converte para cenario."""
    wanted = set(uris)
    out: list[dict[str, Any]] = []
    t0: int | None = None
    for r in records:
        if r.get("kind") != "event" or r.get("uri") not in wanted:
            continue
        hhmmss = str(r.get("ts", ""))[11:19]
        if since and hhmmss < since:
            continue
        if until and hhmmss > until:
            break
        t = int(r["t_ms"])
        t0 = t if t0 is None else t0
        out.append(
            {
                "t": t - t0,
                "kind": "wamp",
                "uri": r["uri"],
                "eventType": r.get("eventType", "Update"),
                "data": anonymize(r.get("data")),
            }
        )
    return out


def _extract(args: argparse.Namespace) -> int:
    items = to_scenario(read_recording(Path(args.gravacao)), since=args.de, until=args.ate)
    with Path(args.saida).open("w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"{len(items)} eventos gravados em {args.saida}")
    return 0


async def _play(args: argparse.Namespace, rest: dict[str, Any], items: list[dict[str, Any]]) -> int:
    async with serve(FakeLcu()) as fake:
        apply_snapshot(fake, BASE_REST)
        apply_snapshot(fake, rest)
        lock = fake.write_lockfile(Path(args.league_dir))
        print(f"FakeLcu na porta {fake.port}; lockfile {lock}")
        await fake.wait_subscribed("OnJsonApiEvent_lol-matchmaking_v1_ready-check", args.espera)
        n = await replay(fake, items, args.velocidade, max_gap_ms=args.pausa_max_ms)
        print(f"{n} eventos tocados; escritas recebidas:")
        for w in fake.writes:
            print(json.dumps(w, ensure_ascii=False))
        await asyncio.sleep(args.fim)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="replay", description="Replay de gravacoes da LCU.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("extrair", help="recorta e anonimiza uma gravacao")
    ex.add_argument("gravacao")
    ex.add_argument("saida")
    ex.add_argument("--de", default=None, help="hora UTC inicial HH:MM:SS")
    ex.add_argument("--ate", default=None, help="hora UTC final HH:MM:SS")
    pl = sub.add_parser("tocar", help="serve um FakeLcu e toca o arquivo")
    pl.add_argument("arquivo", help="gravacao/cenario .jsonl(.gz) ou pasta de cenario")
    pl.add_argument("--velocidade", type=float, default=1.0)
    pl.add_argument("--league-dir", required=True)
    pl.add_argument("--espera", type=float, default=120.0, help="s esperando o daemon assinar")
    pl.add_argument("--fim", type=float, default=2.0, help="s parado depois do ultimo evento")
    pl.add_argument(
        "--pausa-max-ms", type=int, default=None, help="encurta pausas longas (fila, partida)"
    )
    args = ap.parse_args(argv)
    if args.cmd == "extrair":
        return _extract(args)
    rest, items = load_any(Path(args.arquivo))
    return asyncio.run(_play(args, rest, items))


if __name__ == "__main__":
    sys.exit(main())
