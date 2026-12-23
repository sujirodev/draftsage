# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Spike V-01/V-02: servidor que registra o que o plugin consegue alcancar a partir do client.
# HTTP em 127.0.0.1:48410 e WS em 127.0.0.1:48411. Log em probe.log ao lado deste arquivo.
import asyncio, json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import websockets

LOG = Path(__file__).with_name("probe.log")


def log(kind, data):
    line = json.dumps({"kind": kind, **data}, ensure_ascii=False)
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


class H(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin") or "*")
        self.send_header("Access-Control-Allow-Headers", "authorization, content-type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def _record(self, body=None):
        log("http", {"method": self.command, "path": self.path, "origin": self.headers.get("Origin"),
                     "pna": self.headers.get("Access-Control-Request-Private-Network"),
                     "host": self.headers.get("Host"), "body": body})

    def do_OPTIONS(self):
        self._record()
        self.send_response(204); self._cors(); self.end_headers()

    def do_GET(self):
        self._record()
        self.send_response(200); self._cors()
        self.send_header("Content-Type", "image/gif" if self.path.startswith("/beacon") else "application/json")
        self.end_headers()
        self.wfile.write(b"GIF89a" if self.path.startswith("/beacon") else b'{"ok":true}')

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8", "replace")
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw
        self._record(body)
        self.send_response(200); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *a):
        pass


async def ws_handler(ws):
    log("ws", {"event": "open", "origin": ws.request.headers.get("Origin")})
    async for msg in ws:
        log("ws", {"event": "message", "data": msg})
        await ws.send("pong:" + msg)


async def ws_main():
    async with websockets.serve(ws_handler, "127.0.0.1", 48411):
        await asyncio.Future()


if __name__ == "__main__":
    threading.Thread(target=lambda: ThreadingHTTPServer(("127.0.0.1", 48410), H).serve_forever(), daemon=True).start()
    log("server", {"http": 48410, "ws": 48411})
    asyncio.run(ws_main())
