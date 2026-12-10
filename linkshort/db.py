"""SQLite access."""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT NOT NULL UNIQUE,
    url         TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    clicks      INTEGER NOT NULL DEFAULT 0,
    owner       TEXT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    name        TEXT PRIMARY KEY,
    hash        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    revoked     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rate_limit (
    name        TEXT PRIMARY KEY,
    tokens      INTEGER NOT NULL,
    last_refill TEXT NOT NULL
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)   # autocommit; explicit BEGIN when needed
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn

def _migrate(conn: sqlite3.Connection) -> None:
    # Add owner column to links if missing
    cur = conn.execute("PRAGMA table_info(links)")
    cols = {row["name"] for row in cur.fetchall()}
    if "owner" not in cols:
        conn.execute("ALTER TABLE links ADD COLUMN owner TEXT NULL")
    # Ensure api_keys and rate_limit tables exist (CREATE IF NOT EXISTS already covers this)
    # No further migration steps needed for now.

