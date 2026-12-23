# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Espera o proximo convite recebido e marca o remetente para aceite automatico (AJ-26), depois sai.
# Ignora convites que ja estavam pendentes quando o script comecou.
import base64, json, os, ssl, time, urllib.request
from pathlib import Path

LOCK = Path(r"C:\Riot Games\League of Legends\lockfile")
TOKEN = (Path(os.environ["LOCALAPPDATA"]) / "draftsage" / "token").read_text().strip()
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def lcu(path):
    _, _, port, pw, _ = LOCK.read_text().split(":")
    req = urllib.request.Request(f"https://127.0.0.1:{port}{path}",
                                 headers={"Authorization": "Basic " + base64.b64encode(f"riot:{pw}".encode()).decode()})
    with urllib.request.urlopen(req, context=CTX, timeout=5) as r:
        return json.loads(r.read() or b"null")


def daemon(method, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:48410{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"null")


seen = {i.get("invitationId") for i in (lcu("/lol-lobby/v2/received-invitations") or [])}
print("aguardando o proximo convite", flush=True)
while True:
    try:
        for inv in lcu("/lol-lobby/v2/received-invitations") or []:
            if inv.get("invitationId") in seen or not inv.get("fromPuuid"):
                continue
            puuid = inv["fromPuuid"]
            friends = {f.get("puuid"): f for f in (lcu("/lol-chat/v1/friends") or [])}
            name = (friends.get(puuid) or {}).get("gameName") or "amigo"
            res = daemon("PUT", f"/v1/invites/friends/{puuid}", {"auto_accept": True})
            q = (inv.get("gameConfig") or {}).get("queueId")
            print(f"convite de {name} (fila {q}): marcado para aceite automatico; lista com {len(res.get('friends', []))} amigo(s)", flush=True)
            raise SystemExit(0)
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        print("erro:", str(e)[:120], flush=True)
        time.sleep(5)
    time.sleep(1)
