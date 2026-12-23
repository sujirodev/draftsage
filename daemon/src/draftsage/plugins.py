# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Plugins da comunidade do Pengu no injetor (spec 06): pasta, plugins.json e toggles.

O daemon so lista a pasta e grava `%LOCALAPPDATA%\\draftsage\\plugins.json`; quem carrega e
o core (renderer e host `https://plugins/`), que le esse arquivo no proximo reinicio da UX.
Todos os plugins comecam desligados. Os que automatizam acoes no client exigem aceite.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Literal

from draftsage.config.settings import Paths, Settings, atomic_write_text

Source = Literal["draftsage", "pengu"]

SCHEMA = 1
PANEL_DIR = "draftsage"  # nosso painel publicado como plugin do Pengu (C-19); nunca listado
MAX_FILES = 400
MAX_FILE_BYTES = 2 * 1024 * 1024
HEADER_BYTES = 4096

# Trechos que indicam automacao de acoes no client (aviso, nao bloqueio; spec 06 secao 7).
AUTOMATION_HINTS: dict[str, str] = {
    "/lol-matchmaking/v1/ready-check/accept": "aceita partida",
    "/lol-matchmaking/v1/search": "entra na fila",
    "/lol-champ-select/v1/session/actions": "pick, ban ou trava na champ select",
    "/lol-lobby/v2/lobby/invitations": "envia convites",
    "/lol-honor-v2/v1/honor-player": "honra jogadores",
    "/lol-honor/v1/honor": "honra jogadores",
    "/process-control/v1/process/quit": "fecha o client",
}
REMOTE_HINTS = ("cdn.jsdelivr.net", "unpkg.com", "esm.sh", "raw.githubusercontent.com")
_META = re.compile(r"@(name|author|description|link|version)[ \t]+([^\r\n*]+)")


class PluginError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def pengu_plugins_dir(settings: Settings) -> Path | None:
    if settings.panel.pengu_plugins_dir:
        return Path(settings.panel.pengu_plugins_dir)
    local = os.environ.get("LOCALAPPDATA", "")
    return Path(local) / "PenguLoader" / "plugins" if local else None


def _hidden(name: str) -> bool:
    return not name or name[0] in "_."


def scan_entries(root: Path) -> list[str]:
    """Mesmas regras do core e do Pengu: x.js, x/index.js, @autor/x/index.js."""
    if not root.is_dir():
        return []
    out: list[str] = []
    for item in root.iterdir():
        name = item.name
        if _hidden(name) or name.lower() == PANEL_DIR:
            continue
        if item.is_dir():
            if name.startswith("@"):
                if name.lower() == "@default":
                    continue
                for sub in item.iterdir():
                    if not _hidden(sub.name) and (sub / "index.js").is_file():
                        out.append(f"{name}/{sub.name}/index.js")
            elif (item / "index.js").is_file():
                out.append(f"{name}/index.js")
        elif item.is_file() and item.suffix.lower() == ".js":
            out.append(name)
    return sorted(out, key=str.lower)


def _read_head(path: Path, size: int) -> str:
    try:
        with path.open("rb") as f:
            return f.read(size).decode("utf-8", "replace")
    except OSError:
        return ""


def _plugin_files(root: Path, entry: str) -> list[Path]:
    path = root / entry
    if "/" not in entry:
        return [path]
    files: list[Path] = []
    for p in path.parent.rglob("*"):
        if len(files) >= MAX_FILES:
            break
        if "node_modules" in p.parts or not p.is_file():
            continue
        if p.suffix.lower() in (".js", ".mjs", ".cjs", ".ts"):
            files.append(p)
    return files


