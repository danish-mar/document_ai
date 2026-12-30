"""SQLite database initialization and repository helpers."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from flask import current_app, g

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER NOT NULL DEFAULT 1,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    page_number INTEGER NOT NULL DEFAULT 1,
    section_label TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL DEFAULT 'document',
    doc_id INTEGER,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    model_used TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_scope ON messages(mode, doc_id);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection with foreign keys enabled."""
    if "db" not in g:
        db_path = Path(current_app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    """Close the per-request database connection if open."""
    conn: sqlite3.Connection | None = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db() -> None:
    """Create tables and seed default settings if missing."""
    conn = get_db()
    conn.executescript(SCHEMA_SQL)

    defaults = {
        "model_id": current_app.config.get(
            "XKIRO_DEFAULT_MODEL", "deepseek/deepseek-v4.1-flash-free"
        ),
        "top_k": "8",
        "temperature": "0.2",
        "api_key": "",
    }
    for key, value in defaults.items():
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )
    conn.commit()


def get_settings() -> dict[str, Any]:
    """Load persisted settings, falling back to environment config for API key."""
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    raw = {row["key"]: row["value"] for row in rows}

    stored_key = raw.get("api_key", "").strip()
    env_key = current_app.config.get("XKIRO_API_KEY", "").strip()
    effective_key = stored_key or env_key

    return {
        "model_id": raw.get("model_id")
        or current_app.config.get("XKIRO_DEFAULT_MODEL", "deepseek/deepseek-v4.1-flash-free"),
        "top_k": max(1, min(20, int(raw.get("top_k", "8")))),
        "temperature": max(0.0, min(1.5, float(raw.get("temperature", "0.2")))),
        "has_api_key": bool(effective_key),
        "api_key_source": "settings" if stored_key else ("env" if env_key else "none"),
        "api_key_masked": _mask_key(effective_key) if effective_key else "",
        "_effective_api_key": effective_key,
    }


def update_settings(updates: dict[str, Any]) -> None:
    """Persist allowed settings keys."""
    conn = get_db()
    allowed = {"model_id", "top_k", "temperature", "api_key"}
    for key, value in updates.items():
        if key not in allowed:
            continue
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )
    conn.commit()


def _mask_key(key: str) -> str:
    if len(key) <= 10:
        return "*" * len(key)
    return f"{key[:6]}...{key[-4:]}"


def create_document(
    filename: str,
    stored_path: str,
    file_type: str,
    file_size_bytes: int,
    page_count: int,
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Insert a document and its parsed chunks atomically."""
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO documents (filename, stored_path, file_type, file_size_bytes, page_count, chunk_count)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (filename, stored_path, file_type, file_size_bytes, page_count, len(chunks)),
    )
    doc_id = cur.lastrowid
    conn.executemany(
        """
        INSERT INTO chunks (doc_id, chunk_index, page_number, section_label, content)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (
                doc_id,
                c["chunk_index"],
                c["page_number"],
                c["section_label"],
                c["content"],
            )
            for c in chunks
        ],
    )
    conn.commit()
    return get_document(doc_id)  # type: ignore[return-value]


def list_documents() -> list[dict[str, Any]]:
    """Return all uploaded documents ordered newest first."""
    conn = get_db()
    rows = conn.execute(
        """
        SELECT id, filename, file_type, file_size_bytes, page_count, chunk_count, created_at
        FROM documents
        ORDER BY id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def get_document(doc_id: int) -> dict[str, Any] | None:
    """Fetch a single document metadata record."""
    conn = get_db()
    row = conn.execute(
        """
        SELECT id, filename, stored_path, file_type, file_size_bytes, page_count, chunk_count, created_at
        FROM documents
        WHERE id = ?
        """,
        (doc_id,),
    ).fetchone()
    return dict(row) if row else None


def delete_document(doc_id: int) -> str | None:
    """Delete a document (cascades to chunks & messages) and return its stored file path."""
    doc = get_document(doc_id)
    if not doc:
        return None
    conn = get_db()
    conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    conn.commit()
    return doc["stored_path"]


def get_chunks(doc_id: int | None = None) -> list[dict[str, Any]]:
    """Return chunks for a specific document or across all documents."""
    conn = get_db()
    if doc_id is not None:
        rows = conn.execute(
            """
            SELECT c.id, c.doc_id, d.filename, c.chunk_index, c.page_number, c.section_label, c.content
            FROM chunks c
            JOIN documents d ON d.id = c.doc_id
            WHERE c.doc_id = ?
            ORDER BY c.chunk_index ASC
            """,
            (doc_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT c.id, c.doc_id, d.filename, c.chunk_index, c.page_number, c.section_label, c.content
            FROM chunks c
            JOIN documents d ON d.id = c.doc_id
            ORDER BY c.doc_id ASC, c.chunk_index ASC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def add_message(
    mode: str,
    doc_id: int | None,
    role: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
    model_used: str = "",
) -> dict[str, Any]:
    """Persist a chat message and return its serialized form."""
    conn = get_db()
    cur = conn.execute(
        """
        INSERT INTO messages (mode, doc_id, role, content, citations_json, model_used)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (mode, doc_id, role, content, json.dumps(citations or []), model_used),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, mode, doc_id, role, content, citations_json, model_used, created_at FROM messages WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return _serialize_message(row)


def list_messages(mode: str, doc_id: int | None = None) -> list[dict[str, Any]]:
    """Return chat history for a given mode and optional document ID."""
    conn = get_db()
    if doc_id is not None:
        rows = conn.execute(
            """
            SELECT id, mode, doc_id, role, content, citations_json, model_used, created_at
            FROM messages
            WHERE mode = ? AND doc_id = ?
            ORDER BY id ASC
            """,
            (mode, doc_id),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, mode, doc_id, role, content, citations_json, model_used, created_at
            FROM messages
            WHERE mode = ? AND doc_id IS NULL
            ORDER BY id ASC
            """,
            (mode,),
        ).fetchall()
    return [_serialize_message(r) for r in rows]


def clear_messages(mode: str, doc_id: int | None = None) -> None:
    """Clear chat history for a given scope."""
    conn = get_db()
    if doc_id is not None:
        conn.execute(
            "DELETE FROM messages WHERE mode = ? AND doc_id = ?", (mode, doc_id)
        )
    else:
        conn.execute("DELETE FROM messages WHERE mode = ? AND doc_id IS NULL", (mode,))
    conn.commit()


def _serialize_message(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["citations"] = json.loads(data.pop("citations_json", "[]") or "[]")
    return data
