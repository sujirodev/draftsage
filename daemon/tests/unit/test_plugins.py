# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Pasta de plugins, metadados, sinais de automacao e plugins.json (spec 06)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from draftsage.config.settings import Paths, Settings
from draftsage.plugins import PluginError, PluginsStore, inspect_plugin, scan_entries


def write(path: Path, text: str = "export {}") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_plugins(root: Path) -> None:
    write(
        root / "ahri-theme" / "index.js",
        "/**\n * @name Ahri Theme\n * @author nomi\n * @description Tema\n */\n"
        "import './theme.css'",
    )
    write(root / "ahri-theme" / "theme.css", "body{}")
    write(
        root / "auto" / "index.js",
        "import './lib/lcu.js'\nexport function load() {}",
    )
    write(
        root / "auto" / "lib" / "lcu.js",
        "fetch('/lol-matchmaking/v1/ready-check/accept', {method:'POST'})",
    )
    write(root / "remoto.js", "import x from 'https://cdn.jsdelivr.net/npm/x@latest'")
    write(root / "@autor" / "tema" / "index.js")
    write(root / "@default" / "x" / "index.js")
    write(root / "_off" / "index.js")
    write(root / "draftsage" / "index.js")
    write(root / "sem-index" / "main.js")


def store_for(tmp_path: Path, settings: Settings | None = None) -> PluginsStore:
    return PluginsStore(Paths(tmp_path / "data"), settings or Settings())


def test_scan_segue_as_regras_do_pengu(tmp_path: Path) -> None:
    make_plugins(tmp_path)
    assert scan_entries(tmp_path) == [
        "@autor/tema/index.js",
        "ahri-theme/index.js",
        "auto/index.js",
        "remoto.js",
    ]
    assert scan_entries(tmp_path / "nao-existe") == []


def test_inspect_le_jsdoc_e_marca_automacao_e_codigo_remoto(tmp_path: Path) -> None:
    make_plugins(tmp_path)
    theme = inspect_plugin(tmp_path, "ahri-theme/index.js")
    assert theme["name"] == "Ahri Theme"
    assert theme["author"] == "nomi"
    assert theme["automation"] == []
    assert theme["remote_code"] is False
    auto = inspect_plugin(tmp_path, "auto/index.js")
    assert auto["name"] == "auto"
    assert auto["automation"] == ["aceita partida"]
    assert inspect_plugin(tmp_path, "remoto.js")["remote_code"] is True


def test_tudo_desligado_por_padrao(tmp_path: Path) -> None:
    store = store_for(tmp_path)
    make_plugins(store.paths.root / "plugins")
    listing = store.list()
    assert listing["source"] == "draftsage"
    assert listing["dir_exists"] is True
    assert len(listing["plugins"]) == 4
    assert all(p["enabled"] is False for p in listing["plugins"])
    assert listing["restart_required"] is False
    assert not store.file.exists()


def test_ligar_desligar_grava_plugins_json(tmp_path: Path) -> None:
    store = store_for(tmp_path)
    make_plugins(store.paths.root / "plugins")
    info = store.set_enabled("AHRI-THEME/index.js", True, ack_risk=False)
    assert info["enabled"] is True
    data = json.loads(store.file.read_text(encoding="utf-8"))
    assert data["schema"] == 1
    assert data["enabled"] == ["ahri-theme/index.js"]
    assert data["plugins_dir"] == str(store.paths.root / "plugins")
    assert store.list()["restart_required"] is True
    store.set_enabled("ahri-theme/index.js", False, ack_risk=False)
    assert json.loads(store.file.read_text(encoding="utf-8"))["enabled"] == []


def test_automacao_exige_aceite(tmp_path: Path) -> None:
    store = store_for(tmp_path)
    make_plugins(store.paths.root / "plugins")
    with pytest.raises(PluginError) as e:
        store.set_enabled("auto/index.js", True, ack_risk=False)
    assert e.value.status == 409
    assert e.value.code == "risk_ack_required"
    assert store.set_enabled("auto/index.js", True, ack_risk=True)["enabled"] is True
    # Desligar nunca pede aceite.
    assert store.set_enabled("auto/index.js", False, ack_risk=False)["enabled"] is False


def test_plugin_inexistente_ou_painel_404(tmp_path: Path) -> None:
    store = store_for(tmp_path)
    make_plugins(store.paths.root / "plugins")
    for plugin_id in ("fantasma/index.js", "draftsage/index.js", "@default/x/index.js"):
        with pytest.raises(PluginError) as e:
            store.set_enabled(plugin_id, True, ack_risk=True)
        assert e.value.status == 404


def test_pasta_do_pengu_e_troca_de_fonte_desliga_tudo(tmp_path: Path) -> None:
    pengu = tmp_path / "PenguLoader" / "plugins"
    make_plugins(pengu)
    settings = Settings.model_validate({"panel": {"pengu_plugins_dir": str(pengu)}})
    store = store_for(tmp_path, settings)
    store.set_source("pengu")
    listing = store.list()
    assert listing["plugins_dir"] == str(pengu)
    # A pasta draftsage (nosso painel no Pengu) nunca aparece.
    assert "draftsage/index.js" not in [p["id"] for p in listing["plugins"]]
    store.set_enabled("ahri-theme/index.js", True, ack_risk=False)
    store.set_source("pengu")
    assert store.load()["enabled"] == ["ahri-theme/index.js"]
    store.set_source("draftsage")
    assert store.load() == {"schema": 1, "source": "draftsage", "enabled": []}


def test_status_da_ultima_sessao(tmp_path: Path) -> None:
    store = store_for(tmp_path)
    make_plugins(store.paths.root / "plugins")
    store.set_enabled("ahri-theme/index.js", True, ack_risk=False)
    store.set_enabled("remoto.js", True, ack_risk=False)
    write(
        store.status_file,
        json.dumps(
            {
                "schema": 1,
                "plugins": ["ahri-theme/index.js", "remoto.js"],
                "loaded": ["ahri-theme/index.js"],
                "failed": [{"entry": "remoto.js", "stage": "load", "error": "falhou"}],
            }
        ),
    )
    listing = store.list()
    by_id = {p["id"]: p for p in listing["plugins"]}
    assert by_id["ahri-theme/index.js"]["loaded"] is True
    assert by_id["remoto.js"]["error"] == "falhou"
    assert listing["restart_required"] is False


def test_plugins_json_corrompido_vale_como_vazio(tmp_path: Path) -> None:
    store = store_for(tmp_path)
    write(store.file, "{nao e json")
    assert store.load() == {"schema": 1, "source": "draftsage", "enabled": []}
