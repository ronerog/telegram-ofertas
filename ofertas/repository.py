"""Todo o acesso ao banco passa por aqui (SQL sempre parametrizado)."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from ofertas.db import connect

Row = sqlite3.Row


class Repository:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def _all(self, sql: str, args: tuple = ()) -> list[Row]:
        with connect(self.db_path) as conn:
            return conn.execute(sql, args).fetchall()

    def _one(self, sql: str, args: tuple = ()) -> Row | None:
        with connect(self.db_path) as conn:
            return conn.execute(sql, args).fetchone()

    def _run(self, sql: str, args: tuple = ()) -> int:
        with connect(self.db_path) as conn:
            return conn.execute(sql, args).rowcount

    # -------------------------------------------------------------- usuarios

    def user_exists(self, chat_id: str) -> bool:
        return self._one("SELECT 1 FROM users WHERE chat_id = ?", (chat_id,)) is not None

    def count_users(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM users")["n"]

    def insert_user(self, chat_id: str, name: str) -> None:
        self._run(
            "INSERT OR IGNORE INTO users(chat_id, name, created) VALUES (?, ?, ?)",
            (chat_id, name, time.time()),
        )

    def list_users(self) -> list[Row]:
        return self._all("SELECT * FROM users ORDER BY created")

    def users_with_watch_count(self) -> list[Row]:
        return self._all(
            "SELECT u.chat_id, u.name, COUNT(w.id) AS n FROM users u "
            "LEFT JOIN watches w ON w.user_id = u.chat_id GROUP BY u.chat_id ORDER BY u.created"
        )

    def delete_user_cascade(self, chat_id: str) -> None:
        with connect(self.db_path) as conn:
            conn.execute("DELETE FROM watches WHERE user_id = ?", (chat_id,))
            conn.execute("DELETE FROM users WHERE chat_id = ?", (chat_id,))

    # -------------------------------------------------------------- buscas

    def count_watches(self, user_id: str) -> int:
        return self._one("SELECT COUNT(*) AS n FROM watches WHERE user_id = ?", (user_id,))["n"]

    def insert_watch(self, user_id: str, term: str, exclude: str, max_price: float) -> None:
        self._run(
            "INSERT INTO watches(user_id, term, exclude, max_price) VALUES (?, ?, ?, ?)",
            (user_id, term, exclude, max_price),
        )

    def active_watches(self) -> list[Row]:
        return self._all("SELECT * FROM watches WHERE active = 1")

    def user_watches(self, user_id: str) -> list[Row]:
        return self._all("SELECT *, '' AS uname FROM watches WHERE user_id = ? ORDER BY id", (user_id,))

    def all_watches_with_user(self) -> list[Row]:
        return self._all(
            "SELECT w.*, COALESCE(u.name, '?') AS uname FROM watches w "
            "LEFT JOIN users u ON u.chat_id = w.user_id ORDER BY w.user_id, w.id"
        )

    def owns_watch(self, user_id: str, watch_id: int) -> bool:
        return self._one("SELECT 1 FROM watches WHERE id = ? AND user_id = ?", (watch_id, user_id)) is not None

    def watch_exists(self, watch_id: int) -> bool:
        return self._one("SELECT 1 FROM watches WHERE id = ?", (watch_id,)) is not None

    def set_active(self, watch_id: int, active: bool) -> None:
        self._run("UPDATE watches SET active = ? WHERE id = ?", (1 if active else 0, watch_id))

    def toggle_active(self, watch_id: int) -> None:
        self._run("UPDATE watches SET active = 1 - active WHERE id = ?", (watch_id,))

    def delete_watch(self, watch_id: int) -> None:
        self._run("DELETE FROM watches WHERE id = ?", (watch_id,))

    # -------------------------------------------------------------- alertas

    def insert_match(self, watch_id: int, chat: str, price: float, link: str, text: str) -> None:
        self._run(
            "INSERT INTO matches(watch_id, ts, chat, price, link, text) VALUES (?, ?, ?, ?, ?, ?)",
            (watch_id, time.time(), chat, price, link, text),
        )

    def recent_matches(self, user_id: str | None, limit: int = 30) -> list[Row]:
        """Ultimos alertas de um usuario, ou de todos (user_id=None, visao do admin)."""
        if user_id is None:
            return self._all(
                "SELECT m.*, w.term FROM matches m LEFT JOIN watches w ON w.id = m.watch_id ORDER BY m.id DESC LIMIT ?",
                (limit,),
            )
        return self._all(
            "SELECT m.*, w.term FROM matches m JOIN watches w ON w.id = m.watch_id "
            "WHERE w.user_id = ? ORDER BY m.id DESC LIMIT ?",
            (user_id, limit),
        )

    # -------------------------------------------------------------- backup

    def backup_to(self, dst: Path) -> None:
        with closing(sqlite3.connect(self.db_path)) as src, closing(sqlite3.connect(dst)) as out:
            src.backup(out)
