# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import json
import logging
from pathlib import Path

from draftsage.obs import redact
from draftsage.obs.logging import configure_logging, get_logger

PASSWORD = "LockfilePw-123456"
TOKEN = "tok_abcdefghijklmnopqrstuvwxyz012345"


def test_padroes_de_texto() -> None:
    out = redact.redact_text(
        "Authorization: Basic cmlvdDpzZWNyZXQ= e Bearer abc.def key sk-ant-api03-XYZ_9 "
        '--remoting-auth-token=zzz {"puuid":"p-1","summonerId": 42, "gameName": "Fulano"}'
    )
    for secret in (
        "cmlvdDpzZWNyZXQ=",
        "abc.def",
        "sk-ant-api03-XYZ_9",
        "zzz",
        "p-1",
        "42",
        "Fulano",
    ):
        assert secret not in out
    assert "Basic [redacted]" in out


def test_chaves_sensiveis_em_dict() -> None:
    out = redact.redact(
        {"puuid": "x", "summoner_id": 1, "nested": [{"gameName": "a", "tagLine": "b"}], "ok": 5}
    )
    assert out == {
        "puuid": "[redacted]",
        "summoner_id": "[redacted]",
        "nested": [{"gameName": "[redacted]", "tagLine": "[redacted]"}],
        "ok": 5,
    }


def test_segredo_registrado_some() -> None:
    redact.register_secret(PASSWORD)
    assert redact.redact_text(f"url https://riot:{PASSWORD}@127.0.0.1") == (
        "url https://riot:[redacted]@127.0.0.1"
    )


def test_logs_em_arquivo_nao_vazam(tmp_path: Path) -> None:
    redact.register_secret(PASSWORD)
    redact.register_secret(TOKEN)
    configure_logging("debug", tmp_path, console=False)
    log = get_logger("teste")
    log.info("conectado", password=PASSWORD, port=1234, extra=f"token={TOKEN}")
    log.info("payload", data={"puuid": "puuid-fake-1", "championId": 103})
    logging.getLogger("uvicorn.error").warning("header Authorization: Bearer %s", TOKEN)
    try:
        raise RuntimeError(f"falhou com senha {PASSWORD} e sk-ant-secreta")
    except RuntimeError:
        log.exception("erro")
    for h in logging.getLogger().handlers:
        h.flush()
    text = (tmp_path / "daemon.log").read_text(encoding="utf-8")
    for line in text.splitlines():
        json.loads(line)
    assert "championId" in text
    assert "Traceback" in text
    for leaked in (PASSWORD, TOKEN, "sk-ant-secreta", "puuid-fake-1"):
        assert leaked not in text
    configure_logging("info", None, console=False)
