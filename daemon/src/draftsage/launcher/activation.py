# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
r"""Ativacao do injetor (spec 04 RF-06 a RF-09; 00-visao-geral C-04 e C-05).

O IFEO e lido por winreg (vista de 64 bits) e so e gravado por reg.exe elevado, num unico
prompt UAC, e so quando o valor nao existe. Debugger de terceiros (ex.: Pengu): recusa
(codigo 20), nunca sobrescreve; quem troca o Pengu pelo nosso boot e o instalador, que guarda
o valor anterior em HKLM\SOFTWARE\draftsage\IfeoBackup para a desinstalacao restaurar.
O ponteiro `runtime\active` e por usuario e nao precisa de admin.
"""

from __future__ import annotations

import ctypes
import os
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from draftsage.config.settings import Paths, atomic_write_text
from draftsage.launcher import version_dir

IFEO_KEY = (
    r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
    r"\LeagueClientUx.exe"
)
CORE_DLL = "draftsage-core.dll"
BOOT_REL = Path("draftsage") / "draftsage-boot.dll"

EXIT_UAC_DENIED = 10
EXIT_ELEVATED_FAILED = 11
EXIT_BOOT_MISSING = 12
EXIT_POINTER = 13
EXIT_FOREIGN_DEBUGGER = 20

Ifeo = Literal["absent", "ours", "foreign"]


def boot_path() -> Path:
    return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / BOOT_REL


def our_debugger() -> str:
    return f'rundll32 "{boot_path()}", #6000'


def read_debugger() -> str | None:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, IFEO_KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        ) as k:
            value, _ = winreg.QueryValueEx(k, "Debugger")
    except OSError:
        return None
    return str(value) if value else None


def classify(value: str | None) -> Ifeo:
    """Compara o caminho completo, sem diferenciar maiusculas (C-04)."""
    if not value or not value.strip():
        return "absent"
    return "ours" if value.strip().lower() == our_debugger().lower() else "foreign"


def pointer_path(paths: Paths) -> Path:
    return paths.runtime / "active"


@dataclass(frozen=True)
class InjectorState:
    ifeo: Ifeo
    pointer: bool

    @property
    def active(self) -> bool:
        return self.ifeo == "ours" and self.pointer


def state(paths: Paths) -> InjectorState:
    return InjectorState(classify(read_debugger()), pointer_path(paths).is_file())


def write_pointer(paths: Paths, target: Path) -> None:
    """Uma linha, UTF-8 sem BOM, caminho absoluto da pasta da versao (C-05)."""
    atomic_write_text(pointer_path(paths), str(target))
    (paths.runtime / "disabled").unlink(missing_ok=True)
    (paths.runtime / "boot-state.json").unlink(missing_ok=True)


def deactivate(paths: Paths) -> int:
    """So apaga o ponteiro: o boot deixa o client abrir limpo (RF-09, sem UAC)."""
    try:
        pointer_path(paths).unlink(missing_ok=True)
    except OSError:
        return EXIT_POINTER
    return 0


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIcon", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


_SEE_MASK_NOCLOSEPROCESS = 0x40
_SEE_MASK_NO_CONSOLE = 0x8000
_ERROR_CANCELLED = 1223
_INFINITE = 0xFFFFFFFF


class UacDenied(Exception):
    pass


def run_elevated(exe: str, params: str) -> int:
    """ShellExecuteEx com verbo runas; espera e devolve o codigo de saida."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_NO_CONSOLE
    info.lpVerb = "runas"
    info.lpFile = exe
    info.lpParameters = params
    info.nShow = 0
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.get_last_error()
        if err == _ERROR_CANCELLED:
            raise UacDenied
        raise ctypes.WinError(err)
    try:
        k32.WaitForSingleObject(info.hProcess, _INFINITE)
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return int(code.value)
    finally:
        k32.CloseHandle(info.hProcess)


def reg_add_params() -> str:
    r"""Parametros do reg.exe (aspas internas escapadas com \")."""
    value = our_debugger().replace('"', r"\"")
    return f'add "HKLM\\{IFEO_KEY}" /v Debugger /t REG_SZ /d "{value}" /f /reg:64'


def activate(paths: Paths, target: Path | None = None) -> int:
    """Liga o injetor para este usuario; UAC so se o IFEO ainda nao existe."""
    target = target or version_dir()
    if not boot_path().is_file() or not (target / CORE_DLL).is_file():
        return EXIT_BOOT_MISSING
    ifeo = classify(read_debugger())
    if ifeo == "foreign":
        return EXIT_FOREIGN_DEBUGGER
    if ifeo == "absent":
        system32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
        try:
            code = run_elevated(str(system32 / "reg.exe"), reg_add_params())
        except UacDenied:
            return EXIT_UAC_DENIED
        except OSError:
            return EXIT_ELEVATED_FAILED
        if code != 0 or classify(read_debugger()) != "ours":
            return EXIT_ELEVATED_FAILED
    try:
        write_pointer(paths, target)
    except OSError:
        return EXIT_POINTER
    return 0
