# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Icone na bandeja (spec 04 RF-12) em Win32 puro via ctypes (decisao do T-03: sem pystray).

Roda numa thread propria com o laco de mensagens. Conversa com o daemon so pelo evento
nomeado de parada (Sair) e pelo config.toml (auto-start); o estado do client vem do psutil
(so nomes de processo) e o do injetor do IFEO e do ponteiro.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
from collections.abc import Callable
from ctypes import wintypes as w
from pathlib import Path

import psutil

from draftsage import __version__
from draftsage.config.settings import Paths, set_user_value
from draftsage.core.instance import signal_shutdown
from draftsage.launcher import activation, autostart, frozen
from draftsage.lcu.discovery import RIOT_CLIENT_INSTALLS
from draftsage.obs.logging import get_logger

log = get_logger(__name__)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_NULL = 0x0000
WM_TIMER = 0x0113
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
NIIF_INFO, NIIF_WARNING = 0x1, 0x2
MF_STRING, MF_GRAYED, MF_CHECKED, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x800
TPM_RIGHTBUTTON, TPM_NONOTIFY, TPM_RETURNCMD = 0x2, 0x80, 0x100
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
SM_CXSMICON = 49
IDI_APPLICATION = 32512
POLL_MS = 5000

ICON_FILE = Path(__file__).with_name("icon.ico")


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HICON),
        ("hCursor", w.HANDLE),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", w.DWORD),
        ("Data2", w.WORD),
        ("Data3", w.WORD),
        ("Data4", w.BYTE * 8),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("hWnd", w.HWND),
        ("uID", w.UINT),
        ("uFlags", w.UINT),
        ("uCallbackMessage", w.UINT),
        ("hIcon", w.HICON),
        ("szTip", w.WCHAR * 128),
        ("dwState", w.DWORD),
        ("dwStateMask", w.DWORD),
        ("szInfo", w.WCHAR * 256),
        ("uVersion", w.UINT),
        ("szInfoTitle", w.WCHAR * 64),
        ("dwInfoFlags", w.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", w.HICON),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", w.HWND),
        ("message", w.UINT),
        ("wParam", w.WPARAM),
        ("lParam", w.LPARAM),
        ("time", w.DWORD),
        ("pt", w.POINT),
        ("lPrivate", w.DWORD),
    ]


_u32 = ctypes.WinDLL("user32", use_last_error=True)
_s32 = ctypes.WinDLL("shell32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_u32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_u32.DefWindowProcW.restype = LRESULT
_u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
_u32.RegisterClassW.restype = w.ATOM
_u32.CreateWindowExW.argtypes = [
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID,
]  # fmt: skip
_u32.CreateWindowExW.restype = w.HWND
_u32.DestroyWindow.argtypes = [w.HWND]
_u32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_u32.GetMessageW.argtypes = [ctypes.POINTER(MSG), w.HWND, w.UINT, w.UINT]
_u32.GetMessageW.restype = ctypes.c_int
_u32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
_u32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
_u32.DispatchMessageW.restype = LRESULT
_u32.PostQuitMessage.argtypes = [ctypes.c_int]
_u32.RegisterWindowMessageW.argtypes = [w.LPCWSTR]
_u32.RegisterWindowMessageW.restype = w.UINT
_u32.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID]
_u32.SetTimer.restype = ctypes.c_size_t
_u32.CreatePopupMenu.restype = w.HMENU
_u32.AppendMenuW.argtypes = [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]
_u32.DestroyMenu.argtypes = [w.HMENU]
_u32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
_u32.SetForegroundWindow.argtypes = [w.HWND]
_u32.TrackPopupMenu.argtypes = [
    w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID,
]  # fmt: skip
_u32.TrackPopupMenu.restype = ctypes.c_int
_u32.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
_u32.LoadImageW.restype = w.HANDLE
_u32.LoadIconW.argtypes = [w.HINSTANCE, w.LPVOID]
_u32.LoadIconW.restype = w.HICON
_u32.GetSystemMetrics.argtypes = [ctypes.c_int]
_s32.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
_s32.Shell_NotifyIconW.restype = w.BOOL
_k32.GetModuleHandleW.argtypes = [w.LPCWSTR]
_k32.GetModuleHandleW.restype = w.HMODULE

