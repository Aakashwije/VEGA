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
    route TEXT,                  -- local | cloud (assistant only)
    reason TEXT                  -- why the router chose it (assistant only)
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    text TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,  -- always in the prompt
    embedding BLOB                      -- float32 vector; NULL until embedded
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'indexing',  -- indexing | ready | failed
    error TEXT,
    chars INTEGER NOT NULL DEFAULT 0,
    chunks INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    ts REAL NOT NULL,
    text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
"""

# Columns added after the first release: (table, column, definition).
MIGRATIONS = [
    ("messages", "reason", "TEXT"),
    ("facts", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("facts", "embedding", "BLOB"),
    # JSON: the tool calls and results behind an assistant reply. Messages from before
    # it existed are marked "legacy": their replies lack the tool calls behind them,
    # which teaches the model to say "Done" without doing anything, so they're kept
    # out of its history (they still show in the dashboard).
    ("messages", "trace", "TEXT", "UPDATE messages SET trace = 'legacy'"),
]


class Memory:
    def __init__(self, path: Path):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)
            for table, column, definition, *then in MIGRATIONS:
                cols = {r["name"] for r in self._db.execute(f"PRAGMA table_info({table})")}
                if column not in cols:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                    for sql in then:
                        self._db.execute(sql)
            self._db.commit()

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur

    # conversation
    def add_message(self, role: str, content: str, route: str | None = None,
                    reason: str | None = None, trace: str | None = None) -> int:
        return self._exec(
            "INSERT INTO messages (ts, role, content, route, reason, trace) VALUES (?, ?, ?, ?, ?, ?)",
            (time.time(), role, content, route, reason, trace),
        ).lastrowid

    def recent_messages(self, limit: int = 20) -> list[dict]:
        rows = self._exec(
            "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def messages_after(self, message_id: int) -> list[dict]:
        rows = self._exec("SELECT * FROM messages WHERE id > ? ORDER BY id", (message_id,)).fetchall()
        return [dict(r) for r in rows]

    def messages_since(self, ts: float) -> list[dict]:
        rows = self._exec("SELECT * FROM messages WHERE ts >= ? ORDER BY id", (ts,)).fetchall()
        return [dict(r) for r in rows]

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
        return [dict(r) for r in self._exec("SELECT id, ts, text, pinned FROM facts ORDER BY id")]

    def fact_vectors(self) -> list[dict]:
        """Facts with their stored embedding (bytes, or None if not embedded yet)."""
        return [dict(r) for r in self._exec("SELECT id, ts, text, pinned, embedding FROM facts ORDER BY id")]

    def set_fact_embedding(self, fact_id: int, blob: bytes) -> None:
        self._exec("UPDATE facts SET embedding = ? WHERE id = ?", (blob, fact_id))

    def update_fact(self, fact_id: int, text: str) -> bool:
        text = text.strip()
        if not text:
            return False
        # The old embedding describes the old text.
        return self._exec("UPDATE facts SET text = ?, embedding = NULL WHERE id = ?",
                          (text, fact_id)).rowcount > 0

    def set_fact_pinned(self, fact_id: int, pinned: bool) -> bool:
        return self._exec("UPDATE facts SET pinned = ? WHERE id = ?",
                          (1 if pinned else 0, fact_id)).rowcount > 0

    def delete_fact(self, fact_id: int) -> bool:
        return self._exec("DELETE FROM facts WHERE id = ?", (fact_id,)).rowcount > 0

    # documents
    def add_document(self, name: str, path: str) -> int:
        return self._exec("INSERT INTO documents (ts, name, path) VALUES (?, ?, ?)",
                          (time.time(), name, path)).lastrowid

    def add_chunks(self, doc_id: int, first_ord: int, texts: list[str], blobs: list[bytes]) -> None:
        with self._lock:
            self._db.executemany(
                "INSERT INTO chunks (doc_id, ord, text, embedding) VALUES (?, ?, ?, ?)",
                [(doc_id, first_ord + i, t, b) for i, (t, b) in enumerate(zip(texts, blobs, strict=True))],
            )
            self._db.commit()

    def finish_document(self, doc_id: int, chars: int, chunks: int) -> None:
        self._exec("UPDATE documents SET status = 'ready', chars = ?, chunks = ? WHERE id = ?",
                   (chars, chunks, doc_id))

    def fail_document(self, doc_id: int, error: str) -> None:
        self._exec("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        self._exec("UPDATE documents SET status = 'failed', error = ? WHERE id = ?", (error, doc_id))

    def document(self, doc_id: int) -> dict | None:
        row = self._exec("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return dict(row) if row else None

    def documents(self) -> list[dict]:
        return [dict(r) for r in self._exec("SELECT * FROM documents ORDER BY id DESC")]

    def has_documents(self) -> bool:
        return self._exec("SELECT 1 FROM documents WHERE status = 'ready' LIMIT 1").fetchone() is not None

    def delete_document(self, doc_id: int) -> bool:
        self._exec("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
        return self._exec("DELETE FROM documents WHERE id = ?", (doc_id,)).rowcount > 0

    def chunk_vectors(self) -> list[dict]:
        """Every searchable chunk with its document name and embedding."""
        return [dict(r) for r in self._exec(
            "SELECT c.id, c.doc_id, c.ord, c.text, c.embedding, d.name FROM chunks c "
            "JOIN documents d ON d.id = c.doc_id WHERE d.status = 'ready'")]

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
