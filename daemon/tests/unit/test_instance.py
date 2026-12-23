# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import UTC, datetime

import pytest

from draftsage import API_VERSION, __version__
from draftsage.config.settings import Paths
from draftsage.core import instance
from draftsage.obs import redact


def unique(prefix: str) -> str:
    return rf"Local\draftsage-test-{prefix}-{uuid.uuid4().hex}"


def test_mutex_impede_segunda_instancia() -> None:
    name = unique("mutex")
    first = instance.InstanceLock(name)
    assert first.acquire()
    assert not instance.InstanceLock(name).acquire()
    first.release()
    with instance.InstanceLock(name) as again:
        assert again.acquire()


@pytest.mark.asyncio
async def test_evento_de_parada() -> None:
    name = unique("evt")
    assert not instance.signal_shutdown(name)
    ev = instance.ShutdownEvent(name)
    try:
        assert not ev.is_set()
        waiter = asyncio.create_task(ev.wait(poll_ms=50))
        await asyncio.sleep(0.1)
        assert not waiter.done()
        assert instance.signal_shutdown(name)
        await asyncio.wait_for(waiter, 2)
        assert ev.is_set()
    finally:
        ev.close()


def test_token_persistente_e_registrado_na_redacao(paths: Paths) -> None:
    t1 = instance.load_or_create_token(paths.token)
    assert len(t1) >= 43
    assert instance.load_or_create_token(paths.token) == t1
    assert redact.redact_text(t1) == "[redacted]"


def test_bridge_segue_c07(paths: Paths) -> None:
    token = instance.load_or_create_token(paths.token)
    started = datetime(2026, 12, 21, 18, 0, tzinfo=UTC)
    instance.write_bridge(paths.bridge, port=48410, token=token, started_at=started)
    data = json.loads(paths.bridge.read_text(encoding="utf-8"))
    assert data == {
        "schema": 1,
        "name": "draftsage",
        "host": "127.0.0.1",
        "port": 48410,
        "token": token,
        "pid": os.getpid(),
        "version": __version__,
        "api_version": API_VERSION,
        "started_at": "2026-12-21T18:00:00Z",
    }


def test_rotate_token_regrava_token_e_bridge(paths: Paths) -> None:
    old = instance.load_or_create_token(paths.token)
    instance.write_bridge(paths.bridge, port=48410, token=old, started_at=datetime.now(UTC))
    new = instance.rotate_token(paths)
    assert new != old
    assert paths.token.read_text(encoding="utf-8") == new
    assert instance.read_bridge(paths.bridge)["token"] == new  # type: ignore[index]


def test_remove_bridge_so_do_proprio_pid(paths: Paths) -> None:
    instance.write_bridge(paths.bridge, port=48410, token="x" * 43, started_at=datetime.now(UTC))
    assert not instance.remove_bridge(paths.bridge, pid=os.getpid() + 1)
    assert paths.bridge.exists()
    assert instance.remove_bridge(paths.bridge)
    assert not paths.bridge.exists()
    assert instance.read_bridge(paths.bridge) is None
