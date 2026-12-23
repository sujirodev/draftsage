# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Backend claude_cli com um CLI falso (script python que imita `claude -p` em JSON)."""

from __future__ import annotations

import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio

from draftsage.config.settings import AdvisorSettings
from draftsage.core.clock import FakeClock
from draftsage.features.advisor_feature import effective_backend
from draftsage.llm.advisor import Advisor
from draftsage.llm.claude_cli import ClaudeCliAdvisorClient
from draftsage.llm.prompts import SYSTEM_PROMPT
from draftsage.llm.schemas import AdvisorContext
from draftsage.llm.spend import SpendTracker
from draftsage.rules.ranker import ChampionStat, RankInput
from draftsage.storage.db import Database

FAKE_CLI = r"""
import json, os, sys, time
mode = os.environ["FAKE_CLI_MODE"]
prompt = sys.stdin.read()
with open(os.environ["FAKE_CLI_LOG"], "w", encoding="utf-8") as f:
    json.dump({"argv": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd()}, f)
if mode == "sleep":
    time.sleep(30)
if mode == "garbage":
    print("nao e json")
    sys.exit(1)
out = {"type": "result", "is_error": mode == "is_error", "result": "x", "total_cost_usd": 0.0123}
if mode == "ok":
    out["structured_output"] = {
        "explanation": "Pick seguro.",
        "choices": [{"champion_id": 3, "reason": "bom contra o inimigo"}],
    }
if mode == "invalid":
    out["structured_output"] = {"explanation": 1}
print(json.dumps(out))
"""


def ctx() -> AdvisorContext:
    stats = [
        ChampionStat(champion_id=c, games=5000, win_rate=wr)
        for c, wr in [(1, 0.54), (2, 0.52), (3, 0.50), (4, 0.49)]
    ]
    return AdvisorContext(
        action_type="pick",
        rank_input=RankInput("pick", frozenset({1, 2, 3, 4}), stats=stats, enemy_ids=[99]),
        champ_select_id="cs1",
        for_action_id=7,
        enemy_champion_ids=(99,),
    )


@pytest_asyncio.fixture
async def db() -> AsyncIterator[Database]:
    d = Database(":memory:")
    await d.open()
    yield d
    await d.close()


@pytest.fixture
def fake_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[list[str], Path]:
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLI, encoding="utf-8")
    log = tmp_path / "cli.json"
    monkeypatch.setenv("FAKE_CLI_LOG", str(log))
    return [sys.executable, str(script)], log


def make(db: Database, command: list[str], **cfg: float) -> Advisor:
    client = ClaudeCliAdvisorClient(command, "haiku")
    settings = AdvisorSettings(**cfg)
    return Advisor(client, SpendTracker(db, FakeClock(), 1.0), settings, model="claude-cli:haiku")


async def usage(db: Database) -> list[tuple[str, float]]:
    rows = await db.fetchall("SELECT outcome, cost_usd FROM llm_usage ORDER BY id")
    return [(r["outcome"], r["cost_usd"]) for r in rows]


@pytest.mark.asyncio
async def test_ok_usa_structured_output_e_custo_reportado(
    db: Database, fake_cli: tuple[list[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    monkeypatch.setenv("FAKE_CLI_MODE", "ok")
    res = await make(db, fake_cli[0]).suggest(ctx())
    assert not res.fallback_used
    assert res.suggestions.items[0].champion_id == 3
    assert res.suggestions.items[0].source == "advisor"
    assert await usage(db) == [("ok", 0.0123)]
    sent = json.loads(fake_cli[1].read_text(encoding="utf-8"))
    assert SYSTEM_PROMPT.strip() in sent["prompt"]  # prompt por stdin, nao por argumento
    assert sent["argv"][:4] == ["-p", "--model", "haiku", "--output-format"]
    assert "--json-schema" in sent["argv"] and "--no-session-persistence" in sent["argv"]
    assert not any(SYSTEM_PROMPT[:40] in a for a in sent["argv"])
    assert Path(sent["cwd"]).name.startswith("draftsage-claude-")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "reason"),
    [("is_error", "error"), ("garbage", "error"), ("invalid", "invalid_output")],
)
async def test_falhas_caem_no_ranqueador(
    db: Database,
    fake_cli: tuple[list[str], Path],
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    reason: str,
) -> None:
    monkeypatch.setenv("FAKE_CLI_MODE", mode)
    res = await make(db, fake_cli[0]).suggest(ctx())
    assert res.fallback_used and res.fallback_reason == reason
    assert {i.source for i in res.suggestions.items} == {"ranker"}


@pytest.mark.asyncio
async def test_timeout_mata_o_processo(
    db: Database, fake_cli: tuple[list[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CLI_MODE", "sleep")
    t0 = time.monotonic()
    res = await make(db, fake_cli[0], deadline_cap_s=1.5).suggest(ctx())
    assert time.monotonic() - t0 < 5
    assert res.fallback_used and res.fallback_reason == "timeout"
    assert [o for o, _ in await usage(db)] == ["timeout"]


@pytest.mark.asyncio
async def test_probe(
    db: Database, fake_cli: tuple[list[str], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CLI_MODE", "ok")
    res = await make(db, fake_cli[0]).probe()
    assert not res.fallback_used and res.explanation == "Pick seguro."
    assert res.model == "claude-cli:haiku"


def test_effective_backend() -> None:
    assert effective_backend("auto", True, True) == "api"
    assert effective_backend("auto", False, True) == "claude_cli"
    assert effective_backend("auto", False, False) is None
    assert effective_backend("api", False, True) is None
    assert effective_backend("claude_cli", True, False) is None
    assert effective_backend("claude_cli", True, True) == "claude_cli"
