# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Spike V-05/V-06: escritas na LCU + eventos WAMP, numa sala personalizada de Practice Tool.
# Nao trava campeao (o jogo nao abre) e desfaz tudo no fim.
import asyncio, base64, json, ssl
from pathlib import Path

import websockets

LOCKFILE = Path(r"C:\Riot Games\League of Legends\lockfile")
_, _, PORT, PASSWORD, _ = LOCKFILE.read_text().split(":")
AUTH = "Basic " + base64.b64encode(f"riot:{PASSWORD}".encode()).decode()
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE  # spike apenas
BASE = f"https://127.0.0.1:{PORT}"

events = []
results = {}


async def call(method, path, body=None):
    import urllib.request, urllib.error
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Authorization": AUTH, "Content-Type": "application/json"})

    def do():
        try:
            with urllib.request.urlopen(req, context=CTX, timeout=10) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()[:300]
    return await asyncio.to_thread(do)


def record(name, status, body=None, keep=False):
    results[name] = {"status": status, "body": body if keep else (body if isinstance(body, str) else None)}
    print(f"{name}: {status}", body if isinstance(body, str) else "")


async def wamp():
    async with websockets.connect(f"wss://127.0.0.1:{PORT}/", ssl=CTX, subprotocols=["wamp"],
                                  additional_headers={"Authorization": AUTH}, max_size=None) as ws:
        await ws.send(json.dumps([5, "OnJsonApiEvent"]))
        async for msg in ws:
            if not msg:
                continue
            ev = json.loads(msg)
            if ev[0] == 8:
                p = ev[2]
                events.append({"topic": ev[1], "uri": p.get("uri"), "eventType": p.get("eventType"), "size": len(msg)})


