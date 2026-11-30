"""Persistent memory: conversation log, long-term facts and notes (SQLite)."""

import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    role TEXT NOT NULL,          -- user | assistant
    content TEXT NOT NULL,
    route TEXT                   -- local | cloud (assistant only)
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
"""


class Memory:
    def __init__(self, path: Path):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur

    # conversation
    def add_message(self, role: str, content: str, route: str | None = None) -> None:
        self._exec(
            "INSERT INTO messages (ts, role, content, route) VALUES (?, ?, ?, ?)",
            (time.time(), role, content, route),
        )

    def recent_messages(self, limit: int = 20) -> list[dict]:
        rows = self._exec(
            "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def clear_messages(self) -> None:
        self._exec("DELETE FROM messages")

    # long-term facts
    def add_fact(self, text: str) -> int:
        text = text.strip()
        existing = self._exec(
            "SELECT id FROM facts WHERE lower(text) = lower(?)", (text,)
        ).fetchone()
        if existing:
            return existing["id"]
        return self._exec(
            "INSERT INTO facts (ts, text) VALUES (?, ?)", (time.time(), text)
        ).lastrowid

    def facts(self) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM facts ORDER BY id")]

    def update_fact(self, fact_id: int, text: str) -> bool:
        text = text.strip()
        if not text:
            return False
        return self._exec("UPDATE facts SET text = ? WHERE id = ?", (text, fact_id)).rowcount > 0

    def delete_fact(self, fact_id: int) -> bool:
        return self._exec("DELETE FROM facts WHERE id = ?", (fact_id,)).rowcount > 0

    # notes / to-dos
    def add_note(self, text: str) -> int:
        return self._exec(
            "INSERT INTO notes (ts, text) VALUES (?, ?)", (time.time(), text.strip())
        ).lastrowid

    def notes(self, include_done: bool = False) -> list[dict]:
        sql = "SELECT * FROM notes" + ("" if include_done else " WHERE done = 0")
        return [dict(r) for r in self._exec(sql + " ORDER BY id")]

    def complete_note(self, note_id: int) -> bool:
        return self.set_note_done(note_id, True)

    def set_note_done(self, note_id: int, done: bool) -> bool:
        return self._exec(
            "UPDATE notes SET done = ? WHERE id = ?", (1 if done else 0, note_id)
        ).rowcount > 0

    def delete_note(self, note_id: int) -> bool:
        return self._exec("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount > 0
