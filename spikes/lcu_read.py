# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Spike V-05: leitura da LCU (somente GET). Nao grava nada no client.
import base64, json, ssl, sys, urllib.error, urllib.request
from pathlib import Path

LOCKFILE = Path(r"C:\Riot Games\League of Legends\lockfile")
_, _, port, password, proto = LOCKFILE.read_text().split(":")
auth = base64.b64encode(f"riot:{password}".encode()).decode()
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE  # spike apenas; o daemon usa riotgames.pem


def get(path):
    req = urllib.request.Request(f"{proto}://127.0.0.1:{port}{path}", headers={"Authorization": f"Basic {auth}"})
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=5) as r:
            return r.status, json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:200]


def shape(v, depth=0):
    if isinstance(v, dict):
        return {k: shape(x, depth + 1) for k, x in list(v.items())[:25]} if depth < 2 else "{...}"
    if isinstance(v, list):
        return [shape(v[0], depth + 1), f"... {len(v)} itens"] if v else []
    return type(v).__name__


status, summ = get("/lol-summoner/v1/current-summoner")
sid = summ.get("summonerId") if isinstance(summ, dict) else None
puuid = summ.get("puuid") if isinstance(summ, dict) else None
paths = [
    "/lol-gameflow/v1/gameflow-phase",
    "/lol-perks/v1/pages",
    "/lol-perks/v1/currentpage",
    "/lol-champ-select/v1/session",
    "/lol-matchmaking/v1/ready-check",
    f"/lol-item-sets/v1/item-sets/{sid}/sets",
    "/riotclient/region-locale",
    "/lol-platform-config/v1/namespaces/LoginDataPacket/platformId",
]
out = {"current-summoner": (status, "ok" if sid else summ)}
for p in paths:
    s, body = get(p)
    out[p] = (s, shape(body) if s == 200 else body)
json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
