# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""SQLite em WAL com acesso via asyncio.to_thread (ADR-15) e migracoes por PRAGMA user_version."""

from __future__ import annotations

import asyncio
import re
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


class MigrationError(Exception):
    """Falha ao migrar o banco (codigo de saida 5)."""


def load_migrations(directory: Path = MIGRATIONS_DIR) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for f in directory.iterdir():
        m = _MIGRATION_RE.match(f.name)
        if m:
            found.append((int(m.group(1)), f.read_text(encoding="utf-8")))
    found.sort()
    for expected, (version, _) in enumerate(found, start=1):
        if version != expected:
            raise MigrationError(f"migracoes fora de sequencia: esperado {expected:03d}")
    return found


def migrate(conn: sqlite3.Connection, migrations: Sequence[tuple[int, str]]) -> int:
    """Aplica as migracoes pendentes, cada uma numa transacao. Devolve a versao final."""
    current = int(conn.execute("PRAGMA user_version").fetchone()[0])
    latest = migrations[-1][0] if migrations else 0
    if current > latest:
        raise MigrationError(f"banco na versao {current}, mais nova que a suportada ({latest})")
    for version, sql in migrations:
        if version <= current:
            continue
        try:
            conn.execute("BEGIN")
            for stmt in _statements(sql):
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {version}")
            conn.execute("COMMIT")
        except sqlite3.Error as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"migracao {version:03d} falhou: {e}") from e
        current = version
    return current


def _statements(sql: str) -> list[str]:
    # executescript faria COMMIT implicito; separar mantem a migracao numa transacao so.
    out: list[str] = []
    buf = ""
    for line in sql.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if buf.strip():
                out.append(buf)
            buf = ""
    if buf.strip() and not all(
        ln.strip().startswith("--") or not ln.strip() for ln in buf.splitlines()
    ):
        raise MigrationError("instrucao SQL incompleta no fim da migracao")
    return out


class Database:
    """Conexao unica; toda chamada roda numa thread via asyncio.to_thread, serializada por lock."""

    def __init__(self, path: Path | str) -> None:
        self._path = str(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("banco nao aberto")
        return self._conn

    async def open(self, migrations: Sequence[tuple[int, str]] | None = None) -> int:
        """Abre, liga WAL e aplica migracoes. Devolve o user_version final."""
        migs = load_migrations() if migrations is None else migrations
        async with self._lock:
            self._conn, version = await asyncio.to_thread(self._open_sync, migs)
        return version

    def _open_sync(self, migrations: Sequence[tuple[int, str]]) -> tuple[sqlite3.Connection, int]:
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path, check_same_thread=False, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            version = migrate(conn, migrations)
        except BaseException:
            conn.close()
            raise
        return conn, version

    async def close(self) -> None:
        async with self._lock:
            if self._conn is not None:
                await asyncio.to_thread(self._conn.close)
                self._conn = None

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Executa uma escrita (autocommit). Devolve rowcount."""
        async with self._lock:
            cur = await asyncio.to_thread(self.conn.execute, sql, params)
            return cur.rowcount

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        async with self._lock:
            row: sqlite3.Row | None = await asyncio.to_thread(
                lambda: self.conn.execute(sql, params).fetchone()
            )
            return row

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        async with self._lock:
            return await asyncio.to_thread(lambda: self.conn.execute(sql, params).fetchall())