def inspect_plugin(root: Path, entry: str) -> dict[str, Any]:
    """Metadados do cabecalho JSDoc e sinais de automacao/codigo remoto."""
    meta = {k: v.strip() for k, v in _META.findall(_read_head(root / entry, HEADER_BYTES))}
    automation: set[str] = set()
    remote = False
    for f in _plugin_files(root, entry):
        try:
            if f.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        text = _read_head(f, MAX_FILE_BYTES).lower()
        automation.update(label for hint, label in AUTOMATION_HINTS.items() if hint in text)
        remote = remote or any(h in text for h in REMOTE_HINTS) or "new function(" in text
    folder = entry.rsplit("/", 1)[0] if "/" in entry else entry.removesuffix(".js")
    return {
        "id": entry,
        "name": meta.get("name", folder),
        "author": meta.get("author"),
        "description": meta.get("description"),
        "version": meta.get("version"),
        "link": meta.get("link"),
        "automation": sorted(automation),
        "remote_code": remote,
    }


class PluginsStore:
    def __init__(self, paths: Paths, settings: Settings) -> None:
        self.paths = paths
        self.settings = settings

    @property
    def file(self) -> Path:
        return self.paths.root / "plugins.json"

    @property
    def status_file(self) -> Path:
        return self.paths.runtime / "plugins-status.json"

    def load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        source = raw.get("source") if raw.get("source") in ("draftsage", "pengu") else "draftsage"
        enabled = [e for e in raw.get("enabled", []) if isinstance(e, str)]
        return {"schema": SCHEMA, "source": source, "enabled": enabled}

    def directory(self, source: str) -> Path | None:
        if source == "pengu":
            return pengu_plugins_dir(self.settings)
        return self.paths.root / "plugins"

    def save(self, source: str, enabled: list[str]) -> None:
        folder = self.directory(source)
        data = {
            "schema": SCHEMA,
            "source": source,
            "plugins_dir": str(folder) if folder else "",
            "enabled": enabled,
        }
        atomic_write_text(self.file, json.dumps(data, ensure_ascii=False, indent=2))

    def last_session(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self.status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def list(self) -> dict[str, Any]:
        cfg = self.load()
        folder = self.directory(cfg["source"])
        entries = scan_entries(folder) if folder else []
        enabled = {e.lower() for e in cfg["enabled"]}
        session = self.last_session()
        loaded = {e.lower() for e in (session or {}).get("loaded", []) if isinstance(e, str)}
        failed = {
            str(f.get("entry", "")).lower(): str(f.get("error", ""))
            for f in (session or {}).get("failed", [])
            if isinstance(f, dict)
        }
        plugins = []
        for entry in entries:
            info: dict[str, Any] = inspect_plugin(folder, entry) if folder else {"id": entry}
            key = entry.lower()
            info["enabled"] = key in enabled
            info["loaded"] = key in loaded
            info["error"] = failed.get(key)
            plugins.append(info)
        active = {e.lower() for e in entries if e.lower() in enabled}
        last = {e.lower() for e in (session or {}).get("plugins", []) if isinstance(e, str)}
        return {
            "source": cfg["source"],
            "plugins_dir": str(folder) if folder else "",
            "dir_exists": bool(folder and folder.is_dir()),
            "restart_required": active != last,
            "plugins": plugins,
        }

    def set_enabled(self, plugin_id: str, enabled: bool, ack_risk: bool) -> dict[str, Any]:
        cfg = self.load()
        folder = self.directory(cfg["source"])
        entries = scan_entries(folder) if folder else []
        match = next((e for e in entries if e.lower() == plugin_id.lower()), None)
        if match is None or folder is None:
            raise PluginError(404, "not_found", "Plugin nao encontrado na pasta de plugins.")
        info = inspect_plugin(folder, match)
        if enabled and info["automation"] and not ack_risk:
            raise PluginError(
                409,
                "risk_ack_required",
                "Este plugin automatiza acoes no client; ligar exige aceitar o aviso de risco.",
            )
        rest = [e for e in cfg["enabled"] if e.lower() != match.lower()]
        self.save(cfg["source"], [*rest, match] if enabled else rest)
        info["enabled"] = enabled
        return info

    def set_source(self, source: Source) -> None:
        cfg = self.load()
        # Trocar de pasta desliga tudo: cada plugin volta a exigir opt-in.
        self.save(source, [] if source != cfg["source"] else cfg["enabled"])