async def main():
    ws_task = asyncio.create_task(wamp())
    await asyncio.sleep(1)

    s, phase = await call("GET", "/lol-gameflow/v1/gameflow-phase")
    assert phase in ("None", "Lobby"), f"fase inesperada: {phase}"
    _, summ = await call("GET", "/lol-summoner/v1/current-summoner")
    sid = summ["summonerId"]

    # Runas: copia o estilo da pagina atual para uma nova pagina e apaga em seguida.
    _, inv = await call("GET", "/lol-perks/v1/inventory")
    _, pages = await call("GET", "/lol-perks/v1/pages")
    _, cur = await call("GET", "/lol-perks/v1/currentpage")
    record("perks.inventory", 200, {"ownedPageCount": inv.get("ownedPageCount"), "editable": sum(p["isDeletable"] for p in pages)}, keep=True)
    new_page = {"name": "draftsage-spike", "primaryStyleId": cur["primaryStyleId"], "subStyleId": cur["subStyleId"],
                "selectedPerkIds": cur["selectedPerkIds"], "current": False}
    s, created = await call("POST", "/lol-perks/v1/pages", new_page)
    record("perks.create", s, created)
    if s == 200:
        s2, _ = await call("DELETE", f"/lol-perks/v1/pages/{created['id']}")
        record("perks.delete", s2)
    else:
        # Sem espaco: regrava a pagina atual com o proprio conteudo (no-op) para validar o PUT.
        same = {k: cur[k] for k in ("id", "name", "primaryStyleId", "subStyleId", "selectedPerkIds", "current")}
        s2, b2 = await call("PUT", f"/lol-perks/v1/pages/{cur['id']}", same)
        record("perks.put_noop", s2, b2)
        _, after = await call("GET", f"/lol-perks/v1/pages/{cur['id']}")
        record("perks.put_readback_igual", 200, after["selectedPerkIds"] == cur["selectedPerkIds"] and after["name"] == cur["name"], keep=True)

    # Item sets: grava um set e restaura o original.
    _, orig = await call("GET", f"/lol-item-sets/v1/item-sets/{sid}/sets")
    test = dict(orig)
    test["itemSets"] = orig["itemSets"] + [{
        "title": "draftsage-spike", "type": "custom", "map": "any", "mode": "any", "associatedChampions": [],
        "associatedMaps": [11], "uid": "draftsage-spike-0001", "sortrank": 0, "startedFrom": "blank", "preferredItemSlots": [],
        "blocks": [{"type": "Inicio", "items": [{"id": "1055", "count": 1}, {"id": "2003", "count": 1}]}],
    }]
    s, _ = await call("PUT", f"/lol-item-sets/v1/item-sets/{sid}/sets", test)
    record("itemsets.put", s)
    _, check = await call("GET", f"/lol-item-sets/v1/item-sets/{sid}/sets")
    record("itemsets.readback", 200, [x["title"] for x in check["itemSets"]], keep=True)
    s, _ = await call("PUT", f"/lol-item-sets/v1/item-sets/{sid}/sets", orig)
    record("itemsets.restore", s)

    # Champ select em Practice Tool.
    lobby = {"customGameLobby": {"configuration": {"gameMode": "PRACTICETOOL", "mapId": 11, "mutators": {"id": 1},
                                                   "spectatorPolicy": "NotAllowed", "teamSize": 1},
                                 "lobbyName": "draftsage-spike", "lobbyPassword": "spike"}, "isCustom": True}
    base = {"gameMode": "PRACTICETOOL", "gameMutator": "", "gameServerRegion": "", "mapId": 11, "mutators": {"id": 1}, "spectatorPolicy": "AllAllowed", "teamSize": 5}
    variants = [
        ("queueId_top", {"customGameLobby": {"configuration": base, "lobbyName": "draftsage-spike", "lobbyPassword": None}, "isCustom": True, "queueId": 3140}),
        ("queueId_conf", {"customGameLobby": {"configuration": {**base, "queueId": 3140}, "lobbyName": "draftsage-spike", "lobbyPassword": None}, "isCustom": True}),
        ("queueId_only", {"queueId": 3140}),
    ]
    for name, payload in variants:
        s, body = await call("POST", "/lol-lobby/v2/lobby", payload)
        record(f"lobby.create.{name}", s, body)
        if s == 200:
            break
    await asyncio.sleep(2)
    s, body = await call("POST", "/lol-lobby/v1/lobby/custom/start-champ-select")
    record("lobby.start_champ_select", s, body)
    session = None
    for _ in range(20):
        await asyncio.sleep(1)
        s, session = await call("GET", "/lol-champ-select/v1/session")
        if s == 200:
            break
    record("cs.session", s, {k: session.get(k) for k in ("localPlayerCellId", "isCustomGame", "allowRerolling")} if s == 200 else session, keep=True)

    if s == 200:
        me = session["localPlayerCellId"]
        my_actions = [a for grp in session["actions"] for a in grp if a["actorCellId"] == me and not a["completed"]]
        _, pickable = await call("GET", "/lol-champ-select/v1/pickable-champion-ids")
        record("cs.pickable", 200, len(pickable), keep=True)
        if my_actions and pickable:
            act = my_actions[0]
            champ = sorted(pickable)[0]
            s, b = await call("PATCH", f"/lol-champ-select/v1/session/actions/{act['id']}", {"championId": champ})
            record("cs.hover", s, b)
            await asyncio.sleep(1)
            _, sess2 = await call("GET", "/lol-champ-select/v1/session")
            hovered = next(a for grp in sess2["actions"] for a in grp if a["id"] == act["id"])
            record("cs.hover_readback", 200, {"type": act["type"], "championId": hovered["championId"], "completed": hovered["completed"]}, keep=True)
        s, b = await call("PATCH", "/lol-champ-select/v1/session/my-selection", {"spell1Id": 4, "spell2Id": 14})
        record("cs.spells", s, b)
        _, mine = await call("GET", "/lol-champ-select/v1/session/my-selection")
        record("cs.spells_readback", 200, {k: mine.get(k) for k in ("spell1Id", "spell2Id")} if isinstance(mine, dict) else mine, keep=True)
        s, b = await call("GET", "/lol-champ-select/v1/session/timer")
        record("cs.timer", s, {k: b.get(k) for k in ("phase", "adjustedTimeLeftInPhase")} if s == 200 else b, keep=True)

    # Limpeza.
    s, b = await call("POST", "/lol-lobby/v1/lobby/custom/cancel-champ-select")
    record("cleanup.cancel_champ_select", s, b)
    await asyncio.sleep(2)
    s, b = await call("DELETE", "/lol-lobby/v2/lobby")
    record("cleanup.delete_lobby", s, b)
    await asyncio.sleep(2)
    _, phase = await call("GET", "/lol-gameflow/v1/gameflow-phase")
    record("final.phase", 200, phase, keep=True)

    ws_task.cancel()
    topics = {}
    for e in events:
        topics.setdefault(e["uri"], {"count": 0, "types": set(), "max_size": 0})
        t = topics[e["uri"]]
        t["count"] += 1; t["types"].add(e["eventType"]); t["max_size"] = max(t["max_size"], e["size"])
    results["wamp"] = {k: {**v, "types": sorted(v["types"])} for k, v in topics.items()}
    out = Path(__file__).with_name("lcu_write.result.json")
    out.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    print("resultado em", out)


asyncio.run(main())
