"""Conexao e schema do SQLite."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

# O DDL e identico ao da versao antiga; so cresce com "IF NOT EXISTS"/ALTER compativeis.
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    chat_id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS watches(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL DEFAULT '',
    term TEXT NOT NULL,
    exclude TEXT NOT NULL DEFAULT '',
    max_price REAL NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS matches(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_id INTEGER,
    ts REAL,
    chat TEXT,
    price REAL,
    link TEXT,
    text TEXT
);
CREATE INDEX IF NOT EXISTS idx_matches_watch ON matches(watch_id);
"""


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path, timeout=10)) as conn:
        conn.row_factory = sqlite3.Row
        yield conn
        conn.commit()


def init_schema(path: Path, admin_chat_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as conn:
        conn.executescript(SCHEMA)
        # Bancos antigos nao tinham dono nas buscas.
        if "user_id" not in [r[1] for r in conn.execute("PRAGMA table_info(watches)")]:
            conn.execute("ALTER TABLE watches ADD COLUMN user_id TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_watches_user ON watches(user_id)")
        if admin_chat_id:
            conn.execute(
                "INSERT OR IGNORE INTO users(chat_id, name, created) VALUES (?, 'Admin', ?)",
                (admin_chat_id, time.time()),
            )
            conn.execute("UPDATE watches SET user_id = ? WHERE user_id = ''", (admin_chat_id,))
