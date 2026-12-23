# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from draftsage.storage.db import Database, MigrationError, load_migrations, migrate

TABLES = {
    "build_cache",
    "audit_log",
    "llm_usage",
    "risk_acks",
    "matchup_cache",
    "lane_prior_cache",
}
LATEST = len(load_migrations())


@pytest.mark.asyncio
async def test_open_applies_migrations_with_wal(tmp_path: Path) -> None:
    db = Database(tmp_path / "sub" / "state.db")
    assert await db.open() == LATEST
    rows = await db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")
    assert {r["name"] for r in rows} >= TABLES
    mode = await db.fetchone("PRAGMA journal_mode")
    assert mode is not None and mode[0] == "wal"
    n = await db.execute(
        "INSERT INTO risk_acks (feature, ack_text_version, app_version, acked_at) "
        "VALUES (?, ?, ?, ?)",
        ("auto_lock", "1", "0.1.0", "2026-12-22T00:00:00Z"),
    )
    assert n == 1
    await db.close()

    again = Database(tmp_path / "sub" / "state.db")
    assert await again.open() == LATEST  # idempotente
    row = await again.fetchone("SELECT feature FROM risk_acks")
    assert row is not None and row["feature"] == "auto_lock"
    await again.close()


@pytest.mark.asyncio
async def test_failed_migration_rolls_back(tmp_path: Path) -> None:
    bad = "CREATE TABLE ok_table (x INTEGER);\nSELECT * FROM nope;\n"
    migs = [*load_migrations(), (LATEST + 1, bad)]
    db = Database(tmp_path / "state.db")
    with pytest.raises(MigrationError):
        await db.open(migs)
    conn = sqlite3.connect(tmp_path / "state.db")
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == LATEST
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        assert "ok_table" not in names
        assert "build_cache" in names
    finally:
        conn.close()


def test_newer_database_is_rejected() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute("PRAGMA user_version = 99")
    with pytest.raises(MigrationError):
        migrate(conn, load_migrations())
    conn.close()


def test_migrations_must_be_sequential(tmp_path: Path) -> None:
    (tmp_path / "001_a.sql").write_text("CREATE TABLE a (x);", encoding="utf-8")
    (tmp_path / "003_c.sql").write_text("CREATE TABLE c (x);", encoding="utf-8")
    (tmp_path / "leia-me.txt").write_text("ignorado", encoding="utf-8")
    with pytest.raises(MigrationError):
        load_migrations(tmp_path)


def test_incomplete_statement_is_rejected() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    with pytest.raises(MigrationError):
        migrate(conn, [(1, "CREATE TABLE a (x)")])
    conn.close()


@pytest.mark.asyncio
async def test_closed_database_raises() -> None:
    db = Database(":memory:")
    with pytest.raises(RuntimeError):
        await db.fetchone("SELECT 1")
    await db.open()
    row = await db.fetchone("SELECT 1 AS um")
    assert row is not None and row["um"] == 1
    await db.close()
    await db.close()
