# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""structlog com JSON em arquivo rotativo e console legivel (ADR-17)."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path
from typing import Any

import structlog

from draftsage.obs.redact import redact_processor

_SHARED: list[Any] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
]


def _formatter(renderer: Any) -> logging.Formatter:
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=_SHARED,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            redact_processor,
            renderer,
        ],
    )


class SafeRotatingFileHandler(logging.handlers.RotatingFileHandler):
    """No Windows o rename da rotacao falha se outro processo esta com o arquivo aberto
    (monitor, editor). O handler padrao perde a linha e tenta de novo a cada emit; aqui a
    linha vai para o arquivo atual e a rotacao fica para a proxima tentativa."""

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except OSError:
            if self.stream is None:
                self.stream = self._open()


def configure_logging(
    level: str = "info",
    log_dir: Path | None = None,
    *,
    console: bool = True,
    max_file_mb: float = 5,
    retention_files: int = 5,
) -> None:
    """Configura structlog + logging stdlib (uvicorn, httpx2) com a mesma redacao."""
    structlog.configure(
        processors=[*_SHARED, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
        h.close()
    root.setLevel(level.upper())

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = SafeRotatingFileHandler(
            log_dir / "daemon.log",
            maxBytes=int(max_file_mb * 1024 * 1024),
            backupCount=retention_files,
            encoding="utf-8",
        )
        fh.setFormatter(_formatter(structlog.processors.JSONRenderer()))
        root.addHandler(fh)
    if console:
        ch = logging.StreamHandler()
        ch.setFormatter(_formatter(structlog.dev.ConsoleRenderer(colors=False)))
        root.addHandler(ch)


def get_logger(name: str | None = None) -> Any:
    return structlog.stdlib.get_logger(name)
