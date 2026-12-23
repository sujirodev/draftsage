# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from draftsage.config import migrations
from draftsage.config.migrations import MigrationError
from draftsage.config.settings import (
    ConfigError,
    Paths,
    Settings,
    atomic_write_text,
    default_config_path,
    load_settings,
    set_user_value,
)


def test_defaults_do_toml_batem_com_o_modelo() -> None:
    assert load_settings(None) == Settings()


def test_toml_padrao_tem_valores_da_spec() -> None:
    s = load_settings(None)
    assert s.api.host == "127.0.0.1"
    assert s.api.port == 48410
    assert s.api.cors_origin_regex == r"^https://127\.0\.0\.1:\d+$"
    assert s.features.auto_accept is False
    assert s.features.auto_ban is False
    assert s.features.auto_lock is False
    assert s.features.runes and s.features.spells and s.features.item_sets
    assert s.builds.sources.ugg is False
    assert s.system.mode == "none"


def test_usuario_sobrescreve_padrao_com_merge_profundo(paths: Paths) -> None:
    atomic_write_text(
        paths.config,
        "schema_version = 1\n[features]\nrunes = false\n[builds.sources]\nlolalytics = false\n",
    )
    s = load_settings(paths.config)
    assert s.features.runes is False
    assert s.features.spells is True
    assert s.builds.sources.lolalytics is False
    assert s.builds.sources.opgg_mcp is True


def test_env_vence_usuario(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    atomic_write_text(paths.config, "[api]\nport = 48411\n")
    monkeypatch.setenv("DRAFTSAGE_API__PORT", "48415")
    monkeypatch.setenv("DRAFTSAGE_FEATURES__READ_ONLY", "true")
    s = load_settings(paths.config)
    assert s.api.port == 48415
    assert s.features.read_only is True
    assert s.api.port_range == 10


def test_host_diferente_de_loopback_e_rejeitado(paths: Paths) -> None:
    atomic_write_text(paths.config, '[api]\nhost = "0.0.0.0"\n')
    with pytest.raises(ConfigError):
        load_settings(paths.config)


def test_chave_desconhecida_e_rejeitada(paths: Paths) -> None:
    atomic_write_text(paths.config, "[features]\nauto_dodge = true\n")
    with pytest.raises(ConfigError):
        load_settings(paths.config)


def test_toml_quebrado_vira_config_error(paths: Paths) -> None:
    atomic_write_text(paths.config, "[api\nport = 1\n")
    with pytest.raises(ConfigError):
        load_settings(paths.config)


def test_set_user_value_grava_e_valida(paths: Paths) -> None:
    s = set_user_value(paths.config, "features.spells_opts.flash_on", "F")
    assert s.features.spells_opts.flash_on == "F"
    data = tomllib.loads(paths.config.read_text(encoding="utf-8"))
    assert data == {"schema_version": 1, "features": {"spells_opts": {"flash_on": "F"}}}


def test_set_user_value_invalido_nao_grava(paths: Paths) -> None:
    set_user_value(paths.config, "api.port", 48412)
    before = paths.config.read_text(encoding="utf-8")
    with pytest.raises(ConfigError):
        set_user_value(paths.config, "api.port", 10)
    assert paths.config.read_text(encoding="utf-8") == before


def test_escrita_atomica_nao_deixa_temporario(tmp_path: Path) -> None:
    target = tmp_path / "x" / "a.txt"
    atomic_write_text(target, "um")
    atomic_write_text(target, "dois")
    assert target.read_text(encoding="utf-8") == "dois"
    assert [p.name for p in target.parent.iterdir()] == ["a.txt"]


def test_schema_mais_novo_falha(paths: Paths) -> None:
    atomic_write_text(paths.config, "schema_version = 99\n")
    with pytest.raises(MigrationError):
        load_settings(paths.config)


def test_migracao_aplica_e_regrava(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    def v1_to_v2(d: dict[str, object]) -> dict[str, object]:
        d = dict(d)
        d["features"] = {"runes": False}
        return d

    monkeypatch.setattr(migrations, "CURRENT_SCHEMA_VERSION", 2)
    monkeypatch.setattr(migrations, "MIGRATIONS", {1: v1_to_v2})
    atomic_write_text(paths.config, "schema_version = 1\n")
    data, changed = migrations.migrate({"schema_version": 1})
    assert changed and data["schema_version"] == 2
    from draftsage.config.settings import read_user_config

    assert read_user_config(paths.config)["schema_version"] == 2
    assert tomllib.loads(paths.config.read_text(encoding="utf-8"))["features"] == {"runes": False}


def test_paths_padrao_em_localappdata() -> None:
    import os

    p = Paths.default()
    assert p.root == Path(os.environ["LOCALAPPDATA"]) / "draftsage"
    assert p.bridge.name == "bridge.json"
    assert p.logs == p.root / "logs"


def test_default_config_existe() -> None:
    assert default_config_path().is_file()
