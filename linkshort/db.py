"""SQLite access."""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS links (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT NOT NULL UNIQUE,
    url         TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    clicks      INTEGER NOT NULL DEFAULT 0
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)   # autocommit; explicit BEGIN when needed
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    # Migration handling
    cur = conn.execute('PRAGMA user_version')
    version = cur.fetchone()[0]
    if version < 1:
        # Create keys table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS keys (
                name TEXT PRIMARY KEY,
                hash TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                tokens INTEGER NOT NULL DEFAULT 10,
                last_refill INTEGER NOT NULL
            )
        ''')
        # Add owner column to links
        conn.execute('ALTER TABLE links ADD COLUMN owner TEXT')
        conn.execute('PRAGMA user_version = 1')
    return conn
