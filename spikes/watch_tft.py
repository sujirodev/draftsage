# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Spike AJ-27: acompanha o TFT standalone so por leitura: fase do produto no Riot Client local API
# e linhas relevantes do TFT.log (texto). Nao toca no processo do jogo. Nunca imprime tokens.
import base64, json, os, re, ssl, time, urllib.request
from pathlib import Path

LOCK = Path(os.environ["LOCALAPPDATA"]) / "Riot Games" / "Riot Client" / "Config" / "lockfile"
LOG = Path(os.environ["LOCALAPPDATA"]) / "TFT" / "Saved" / "Logs" / "TFT.log"
OUT = Path(os.environ["LOCALAPPDATA"]) / "draftsage" / "recordings" / f"tft-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
PAT = re.compile(r"(Matchmaking|Queue|Lobby|ReadyCheck|Gameflow|inGame|InGame|Carousel|Augment|EndOfGame|Loading|Planning|Combat)", re.I)
SECRET = re.compile(r"(token|password|auth|session|-riotgamesapi-settings)", re.I)


def phase():
    _, _, port, pw, _ = LOCK.read_text().split(":")
    req = urllib.request.Request(f"https://127.0.0.1:{port}/product-session/v1/external-sessions",
                                 headers={"Authorization": "Basic " + base64.b64encode(f"riot:{pw}".encode()).decode()})
    with urllib.request.urlopen(req, context=CTX, timeout=3) as r:
        d = json.loads(r.read())
    return next((v.get("phase") for v in d.values() if v.get("productId") == "teamfighttactics"), None)


def out(kind, text):
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, "text": text}
    with OUT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(time.strftime("%H:%M:%S"), kind, text, flush=True)


last = object()
pos = LOG.stat().st_size if LOG.exists() else 0
seen = {}
while True:
    try:
        p = phase()
        if p != last:
            out("riotclient.phase", str(p))
            last = p
    except Exception as e:  # noqa: BLE001
        out("erro", str(e)[:100])
    try:
        size = LOG.stat().st_size
        if size < pos:
            pos = 0
        with LOG.open(encoding="utf-8", errors="replace") as f:
            f.seek(pos)
            for line in f:
                if PAT.search(line) and not SECRET.search(line) and not any(n in line for n in ("LogUIActionRouter", "WB_", "LogStreaming", "QueuedPackages")):
                    key = re.sub(r"^\[[^\]]*\]\[[^\]]*\]", "", line.strip())[:120]
                    now = time.monotonic()
                    if now - seen.get(key, 0) > 10:  # nao repete a mesma linha em 10 s
                        seen[key] = now
                        out("tft.log", line.strip()[:220])
            pos = f.tell()
    except Exception as e:  # noqa: BLE001
        out("erro", str(e)[:100])
    time.sleep(1)