# Ids do menu.
CMD_OPEN_CLIENT, CMD_INJECTOR, CMD_AUTOSTART, CMD_LOGS, CMD_QUIT = range(1, 6)


def client_state() -> str:
    """closed, riot_client ou lcux, so pelos nomes de processo (C-24)."""
    names = {(p.info.get("name") or "").lower() for p in psutil.process_iter(["name"])}
    if "leagueclientux.exe" in names:
        return "lcux"
    if names & {"riotclientservices.exe", "leagueclient.exe"}:
        return "riot_client"
    return "closed"


CLIENT_TEXT = {
    "closed": "Client: fechado",
    "riot_client": "Client: Riot Client aberto",
    "lcux": "Client: League aberto",
}


def injector_text(st: activation.InjectorState, mode: str) -> str:
    if st.ifeo == "foreign":
        return "Injetor: outro loader no registro (Pengu)" if mode != "pengu" else "Modo Pengu"
    return "Injetor: ligado" if st.active else "Injetor: desligado"


def riot_client_exe() -> str | None:
    try:
        data = json.loads(RIOT_CLIENT_INSTALLS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    exe = data.get("rc_default") or data.get("rc_live")
    return exe if isinstance(exe, str) and Path(exe).is_file() else None


class Tray:
    def __init__(self, paths: Paths, port: int, settings_mode: Callable[[], str]) -> None:
        self.paths = paths
        self.port = port
        self.mode = settings_mode
        self.hwnd: int | None = None
        self._thread: threading.Thread | None = None
        self._proc = WNDPROC(self._wndproc)
        self._client = "closed"
        self._taskbar_created = 0
        self._icon: int | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self.hwnd:
            _u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=3)

    # Laco da thread.
    def _run(self) -> None:
        try:
            hinst = _k32.GetModuleHandleW(None)
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = "draftsage-tray"
            _u32.RegisterClassW(ctypes.byref(wc))
            self.hwnd = _u32.CreateWindowExW(
                0, wc.lpszClassName, "draftsage", 0, 0, 0, 0, 0, None, None, hinst, None
            )
            self._taskbar_created = _u32.RegisterWindowMessageW("TaskbarCreated")
            size = _u32.GetSystemMetrics(SM_CXSMICON)
            self._icon = _u32.LoadImageW(
                None, str(ICON_FILE), IMAGE_ICON, size, size, LR_LOADFROMFILE
            ) or _u32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
            self._client = client_state()
            self._notify(NIM_ADD)
            _u32.SetTimer(self.hwnd, 1, POLL_MS, None)
            log.info("tray.start")
            msg = MSG()
            while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _u32.TranslateMessage(ctypes.byref(msg))
                _u32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            log.error("tray.failed", error=str(e))

    def _tooltip(self) -> str:
        st = activation.state(self.paths)
        text = f"draftsage {__version__}\n{CLIENT_TEXT[self._client]}\n"
        return (text + injector_text(st, self.mode()))[:127]

    def _notify(self, op: int, title: str = "", info: str = "", warn: bool = False) -> None:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(nid)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self._icon
        nid.szTip = self._tooltip()
        if info:
            nid.uFlags |= NIF_INFO
            nid.szInfo = info[:255]
            nid.szInfoTitle = title[:63]
            nid.dwInfoFlags = NIIF_WARNING if warn else NIIF_INFO
        _s32.Shell_NotifyIconW(op, ctypes.byref(nid))

    def balloon(self, title: str, info: str, warn: bool = False) -> None:
        self._notify(NIM_MODIFY, title, info, warn)

    def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        try:
            if msg == WM_TRAY and lparam in (WM_RBUTTONUP, WM_LBUTTONUP):
                self._menu()
                return 0
            if msg == WM_TIMER:
                state = client_state()
                if state != self._client:
                    log.info("tray.client_state", state=state)
                    self._client = state
                self._notify(NIM_MODIFY)
                return 0
            if msg == self._taskbar_created and msg:
                self._notify(NIM_ADD)
                return 0
            if msg == WM_CLOSE:
                _u32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self._notify(NIM_DELETE)
                _u32.PostQuitMessage(0)
                return 0
        except Exception as e:
            log.error("tray.event_failed", error=str(e))
        return int(_u32.DefWindowProcW(hwnd, msg, wparam, lparam))

    def _menu(self) -> None:
        st = activation.state(self.paths)
        menu = _u32.CreatePopupMenu()
        items: list[tuple[int, int, str]] = [
            (MF_GRAYED, 0, f"draftsage {__version__} (porta {self.port})"),
            (MF_GRAYED, 0, CLIENT_TEXT[self._client]),
            (MF_GRAYED, 0, injector_text(st, self.mode())),
            (MF_SEPARATOR, 0, ""),
            (MF_STRING, CMD_OPEN_CLIENT, "Abrir o League (painel)"),
            (MF_CHECKED if st.active else MF_STRING, CMD_INJECTOR, "Injetor ligado"),
            (
                (MF_CHECKED if autostart.enabled() else MF_STRING) | (0 if frozen() else MF_GRAYED),
                CMD_AUTOSTART,
                "Iniciar com o Windows",
            ),
            (MF_STRING, CMD_LOGS, "Abrir pasta de logs"),
            (MF_SEPARATOR, 0, ""),
            (MF_STRING, CMD_QUIT, "Sair"),
        ]
        for flags, cmd, text in items:
            _u32.AppendMenuW(menu, flags, cmd, text or None)
        pt = w.POINT()
        _u32.GetCursorPos(ctypes.byref(pt))
        _u32.SetForegroundWindow(self.hwnd)
        cmd = _u32.TrackPopupMenu(
            menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None
        )
        _u32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        _u32.DestroyMenu(menu)
        if cmd:
            self._command(cmd, st)

    def _command(self, cmd: int, st: activation.InjectorState) -> None:
        if cmd == CMD_QUIT:
            log.info("tray.quit")
            signal_shutdown()
        elif cmd == CMD_LOGS:
            self.paths.logs.mkdir(parents=True, exist_ok=True)
            os.startfile(self.paths.logs)  # noqa: S606
        elif cmd == CMD_OPEN_CLIENT:
            exe = riot_client_exe()
            if exe is None:
                self.balloon("draftsage", "Riot Client nao encontrado.", warn=True)
                return
            # Abre (ou traz para frente) o League; o painel aparece com o injetor ligado.
            subprocess.Popen(  # noqa: S603
                [exe, "--launch-product=league_of_legends", "--launch-patchline=live"]
            )
        elif cmd == CMD_AUTOSTART:
            on = not autostart.enabled()
            set_user_value(self.paths.config, "system.autostart", on)
            autostart.sync(on)
        elif cmd == CMD_INJECTOR:
            self._toggle_injector(st)
        self._notify(NIM_MODIFY)

    def _toggle_injector(self, st: activation.InjectorState) -> None:
        if st.active:
            activation.deactivate(self.paths)
            log.info("tray.injector", active=False)
            self.balloon("Injetor desligado", "O client abre sem o painel a partir da proxima vez.")
            return
        code = activation.activate(self.paths)
        log.info("tray.injector", active=code == 0, code=code)
        if code == 0:
            self.balloon(
                "Injetor ligado", "O painel aparece na proxima vez que o client do League abrir."
            )
        elif code == activation.EXIT_FOREIGN_DEBUGGER:
            self.balloon(
                "Injetor nao ligado",
                "Outro loader (Pengu) esta no registro. Rode o instalador do draftsage e "
                "escolha o injetor, ou use o modo Pengu.",
                warn=True,
            )
        elif code == activation.EXIT_UAC_DENIED:
            self.balloon("Injetor nao ligado", "Permissao de administrador negada.", warn=True)
        else:
            self.balloon("Injetor nao ligado", f"Falha ao ligar (codigo {code}).", warn=True)
