# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Gravador de sessao: registra tudo que o client e o daemon trocam, para replay/mock depois.
# Somente leitura. Sobrevive a reinicio do client (relê o lockfile).
# Saida: %LOCALAPPDATA%\draftsage\recordings\<timestamp>\{lcu.jsonl, daemon.jsonl, snapshots.jsonl, live.jsonl}
# Contem dados reais (nomes de jogadores): NAO versionar; gerar copia anonimizada para fixtures.
import asyncio, base64, json, os, ssl, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

import websockets

LOCKFILE = Path(r"C:\Riot Games\League of Legends\lockfile")
BRIDGE = Path(os.environ["LOCALAPPDATA"]) / "draftsage" / "bridge.json"
OUT = Path(os.environ["LOCALAPPDATA"]) / "draftsage" / "recordings" / datetime.now().strftime("%Y%m%d-%H%M%S")
OUT.mkdir(parents=True, exist_ok=True)
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE  # gravacao local apenas
T0 = time.monotonic()
SNAPSHOT_PATHS = [
    "/lol-gameflow/v1/gameflow-phase", "/lol-gameflow/v1/session", "/lol-lobby/v2/lobby",
    "/lol-matchmaking/v1/search", "/lol-matchmaking/v1/ready-check", "/lol-champ-select/v1/session",
    "/lol-champ-select/v1/pickable-champion-ids", "/lol-champ-select/v1/bannable-champion-ids",
    "/lol-perks/v1/currentpage", "/lol-end-of-game/v1/eog-stats-block",
]


def write(name, rec):
    rec = {"t_ms": round((time.monotonic() - T0) * 1000), "ts": datetime.now(timezone.utc).isoformat(), **rec}
    with (OUT / name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def lockfile():
    try:
        _, _, port, pw, _ = LOCKFILE.read_text().split(":")
        return port, "Basic " + base64.b64encode(f"riot:{pw}".encode()).decode()
    except (OSError, ValueError):
        return None


def get(url, auth=None, timeout=5):
    req = urllib.request.Request(url, headers={"Authorization": auth} if auth else {})
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=timeout) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:  # noqa: BLE001
        return None, str(e)


async def lcu_events():
    while True:
        lf = lockfile()
        if not lf:
            await asyncio.sleep(2)
            continue
        port, auth = lf
        try:
            async with websockets.connect(f"wss://127.0.0.1:{port}/", ssl=CTX, subprotocols=["wamp"],
                                          additional_headers={"Authorization": auth}, max_size=None) as ws:
                write("lcu.jsonl", {"kind": "connected", "port": port})
                print("LCU conectada, porta", port, flush=True)
                await ws.send(json.dumps([5, "OnJsonApiEvent"]))
                async for msg in ws:
                    if msg:
                        ev = json.loads(msg)
                        if ev[0] == 8:
                            p = ev[2]
                            write("lcu.jsonl", {"kind": "event", "uri": p.get("uri"), "eventType": p.get("eventType"), "data": p.get("data")})
        except Exception as e:  # noqa: BLE001
            write("lcu.jsonl", {"kind": "disconnected", "error": str(e)[:200]})
            print("LCU desconectada:", str(e)[:120], flush=True)
            await asyncio.sleep(3)


async def snapshots():
    last_phase = None
    while True:
        lf = lockfile()
        if lf:
            port, auth = lf
            st, phase = await asyncio.to_thread(get, f"https://127.0.0.1:{port}/lol-gameflow/v1/gameflow-phase", auth)
            if st == 200 and phase != last_phase:
                print("fase:", phase, flush=True)
                last_phase = phase
            interval = 2 if phase in ("ChampSelect", "ReadyCheck") else 10
            if phase != "InProgress" or int(time.monotonic()) % 30 < interval:
                snap = {}
                for p in SNAPSHOT_PATHS:
                    s, body = await asyncio.to_thread(get, f"https://127.0.0.1:{port}{p}", auth)
                    if s == 200:
                        snap[p] = body
                write("snapshots.jsonl", {"phase": phase, "data": snap})
            if phase == "InProgress":
                s, body = await asyncio.to_thread(get, "https://127.0.0.1:2999/liveclientdata/allgamedata", None, 3)
                if s == 200:
                    write("live.jsonl", {"data": body})
                interval = 5
            await asyncio.sleep(interval)
        else:
            await asyncio.sleep(3)


async def daemon_events():
    while True:
        try:
            b = json.loads(BRIDGE.read_text(encoding="utf-8"))
            lf = lockfile()
            origin = f"https://127.0.0.1:{lf[0]}" if lf else "https://127.0.0.1"
            async with websockets.connect(f"ws://127.0.0.1:{b['port']}/v1/events", origin=origin, max_size=None) as ws:
                await ws.send(json.dumps({"type": "hello", "token": b["token"], "client": "recorder",
                                          "client_version": "0.1.0", "api_version": "1.0.0"}))
                write("daemon.jsonl", {"kind": "connected"})
                print("daemon conectado", flush=True)
                async for msg in ws:
                    m = json.loads(msg)
                    if m.get("type") == "ping":
                        await ws.send(json.dumps({"type": "pong"}))
                        continue
                    write("daemon.jsonl", {"kind": "message", "msg": m})
        except Exception as e:  # noqa: BLE001
            write("daemon.jsonl", {"kind": "disconnected", "error": str(e)[:200]})
            await asyncio.sleep(3)


async def main():
    print("gravando em", OUT, flush=True)
    await asyncio.gather(lcu_events(), snapshots(), daemon_events())


asyncio.run(main())
