# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Monitor de partida ao vivo: imprime uma linha por mudanca relevante (fase, matchup, sugestoes,
# acoes, advisor, erros do daemon, queda do daemon). Somente leitura.
import json, os, time, urllib.request
from pathlib import Path

BASE = Path(os.environ["LOCALAPPDATA"]) / "draftsage"
LOG = BASE / "logs" / "daemon.log"
TOKEN = (BASE / "token").read_text().strip()


def state():
    req = urllib.request.Request("http://127.0.0.1:48410/v1/state", headers={"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read())


def out(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


last = {}
pos = LOG.stat().st_size if LOG.exists() else 0
down = False
while True:
    try:
        s = state()
        if down:
            out("daemon voltou")
            down = False
        cs = s.get("champ_select") or {}
        m = s.get("matchup") or {}
        sug = s.get("suggestions") or {}
        cur = {
            "fase": s["gameflow"]["phase"],
            "lcu": s["connection"]["state"],
            "meu campeao": cs.get("my_champion_id"),
            "minha rota": cs.get("my_position"),
            "matchup": (m.get("status"), m.get("my_position"), (m.get("primary_opponent") or {}).get("champion_id"), m.get("source")),
            "sugestoes": (sug.get("action_type"), [(i.get("champion_id"), i.get("source")) for i in (sug.get("items") or [])]),
            "advisor": (s.get("advisor") or {}).get("status"),
            "builds": (s.get("builds") or {}).get("status"),
        }
        for k, v in cur.items():
            if last.get(k) != v:
                out(f"{k}: {v}")
        last = cur
    except Exception as e:  # noqa: BLE001
        if not down:
            out("daemon sem resposta:", str(e)[:120])
            down = True
    try:
        if LOG.exists():
            size = LOG.stat().st_size
            if size < pos:
                pos = 0
            with LOG.open(encoding="utf-8", errors="replace") as f:
                f.seek(pos)
                for line in f:
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    ev, lvl = d.get("event", ""), d.get("level", "")
                    if lvl in ("error", "warning", "critical") or ev.startswith(("action.", "auto_accept.", "pick_ban_auto.", "lcu.phase")) or "fallback" in line or ev in ("toast", "ws.closed", "advisor.result"):
                        keep = {k: d[k] for k in ("event", "level", "kind", "reason", "reason_code", "origin", "client", "message", "error", "fallback_reason") if k in d}
                        out("log:", json.dumps(keep, ensure_ascii=False)[:300])
                pos = f.tell()
    except Exception as e:  # noqa: BLE001
        out("erro lendo log:", str(e)[:100])
    time.sleep(2)
