# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Demo: sala Practice Tool, hover pelo daemon e (com --lock) trava o campeao para abrir o jogo.
# Uso: python -I demo_practice.py [--champ 103] [--lock] [--hold 20]
# No fim sempre limpa com daemon/tests/live/game_cleanup.py: tira o hover, cancela a sala e, se o
# jogo abriu, fecha com WM_CLOSE (nunca kill, que deixa a partida pendente no servidor).
import argparse, atexit, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "daemon" / "tests" / "live"))
import game_cleanup  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--champ", type=int, default=103)
ap.add_argument("--lock", action="store_true")
ap.add_argument("--hold", type=int, default=20, help="segundos na champ select antes de limpar")
ap.add_argument("--wait-game", type=int, default=180, help="com --lock, espera o jogo abrir")
args = ap.parse_args()

LCU = game_cleanup.Lcu.from_lockfile()

bridge = json.loads((Path(os.environ["LOCALAPPDATA"]) / "draftsage" / "bridge.json").read_text(encoding="utf-8"))
DAEMON = f"http://127.0.0.1:{bridge['port']}"
TOKEN = bridge["token"]


def req(base, method, path, body=None, headers=None, ctx=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(r, context=ctx, timeout=15) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:300]


def lcu(method, path, body=None):
    return LCU(method, path, body)


def daemon(method, path, body=None):
    return req(DAEMON, method, path, body, {"Authorization": f"Bearer {TOKEN}"})


# Comeca limpo: sem sala, sem partida pendente (Reconnect e tratado com WM_CLOSE).
game_cleanup.ensure_no_game(LCU)
atexit.register(game_cleanup.ensure_no_game, LCU)  # roda tambem em erro ou Ctrl+C

base = {"gameMode": "PRACTICETOOL", "gameMutator": "", "gameServerRegion": "", "mapId": 11, "mutators": {"id": 1},
        "spectatorPolicy": "AllAllowed", "teamSize": 5}
print("lobby", lcu("POST", "/lol-lobby/v2/lobby", {"customGameLobby": {"configuration": base, "lobbyName": "draftsage demo",
                                                                      "lobbyPassword": None}, "isCustom": True, "queueId": 3140})[0])
time.sleep(2)
print("champ select", lcu("POST", "/lol-lobby/v1/lobby/custom/start-champ-select")[0])
for _ in range(20):
    time.sleep(1)
    s, sess = lcu("GET", "/lol-champ-select/v1/session")
    if s == 200:
        break
time.sleep(2)
print("hover via daemon", daemon("POST", "/v1/actions/hover", {"champion_id": args.champ}))

if args.lock:
    time.sleep(3)
    _, sess = lcu("GET", "/lol-champ-select/v1/session")
    me = sess["localPlayerCellId"]
    act = next(a for g in sess["actions"] for a in g if a["actorCellId"] == me and a["type"] == "pick")
    print("lock (direto na LCU, so para a demo)", lcu("PATCH", f"/lol-champ-select/v1/session/actions/{act['id']}",
                                                       {"championId": args.champ, "completed": True})[0])
    for _ in range(15):
        time.sleep(2)
        _, st = daemon("GET", "/v1/state")
        if isinstance(st, dict) and st.get("builds", {}).get("status") not in (None, "idle", "loading"):
            break
    _, st = daemon("GET", "/v1/state")
    print("builds:", json.dumps(st.get("builds"), ensure_ascii=False)[:600] if isinstance(st, dict) else st)
    # O jogo abre sozinho depois do lock: fecha com WM_CLOSE assim que aparecer.
    opened = game_cleanup.watch_and_close(LCU, until_s=args.wait_game)
    print("jogo abriu e foi fechado com WM_CLOSE" if opened else "jogo nao abriu no prazo")
else:
    time.sleep(args.hold)
