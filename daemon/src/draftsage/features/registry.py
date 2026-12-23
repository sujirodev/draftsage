# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Registry de features: toggles do config.toml, ack de risco (RF-10) e bloqueio KR (RF-11)."""

from __future__ import annotations

import asyncio
from typing import Any

import structlog

from draftsage import __version__
from draftsage.config.settings import FeaturesSettings, set_user_value
from draftsage.core.events import ConfigChanged
from draftsage.core.modes import ALL_FEATURES, MODES, effective, supported
from draftsage.core.supervisor import Context
from draftsage.features.base import AUTOMATIONS, FEATURES, FeatureSpec
from draftsage.storage.db import Database

log = structlog.stdlib.get_logger(__name__)

ACK_TEXT_VERSION = 1  # 00-visao-geral C-26
_SPECS = {f.id: f for f in FEATURES}
_DEFAULTS = FeaturesSettings()


class FeatureError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class Registry:
    def __init__(self, ctx: Context, db: Database | None = None) -> None:
        self.ctx = ctx
        self.db = db
        self.key_status = "missing"
        # Chave (api) ou CLI do Claude Code (claude_cli); None ate o advisor configurar (AJ-17).
        self.advisor_available: bool | None = None
        self._acks: dict[str, dict[str, Any]] = {}

    async def load(self) -> None:
        """Le os acks gravados (o mais recente por feature)."""
        if self.db is None:
            return
        rows = await self.db.fetchall(
            "SELECT feature, ack_text_version, acked_at FROM risk_acks ORDER BY id"
        )
        for r in rows:
            self._acks[r["feature"]] = {
                "text_version": int(r["ack_text_version"]),
                "acked_at": r["acked_at"],
            }

    def enabled(self, fid: str) -> bool:
        return bool(getattr(self.ctx.settings.features, fid))

    def blocked_reason(self, fid: str) -> str | None:
        spec = _SPECS[fid]
        if spec.risk == "automation" and self.ctx.state.snapshot.connection.region == "KR":
            return "region_kr"
        if spec.requires == "anthropic_api_key" and self.advisor_available is False:
            return "no_api_key"  # nome mantido no contrato: sem chave e sem CLI
        return None

    def has_ack(self, fid: str) -> bool:
        ack = self._acks.get(fid)
        return ack is not None and ack["text_version"] == ACK_TEXT_VERSION

    def active(self, fid: str) -> bool:
        """Ligada, sem bloqueio e, se for automacao, com ack valido."""
        if not self.enabled(fid) or self.blocked_reason(fid) is not None:
            return False
        return _SPECS[fid].risk != "automation" or self.has_ack(fid)

    def mode_enabled(self, fid: str, mode: object) -> bool:
        """Funcao aplicavel ao modo (matriz) e ligada no toggle do modo (AJ-25)."""
        m = effective(mode)
        return supported(fid, m) and bool(getattr(getattr(self.ctx.settings.modes, m), fid, True))

    def active_in(self, fid: str, mode: object) -> bool:
        """`active` e, alem disso, valida no modo de jogo (None = Summoner's Rift)."""
        return self.active(fid) and self.mode_enabled(fid, mode)

    def automation(self) -> frozenset[str]:
        return frozenset(f for f in AUTOMATIONS if self.active(f))

    def describe(self, fid: str) -> dict[str, Any]:
        spec: FeatureSpec = _SPECS[fid]
        return {
            "id": fid,
            "enabled": self.enabled(fid),
            "default_enabled": bool(getattr(_DEFAULTS, fid)),
            "risk": spec.risk,
            "requires": spec.requires,
            "blocked_reason": self.blocked_reason(fid),
            "ack": self._acks.get(fid) if spec.risk == "automation" else None,
            # Toggles por modo (AJ-25); funcoes fora da matriz (convites) nao tem.
            "modes": {
                m: {"supported": supported(fid, m), "enabled": self.mode_enabled(fid, m)}
                for m in MODES
            }
            if fid in ALL_FEATURES
            else None,
        }

    def list(self) -> list[dict[str, Any]]:
        return [self.describe(f.id) for f in FEATURES]

    async def publish(self) -> None:
        await self.ctx.state.set_slice("features", self.list())

    async def set(
        self, fid: str, enabled: bool, ack_risk: bool = False, ack_text_version: int | None = None
    ) -> dict[str, Any]:
        spec = _SPECS.get(fid)
        if spec is None:
            raise FeatureError(404, "not_found", f"Funcao desconhecida: {fid}.")
        if enabled and self.blocked_reason(fid) == "region_kr":
            raise FeatureError(423, "feature_blocked", "Automacoes bloqueadas na regiao KR.")
        if enabled and spec.risk == "automation":
            if not ack_risk or ack_text_version != ACK_TEXT_VERSION:
                raise FeatureError(
                    409, "risk_ack_required", "Ligar esta automacao exige aceitar o aviso de risco."
                )
            await self._record_ack(fid)
        await self.set_config(f"features.{fid}", enabled)
        await self.publish()
        return self.describe(fid)

    async def _record_ack(self, fid: str) -> None:
        now = self.ctx.clock.now().isoformat()
        if self.db is not None:
            await self.db.execute(
                "INSERT INTO risk_acks (feature, ack_text_version, app_version, acked_at) "
                "VALUES (?, ?, ?, ?)",
                (fid, str(ACK_TEXT_VERSION), __version__, now),
            )
        self._acks[fid] = {"text_version": ACK_TEXT_VERSION, "acked_at": now}
        log.info("features.risk_ack", feature=fid, text_version=ACK_TEXT_VERSION)

    async def set_config(self, dotted: str, value: Any) -> None:
        """Grava uma chave no config.toml do usuario e atualiza as settings em memoria."""
        new = await asyncio.to_thread(set_user_value, self.ctx.paths.config, dotted, value)
        section = dotted.split(".", 1)[0]
        self.ctx.settings = self.ctx.settings.model_copy(update={section: getattr(new, section)})
        await self.ctx.bus.publish(ConfigChanged(keys=[dotted]))
