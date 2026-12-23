# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Config: config.default.toml + config.toml do usuario + env DRAFTSAGE_ (spec 01 secao 7)."""

from __future__ import annotations

import copy
import os
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import platformdirs
import tomli_w
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from draftsage.config.migrations import migrate

APP_NAME = "draftsage"


class ConfigError(Exception):
    """Config invalida (codigo de saida 3)."""


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiSettings(_Section):
    host: Literal["127.0.0.1"] = "127.0.0.1"
    port: int = Field(48410, ge=1024, le=65535)
    port_range: int = Field(10, ge=1, le=100)
    cors_origin_regex: str = r"^https://127\.0\.0\.1:\d+$"


class LcuSettings(_Section):
    discovery_interval_s: float = Field(3, gt=0)
    min_request_interval_ms: int = Field(50, ge=0)
    wamp_max_message_bytes: int = Field(8388608, ge=65536)
    wamp_keepalive_s: float = Field(20, ge=0)
    league_dir: str = ""


class AutoAcceptOpts(_Section):
    """Atraso sorteado (uniforme) entre min e max, sempre antes do fim do ready-check."""

    min_delay_ms: int = Field(1500, ge=0, le=12000)
    max_delay_ms: int = Field(4500, ge=0, le=12000)
    safety_margin_ms: int = Field(2000, ge=0, le=12000)

    @model_validator(mode="after")
    def _ordem(self) -> AutoAcceptOpts:
        if self.max_delay_ms < self.min_delay_ms:
            raise ValueError("max_delay_ms menor que min_delay_ms")
        return self


class AutoAcceptInvitesOpts(_Section):
    """Convites de amigos marcados (AJ-26): puuids, filas permitidas e atraso sorteado."""

    friends: list[str] = Field(default_factory=list)  # puuid, nunca o nome
    allow_leave_party: bool = False  # aceitar mesmo num lobby com outras pessoas
    allowed_queues: list[int] = Field(default_factory=list)  # vazio = qualquer fila
    min_delay_ms: int = Field(1500, ge=0, le=12000)
    max_delay_ms: int = Field(4500, ge=0, le=12000)

    @model_validator(mode="after")
    def _ordem(self) -> AutoAcceptInvitesOpts:
        if self.max_delay_ms < self.min_delay_ms:
            raise ValueError("max_delay_ms menor que min_delay_ms")
        return self


class PickBanAutoOpts(_Section):
    ban_priority: list[int] = Field(default_factory=list)
    pick_priority: dict[str, list[int]] = Field(default_factory=dict)
    act_before_end_ms: int = Field(5000, ge=0)


class SpellsOpts(_Section):
    flash_on: Literal["D", "F"] = "D"


class FeaturesSettings(_Section):
    read_only: bool = False
    auto_import: bool = True
    runes: bool = True
    spells: bool = True
    item_sets: bool = True
    pick_ban_suggest: bool = True
    hover_on_click: bool = True
    matchup: bool = True
    advisor: bool = False
    auto_accept: bool = False
    auto_ban: bool = False
    auto_lock: bool = False
    auto_accept_invites: bool = False
    auto_accept_opts: AutoAcceptOpts = Field(default_factory=AutoAcceptOpts)
    auto_accept_invites_opts: AutoAcceptInvitesOpts = Field(default_factory=AutoAcceptInvitesOpts)
    pick_ban_auto_opts: PickBanAutoOpts = Field(default_factory=PickBanAutoOpts)
    spells_opts: SpellsOpts = Field(default_factory=SpellsOpts)


class ModeFeatures(_Section):
    """Toggles de um modo (AJ-25). Valem junto com o toggle global da funcao e com a matriz
    de `core/modes.SUPPORTED`: funcao fora da matriz fica inativa no modo mesmo ligada aqui."""

    runes: bool = True
    spells: bool = True
    item_sets: bool = True
    auto_import: bool = True
    pick_ban_suggest: bool = True
    hover_on_click: bool = True
    matchup: bool = True
    advisor: bool = True
    auto_accept: bool = True
    auto_ban: bool = True
    auto_lock: bool = True


class ModesSettings(_Section):
    """Secao [modes] (spec 01 secao 7, AJ-25): toggles por modo de jogo."""

    rift: ModeFeatures = Field(default_factory=ModeFeatures)
    aram: ModeFeatures = Field(default_factory=ModeFeatures)
    arena: ModeFeatures = Field(default_factory=ModeFeatures)
    outro: ModeFeatures = Field(default_factory=ModeFeatures)


class BuildSources(_Section):
    opgg_mcp: bool = True
    lolalytics: bool = True
    mobalytics: bool = True
    ugg: bool = False


class BuildsSettings(_Section):
    tier: str = "emerald_plus"
    min_games: int = Field(200, ge=0)
    cache_ttl_h: float = Field(12, ge=0)
    timeout_s: float = Field(8, gt=0)
    user_agent: str = "draftsage/<versao> (+uso pessoal)"
    sources: BuildSources = Field(default_factory=BuildSources)


class MatchupSources(_Section):
    lolalytics: bool = True
    opgg_mcp: bool = True
    mobalytics: bool = True


