# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""CA-23: `state.patch` de champ select chega ao cliente WS em ate 250 ms p95 (1.000 eventos)."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

import pytest
from websockets.asyncio.client import connect

from draftsage import API_VERSION
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import PHASE, SESSION, TOKEN, running_daemon, seed, session

EVENTS = 1000


@pytest.mark.asyncio
@pytest.mark.timeout(180)
async def test_ca23_latencia_state_patch_p95(tmp_path: Path) -> None:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake) as d:
            await fake.emit(PHASE, "Update", "ChampSelect")
            url = f"ws://127.0.0.1:{d.core.port}/v1/events"
            async with connect(url) as ws:
                hello = {"type": "hello", "token": TOKEN, "api_version": API_VERSION}
                await ws.send(json.dumps(hello))
                assert json.loads(await ws.recv())["type"] == "welcome"
                latencies: list[float] = []
                for i in range(EVENTS):
                    left = 90_000 - i  # cada evento muda o timer, entao gera um patch
                    t0 = time.perf_counter()
                    await fake.emit(SESSION, "Update", session(left_ms=left))
                    while True:
                        msg = json.loads(await ws.recv())
                        data = msg.get("data") or {}
                        if msg["type"] != "state.patch" or data.get("slice") != "champ_select":
                            continue
                        if data["value"]["timer"]["adjusted_time_left_ms"] == left:
                            break
                    latencies.append((time.perf_counter() - t0) * 1000)
    p95 = statistics.quantiles(latencies, n=100)[94]
    print(f"CA-23: {EVENTS} eventos, p50 {statistics.median(latencies):.1f} ms, p95 {p95:.1f} ms")
    assert len(latencies) == EVENTS
    assert p95 < 250
