# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import logging
from pathlib import Path

import pytest

from draftsage.obs.logging import SafeRotatingFileHandler


def test_rotacao_travada_nao_perde_linhas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "daemon.log"
    h = SafeRotatingFileHandler(path, maxBytes=50, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(message)s"))

    def locked(src: str, dst: str) -> None:
        raise PermissionError(32, "arquivo em uso por outro processo")

    monkeypatch.setattr(h, "rotate", locked)
    logger = logging.getLogger("teste.rotacao")
    logger.addHandler(h)
    logger.propagate = False
    try:
        for i in range(10):
            logger.warning("linha %02d com texto suficiente para rodar", i)
    finally:
        logger.removeHandler(h)
        h.close()
    lines = path.read_text("utf-8").splitlines()
    assert len(lines) == 10
