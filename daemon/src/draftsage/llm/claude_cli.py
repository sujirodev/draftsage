# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Backend `claude_cli` do advisor: usa o login do Claude Code do usuario (CLI local), sem chave.

Chamada headless sem shell, prompt por stdin, em diretorio temporario vazio, sem ferramentas,
sem sessao gravada e sem settings/MCP do usuario. A saida JSON traz `structured_output`
(validado aqui com o mesmo `AdvisorOutput` do backend api) e `total_cost_usd` (nocional na
assinatura; vai para o teto de gasto assim mesmo). O deadline e do `Advisor`: no cancelamento
o processo e morto.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from draftsage.llm.schemas import AdvisorOutput, AdvisorReply

CLI_MODELS = ("haiku", "sonnet", "opus")


class ClaudeCliError(Exception):
    """CLI saiu com erro, `is_error` ou JSON ilegivel: o advisor cai no ranqueador."""


def find_claude_cli(configured: str = "") -> str | None:
    """Caminho configurado (se existir) ou `claude` no PATH do processo."""
    if configured:
        return configured if Path(configured).is_file() else None
    return shutil.which("claude")


def _text(blocks: Any) -> str:
    if isinstance(blocks, str):
        return blocks
    return "\n".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))


def build_prompt(system: Sequence[Any], messages: Sequence[Any]) -> str:
    parts = [_text(system)]
    parts.extend(_text(m.get("content", "")) for m in messages)
    return "\n\n".join(p for p in parts if p)


def parse_output(raw: bytes, model: str) -> AdvisorReply:
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as e:
        raise ClaudeCliError("saida nao e JSON") from e
    if not isinstance(data, dict) or data.get("is_error"):
        raise ClaudeCliError("is_error")
    parsed: AdvisorOutput | None = None
    structured = data.get("structured_output")
    if structured is not None:
        try:
            parsed = AdvisorOutput.model_validate(structured)
        except ValidationError:
            parsed = None
    usage = data.get("usage") or {}
    cost = data.get("total_cost_usd")
    return AdvisorReply(
        parsed=parsed,
        stop_reason="end_turn" if parsed is not None else "invalid_output",
        model=f"claude-cli:{model}",
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        cache_read_tokens=int(usage.get("cache_read_input_tokens") or 0),
        cache_write_tokens=int(usage.get("cache_creation_input_tokens") or 0),
        cost_usd=float(cost) if isinstance(cost, (int, float)) else 0.0,
    )


class ClaudeCliAdvisorClient:
    """Implementa `AdvisorClient` sobre `claude -p`. `command` permite trocar o binario (testes)."""

    def __init__(self, command: Sequence[str], cli_model: str) -> None:
        self._command = list(command)
        self.cli_model = cli_model

    def argv(self) -> list[str]:
        schema = json.dumps(AdvisorOutput.model_json_schema(), separators=(",", ":"))
        return [
            *self._command,
            "-p",
            "--model",
            self.cli_model,
            "--output-format",
            "json",
            "--json-schema",
            schema,
            "--tools",
            "",
            "--no-session-persistence",
            "--setting-sources",
            "",
            "--strict-mcp-config",
        ]

    async def parse(
        self,
        *,
        model: str,
        system: Any,
        messages: Any,
        max_tokens: int,
    ) -> AdvisorReply:
        prompt = build_prompt(system, messages).encode("utf-8")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        with tempfile.TemporaryDirectory(prefix="draftsage-claude-") as cwd:
            proc = await asyncio.create_subprocess_exec(
                *self.argv(),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
                env=os.environ.copy(),
                creationflags=flags,
            )
            try:
                out, _err = await proc.communicate(prompt)
            except BaseException:  # timeout do Advisor (CancelledError) ou falha: mata o processo
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                raise
        if proc.returncode != 0 and not out:
            raise ClaudeCliError(f"saida {proc.returncode}")
        return parse_output(out, self.cli_model)

    async def check_model(self, model: str) -> None:
        return None
