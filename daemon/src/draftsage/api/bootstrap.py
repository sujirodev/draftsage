# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""bridge.json (C-07), copia no plugin do Pengu (C-09) e laco de vida do daemon com a API."""

from __future__ import annotations

import asyncio
import os
import socket
from pathlib import Path
from typing import Any

import structlog
import uvicorn

from draftsage.api.deps import Core
from draftsage.config.settings import Settings, atomic_write_text
from draftsage.core.instance import bridge_payload, read_bridge, remove_bridge

log = structlog.stdlib.get_logger(__name__)

PLUGIN_DIR = "draftsage"


class NoFreePort(Exception):
    """Nenhuma porta livre na faixa (codigo de saida 4)."""


def bind_socket(port: int, port_range: int) -> socket.socket:
    """Primeira porta livre em 127.0.0.1 na faixa [port, port + port_range)."""
    for p in range(port, port + port_range):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", p))
        except OSError:
            sock.close()
            continue
        return sock
    raise NoFreePort(f"nenhuma porta livre em {port}-{port + port_range - 1}")


def pengu_bridge_path(settings: Settings) -> Path | None:
    """Copia do bridge.json para o painel no Pengu, so com mode == "pengu" e plugin instalado."""
    if settings.system.mode != "pengu":
        return None
    base = settings.panel.pengu_plugins_dir
    if not base:
        local = os.environ.get("LOCALAPPDATA", "")
        base = str(Path(local) / "PenguLoader" / "plugins") if local else ""
    plugin = Path(base) / PLUGIN_DIR if base else None
    return plugin / "bridge.json" if plugin is not None and plugin.is_dir() else None


def _write(path: Path, data: dict[str, Any]) -> None:
    import json

    atomic_write_text(path, json.dumps(data, ensure_ascii=False))


def write_bridges(core: Core) -> dict[str, Any]:
    data = bridge_payload(port=core.port, token=core.token, started_at=core.started_at)
    _write(core.ctx.paths.bridge, data)
    pengu = pengu_bridge_path(core.ctx.settings)
    if pengu is not None:
        _write(pengu, data)
    return data


def remove_bridges(core: Core) -> None:
    remove_bridge(core.ctx.paths.bridge)
    pengu = pengu_bridge_path(core.ctx.settings)
    if pengu is not None:
        data = read_bridge(pengu)
        if data is not None and data.get("pid") == os.getpid():
            pengu.unlink(missing_ok=True)


async def run_daemon(core: Core, app: Any, sock: socket.socket) -> None:
    """Sobe API e supervisor no mesmo loop; para por request_stop, Ctrl+C ou falha da API."""
    core.port = sock.getsockname()[1]
    config = uvicorn.Config(
        app,
        ws="websockets-sansio",
        ws_max_size=1024 * 1024,
        lifespan="off",
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    core.server = server
    api = asyncio.create_task(server.serve(sockets=[sock]), name="api")
    sup = asyncio.create_task(core.supervisor.run(), name="supervisor")
    stop = asyncio.create_task(core.stopping.wait(), name="stop")
    bridge_written = False
    try:
        while not server.started and not api.done():  # noqa: ASYNC110 - uvicorn sem evento
            await asyncio.sleep(0.02)
        if server.started:
            write_bridges(core)
            bridge_written = True
            log.info("api.listening", port=core.port)
        await asyncio.wait({api, sup, stop}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        core.request_stop()
        stop.cancel()
        await asyncio.gather(api, sup, stop, return_exceptions=True)
        if core.db is not None:
            await core.db.close()
        if bridge_written:
            remove_bridges(core)
        core.ctx.bus.close()
