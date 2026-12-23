# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Sessao LCU: porta, senha e contexto TLS que confia so no riotgames.pem (ADR-05)."""

from __future__ import annotations

import base64
import ssl
from dataclasses import dataclass, field
from pathlib import Path

import httpx2

from draftsage.lcu.discovery import ClientInfo

RIOTGAMES_PEM = Path(__file__).with_name("riotgames.pem")


def lcu_ssl_context(cafile: Path = RIOTGAMES_PEM) -> ssl.SSLContext:
    """Raiz unica = riotgames.pem; sem checagem de hostname (cert emitido para `rclient`).

    O Python 3.13 liga VERIFY_X509_STRICT no contexto padrao, e a raiz da Riot nao tem
    Authority Key Identifier ("Missing Authority Key Identifier"). Desligamos so essa flag;
    a cadeia continua validada contra o pem (conferido ao vivo em 2026-12-22).
    """
    ctx = ssl.create_default_context(cafile=str(cafile))
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


@dataclass
class LcuSession:
    port: int
    password: str = field(repr=False)
    protocol: str = "https"
    ssl_ctx: ssl.SSLContext | None = field(default=None, repr=False)

    @classmethod
    def from_info(cls, info: ClientInfo, ssl_ctx: ssl.SSLContext | None = None) -> LcuSession:
        return cls(info.port, info.password.get_secret_value(), info.protocol, ssl_ctx)

    @property
    def tls(self) -> bool:
        return self.protocol == "https"

    @property
    def base_url(self) -> str:
        return f"{self.protocol}://127.0.0.1:{self.port}"

    @property
    def ws_url(self) -> str:
        return f"{'wss' if self.tls else 'ws'}://127.0.0.1:{self.port}/"

    @property
    def auth_header(self) -> str:
        raw = base64.b64encode(f"riot:{self.password}".encode()).decode()
        return f"Basic {raw}"

    def context(self) -> ssl.SSLContext | None:
        if not self.tls:
            return None
        if self.ssl_ctx is None:
            self.ssl_ctx = lcu_ssl_context()
        return self.ssl_ctx

    def http_client(
        self, transport: httpx2.AsyncBaseTransport | None = None, timeout: float = 5.0
    ) -> httpx2.AsyncClient:
        ctx = self.context()
        return httpx2.AsyncClient(
            base_url=self.base_url,
            auth=httpx2.BasicAuth("riot", self.password),
            verify=ctx if ctx is not None else True,
            timeout=timeout,
            transport=transport,
            trust_env=False,
            headers={"Accept": "application/json"},
        )
