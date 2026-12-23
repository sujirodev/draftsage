# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# -*- mode: python ; coding: utf-8 -*-
# PyInstaller onedir do daemon (spec 04 secao 6). Dois executaveis no mesmo _internal\:
#   draftsage.exe      sem console: daemon, bandeja, HKCU Run e atalho do menu Iniciar
#   draftsage-cli.exe  com console: comandos (setup-user, stop, activate, self-test...)
# Uso (na pasta daemon): uv run --frozen pyinstaller --noconfirm draftsage.spec
# Sem --uac-admin (spec 04 RNF-01). VERSIONINFO com ProductName "draftsage" e a versao do
# pyproject, exigencia de metadados da SignPath.
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH)
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
NUMS = tuple(int(x) for x in VERSION.split(".")) + (0,)
ICON = ROOT / "src" / "draftsage" / "launcher" / "icon.ico"


def version_info(name: str, description: str) -> VSVersionInfo:
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMS, prodvers=NUMS),
        kids=[
            StringFileInfo([
                StringTable("041604B0", [
                    StringStruct("CompanyName", "draftsage"),
                    StringStruct("FileDescription", description),
                    StringStruct("FileVersion", VERSION),
                    StringStruct("InternalName", name),
                    StringStruct("LegalCopyright", "Copyright (C) 2026 Matheus Alves. GPL-3.0-only"),
                    StringStruct("OriginalFilename", f"{name}.exe"),
                    StringStruct("ProductName", "draftsage"),
                    StringStruct("ProductVersion", VERSION),
                ])
            ]),
            VarFileInfo([VarStruct("Translation", [0x0416, 1200])]),
        ],
    )


hiddenimports = (
    collect_submodules("draftsage")
    + collect_submodules("uvicorn")
    + collect_submodules("keyring.backends")
)
datas = (
    [(str(ROOT / "config.default.toml"), ".")]
    + collect_data_files("draftsage", includes=["**/*.pem", "**/*.NOTICE", "**/*.sql", "**/*.ico"])
    + collect_data_files("anthropic")
    + copy_metadata("keyring")
    + copy_metadata("anthropic")
    + copy_metadata("mcp")
)

a = Analysis(
    [str(ROOT / "src" / "draftsage" / "__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "mypy", "PyInstaller"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

common = dict(
    exclude_binaries=True,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    icon=str(ICON),
)
gui = EXE(
    pyz, a.scripts, [], name="draftsage", console=False,
    version=version_info("draftsage", "draftsage (daemon e bandeja)"), **common,
)
cli = EXE(
    pyz, a.scripts, [], name="draftsage-cli", console=True,
    version=version_info("draftsage-cli", "draftsage (linha de comando)"), **common,
)
coll = COLLECT(gui, cli, a.binaries, a.datas, strip=False, upx=False, name="draftsage")
