# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from pathlib import Path

import pytest

from draftsage.__main__ import main
from draftsage.config.settings import Paths, load_settings
from draftsage.launcher import activation, autostart, user_setup
from tests.conftest import MemoryKeyring


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Instalacao falsa: ProgramData com boot e {app}\\versions\\<ver> com core e painel."""
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "pd"))
    boot = tmp_path / "pd" / "draftsage" / "draftsage-boot.dll"
    boot.parent.mkdir(parents=True)
    boot.write_bytes(b"MZ")
    ver = tmp_path / "app" / "versions" / "0.1.0"
    (ver / "panel").mkdir(parents=True)
    (ver / "draftsage-core.dll").write_bytes(b"MZ")
    (ver / "panel" / "index.js").write_text("export {}", encoding="utf-8")
    (ver / "panel" / "manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(user_setup, "version_dir", lambda: ver)
    monkeypatch.setattr(activation, "version_dir", lambda: ver)
    monkeypatch.setattr(autostart, "frozen", lambda: False)
    return ver


def test_classify_caminho_completo(install: Path) -> None:
    ours = activation.our_debugger()
    assert ours == f'rundll32 "{activation.boot_path()}", #6000'
    assert activation.classify(None) == "absent"
    assert activation.classify("  ") == "absent"
    assert activation.classify(ours.upper() + " ") == "ours"
    pengu = r'rundll32 "C:\Users\x\AppData\Local\PenguLoader\core.dll", #6000'
    assert activation.classify(pengu) == "foreign"
    assert activation.classify('rundll32 "C:\\outro\\draftsage-boot.dll", #6000') == "foreign"


def test_reg_add_escapa_aspas(install: Path) -> None:
    params = activation.reg_add_params()
    assert params.startswith('add "HKLM\\SOFTWARE\\Microsoft\\Windows NT\\')
    assert '/d "rundll32 \\"' in params
    assert params.endswith('#6000" /f /reg:64')


def test_activate_com_ifeo_nosso_grava_ponteiro_sem_uac(
    install: Path, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(activation, "read_debugger", activation.our_debugger)
    monkeypatch.setattr(activation, "run_elevated", lambda *a: pytest.fail("sem UAC"))
    (paths.runtime).mkdir(parents=True)
    (paths.runtime / "disabled").write_text("", encoding="utf-8")
    assert activation.activate(paths) == 0
    raw = activation.pointer_path(paths).read_bytes()
    assert raw == str(install).encode("utf-8")  # sem BOM e sem quebra de linha
    assert not (paths.runtime / "disabled").exists()
    assert activation.state(paths).active
    assert activation.deactivate(paths) == 0
    assert not activation.state(paths).active


def test_activate_recusa_debugger_de_terceiro(
    install: Path, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(activation, "read_debugger", lambda: 'rundll32 "C:\\p\\core.dll", #6000')
    assert activation.activate(paths) == activation.EXIT_FOREIGN_DEBUGGER
    assert not activation.pointer_path(paths).exists()


def test_activate_sem_ifeo_pede_uac(
    install: Path, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    reg: dict[str, str] = {}

    def fake_elevated(exe: str, params: str) -> int:
        assert exe.lower().endswith("reg.exe")
        reg["Debugger"] = activation.our_debugger()
        return 0

    monkeypatch.setattr(activation, "read_debugger", lambda: reg.get("Debugger"))
    monkeypatch.setattr(activation, "run_elevated", fake_elevated)
    assert activation.activate(paths) == 0
    assert reg

    def denied(exe: str, params: str) -> int:
        raise activation.UacDenied

    reg.clear()
    monkeypatch.setattr(activation, "run_elevated", denied)
    assert activation.activate(paths) == activation.EXIT_UAC_DENIED


def test_setup_user_fontes_desligadas_e_pengu(
    install: Path,
    paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    memory_keyring: MemoryKeyring,
) -> None:
    pengu = tmp_path / "PenguLoader"
    (pengu / "plugins").mkdir(parents=True)
    monkeypatch.setenv("DRAFTSAGE_PANEL__PENGU_PLUGINS_DIR", str(pengu / "plugins"))
    root = str(paths.root)
    args = ["--data-dir", root, "setup-user", "--mode", "pengu", "--sources", "off"]
    assert main([*args, "--autostart", "off"]) == 0
    s = load_settings(paths.config)
    assert not s.builds.sources.lolalytics and not s.builds.sources.opgg_mcp
    assert not s.matchup.sources.mobalytics
    assert s.system.mode == "pengu" and not s.system.autostart
    assert (pengu / "plugins" / "draftsage" / "index.js").is_file()

    memory_keyring.store[("draftsage", "anthropic_api_key")] = "sk-ant-x"
    assert main(["--data-dir", root, "uninstall-cleanup", "--purge"]) == 0
    assert memory_keyring.store == {}
    assert not (pengu / "plugins" / "draftsage").exists()
    assert not paths.root.exists()


def test_pengu_install_sem_pengu_sai_40(
    install: Path, paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DRAFTSAGE_PANEL__PENGU_PLUGINS_DIR", str(tmp_path / "nada" / "plugins"))
    assert main(["--data-dir", str(paths.root), "pengu-install"]) == 40
