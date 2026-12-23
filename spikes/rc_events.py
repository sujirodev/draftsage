# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Spike AJ-27: escuta (so leitura) todos os eventos WAMP da API local da Riot Client e imprime
# os de RMS/product-session/presences, sem tokens. Serve para ver se mensagens do TFT passam por ela.
import asyncio, base64, json, os, re, ssl, urllib.request
from pathlib import Path

import websockets

LOCK = Path(os.environ["LOCALAPPDATA"]) / "Riot Games" / "Riot Client" / "Config" / "lockfile"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
SECRET = re.compile(r'"(token|access_token|id_token|entitlements_token|password|launchConfiguration|arguments)"\s*:\s*("[^"]*"|\[[^\]]*\]|\{[^}]*\})', re.I)


async def main():
    _, _, port, pw, _ = LOCK.read_text().split(":")
    auth = "Basic " + base64.b64encode(f"riot:{pw}".encode()).decode()
    async with websockets.connect(f"wss://127.0.0.1:{port}/", ssl=CTX, subprotocols=["wamp"],
                                  additional_headers={"Authorization": auth}, max_size=None) as ws:
        req = urllib.request.Request(f"https://127.0.0.1:{port}/riot-messaging-service/v1/user", headers={"Authorization": auth})
        with urllib.request.urlopen(req, context=CTX, timeout=5) as r:
            me = json.loads(r.read())
        await ws.send(json.dumps([5, "OnJsonApiEvent"]))
        print("escutando", flush=True)
        last: dict = {}
        async for msg in ws:
            if not msg:
                continue
            ev = json.loads(msg)
            if ev[0] != 8:
                continue
            uri = ev[2].get("uri", "")
            if uri == "/chat/v4/presences":
                for pr in (ev[2].get("data") or {}).get("presences", []):
                    if pr.get("puuid") != me:
                        continue  # nunca imprime presenca de amigos
                    try:
                        packed = json.loads(base64.b64decode(pr.get("packedData") or "e30=") or b"{}")
                    except Exception:  # noqa: BLE001
                        packed = {}
                    print("MINHA PRESENCA", pr.get("product"), pr.get("state"), json.dumps(packed, ensure_ascii=False)[:400], flush=True)
                continue
            if re.search(r"riot-messaging-service|product-session|game-session", uri):
                if "session-heartbeats" in uri or "time-drift" in uri:
                    key = (uri, json.dumps(ev[2].get("data"), sort_keys=True))
                    if last.get(uri) == key:
                        continue
                    last[uri] = key
                body = SECRET.sub(r'"\1":"<oculto>"', json.dumps(ev[2].get("data"), ensure_ascii=False))
                print(ev[2].get("eventType"), uri, body[:300], flush=True)


asyncio.run(main())