class MatchupSettings(_Section):
    """Secao [matchup] (spec 05 secao 7). Reusa de [builds]: tier, min_games, timeout_s."""

    sources: MatchupSources = Field(default_factory=MatchupSources)
    general_fallback: bool = True
    complement_runes_opgg: bool = True
    lolalytics_host: str = Field("a3", pattern=r"^a\d+$")
    debounce_ms: int = Field(250, ge=0)
    eps: float = Field(0.01, gt=0)
    hover_weight: float = Field(0.6, ge=0, le=1)
    use_enemy_spells: bool = False
    confidence_min: float = Field(0.5, ge=0, le=1)
    lane_min_p: float = Field(0.1, ge=0, le=1)  # fracao minima da rota para sugerir o campeao
    prefetch_min_p: float = Field(0.25, ge=0, le=1)
    min_games_option: int = Field(50, ge=0)
    shrink_k: float = Field(100, ge=0)
    max_rune_options: int = Field(4, ge=1)
    max_alternatives: int = Field(3, ge=0)
    cache_ttl_h: float = Field(12, ge=0)
    prior_ttl_h: float = Field(24, ge=0)
    negative_ttl_min: float = Field(30, ge=0)


class AdvisorSettings(_Section):
    model: str = "claude-opus-5-5"
    effort: str = "low"
    timeout_s: float = Field(6, gt=0)
    max_retries: int = Field(1, ge=0)
    deadline_cap_s: float = Field(8, gt=0)
    daily_cap_usd: float = Field(1.0, ge=0)
    max_tokens: int = Field(1024, ge=1)
    backend: Literal["auto", "claude_cli", "api"] = "auto"
    cli_model: Literal["haiku", "sonnet", "opus"] = "haiku"
    cli_path: str = ""


class PanelSettings(_Section):
    pengu_plugins_dir: str = ""


class LoggingSettings(_Section):
    level: Literal["debug", "info", "warning", "error"] = "info"
    retention_files: int = Field(5, ge=0)
    max_file_mb: float = Field(5, gt=0)


class SystemSettings(_Section):
    """Secao da etapa 4 (spec 04 secao 7); declarada aqui para validar o arquivo unico."""

    autostart: bool = True
    start_minimized: bool = True
    mode: Literal["none", "pengu", "injector"] = "none"
    update_channel: Literal["stable", "beta"] = "stable"
    update_check: bool = True
    update_check_interval_h: float = Field(6, gt=0)
    update_auto_download: bool = True
    update_apply_on_client_exit: bool = False
    poll_idle_s: float = Field(5.0, gt=0)
    poll_active_s: float = Field(1.0, gt=0)
    honor_kill_switch: bool = True
    diag_include_config: bool = True


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DRAFTSAGE_", env_nested_delimiter="__", extra="forbid"
    )

    schema_version: int = 1
    api: ApiSettings = Field(default_factory=ApiSettings)
    lcu: LcuSettings = Field(default_factory=LcuSettings)
    features: FeaturesSettings = Field(default_factory=FeaturesSettings)
    modes: ModesSettings = Field(default_factory=ModesSettings)
    builds: BuildsSettings = Field(default_factory=BuildsSettings)
    matchup: MatchupSettings = Field(default_factory=MatchupSettings)
    advisor: AdvisorSettings = Field(default_factory=AdvisorSettings)
    panel: PanelSettings = Field(default_factory=PanelSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    system: SystemSettings = Field(default_factory=SystemSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Env vence; os TOML (padrao + usuario, ja mesclados) entram como init.
        return (env_settings, init_settings)


@dataclass(frozen=True)
class Paths:
    """Pastas por usuario (00-visao-geral C-03)."""

    root: Path

    @classmethod
    def default(cls) -> Paths:
        return cls(Path(platformdirs.user_data_dir(APP_NAME, appauthor=False)))

    @property
    def config(self) -> Path:
        return self.root / "config.toml"

    @property
    def bridge(self) -> Path:
        return self.root / "bridge.json"

    @property
    def token(self) -> Path:
        return self.root / "token"

    @property
    def state_db(self) -> Path:
        return self.root / "state.db"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def runtime(self) -> Path:
        return self.root / "runtime"


def default_config_path() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "config.default.toml"
    return Path(__file__).resolve().parents[3] / "config.default.toml"


def atomic_write_text(path: Path, text: str) -> None:
    """Grava em temp na mesma pasta e troca com os.replace (00-visao-geral C-00)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"TOML invalido em {path}: {e}") from e


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def read_user_config(path: Path) -> dict[str, Any]:
    """Le o config.toml do usuario, aplicando migracoes (e regravando se migrou)."""
    if not path.exists():
        return {}
    data = _read_toml(path)
    migrated, changed = migrate(data)
    if changed:
        write_user_config(path, migrated)
    return migrated


def write_user_config(path: Path, data: dict[str, Any]) -> None:
    atomic_write_text(path, tomli_w.dumps(data))


def load_settings(user_config: Path | None, default_config: Path | None = None) -> Settings:
    defaults = _read_toml(default_config or default_config_path())
    user = read_user_config(user_config) if user_config else {}
    try:
        return Settings(**deep_merge(defaults, user))
    except ValidationError as e:
        raise ConfigError(str(e)) from e


def set_user_value(
    path: Path, dotted_key: str, value: Any, default_config: Path | None = None
) -> Settings:
    """Altera uma chave no config.toml do usuario, validando antes de gravar."""
    user = read_user_config(path)
    user.setdefault("schema_version", Settings().schema_version)
    node = user
    *parents, leaf = dotted_key.split(".")
    for p in parents:
        child = node.setdefault(p, {})
        if not isinstance(child, dict):
            raise ConfigError(f"chave {dotted_key} invalida")
        node = child
    node[leaf] = value
    defaults = _read_toml(default_config or default_config_path())
    try:
        settings = Settings(**deep_merge(defaults, user))
    except ValidationError as e:
        raise ConfigError(str(e)) from e
    write_user_config(path, user)
    return settings
