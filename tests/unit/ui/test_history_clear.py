"""Unit tests for DELETE /history/threads/{thread_id} — cascade delete behaviour."""

import sqlite3

from analytics_agent_api.history.router import _ensure_sqlite_schema
from analytics_agent_api.main import app
from fastapi.testclient import TestClient


def _count(conn: sqlite3.Connection, table: str, where: str, params: tuple[object, ...]) -> int:
    row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table} WHERE {where}", params).fetchone()
    return int(row[0] if row else 0)


def _insert_history_fixture(db_path) -> None:
    _ensure_sqlite_schema(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            'INSERT INTO users (id, identifier, metadata, "createdAt") VALUES (?, ?, ?, ?)',
            ("u-main", "alice", "{}", "2026-01-01T00:00:00Z"),
        )
        conn.execute(
            'INSERT INTO threads (id, "createdAt", name, "userId", "userIdentifier") VALUES (?, ?, ?, ?, ?)',
            ("t-delete", "2026-01-01T00:00:00Z", "to-delete", "u-main", "alice"),
        )
        conn.execute(
            'INSERT INTO threads (id, "createdAt", name, "userId", "userIdentifier") VALUES (?, ?, ?, ?, ?)',
            ("t-keep", "2026-01-01T00:00:00Z", "to-keep", None, "bob"),
        )
        conn.execute(
            'INSERT INTO steps (id, type, "threadId", metadata, "createdAt") VALUES (?, ?, ?, ?, ?)',
            ("s-delete", "assistant_message", "t-delete", "{}", "2026-01-01T00:00:00Z"),
        )
        conn.execute(
            'INSERT INTO feedbacks (id, "forId", value, comment) VALUES (?, ?, ?, ?)',
            ("f-delete", "s-delete", 1.0, "ok"),
        )
        conn.execute(
            'INSERT INTO elements (id, "threadId", type, name, display, mime, props) VALUES (?, ?, ?, ?, ?, ?, ?)',
            ("e-delete", "t-delete", "custom", "chart", "inline", "application/json", "{}"),
        )
        conn.execute(
            'INSERT INTO steps (id, type, "threadId", metadata, "createdAt") VALUES (?, ?, ?, ?, ?)',
            ("s-keep", "assistant_message", "t-keep", "{}", "2026-01-01T00:00:00Z"),
        )
        conn.commit()
    finally:
        conn.close()


def test_delete_thread_cascades_related_rows_and_keeps_other_thread(tmp_path, monkeypatch):
    """DELETE /history/threads/{id} removes linked rows and preserves other thread data."""
    db_path = tmp_path / "chainlit.db"
    _insert_history_fixture(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.delete("/history/threads/t-delete")
    assert resp.status_code == 200

    conn = sqlite3.connect(db_path)
    try:
        assert _count(conn, "threads", "id = ?", ("t-delete",)) == 0
        assert _count(conn, "steps", '"threadId" = ?', ("t-delete",)) == 0
        assert _count(conn, "elements", '"threadId" = ?', ("t-delete",)) == 0
        assert _count(conn, "feedbacks", "id = ?", ("f-delete",)) == 0

        assert _count(conn, "threads", "id = ?", ("t-keep",)) == 1
        assert _count(conn, "steps", '"threadId" = ?', ("t-keep",)) == 1
    finally:
        conn.close()


def test_delete_thread_missing_id_is_noop(tmp_path, monkeypatch):
    """Deleting a non-existing thread should not raise and should preserve existing rows."""
    db_path = tmp_path / "chainlit.db"
    _insert_history_fixture(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.delete("/history/threads/missing-thread-id")
    assert resp.status_code == 200

    conn = sqlite3.connect(db_path)
    try:
        assert _count(conn, "threads", "id = ?", ("t-delete",)) == 1
        assert _count(conn, "threads", "id = ?", ("t-keep",)) == 1
        assert _count(conn, "steps", '"threadId" = ?', ("t-delete",)) == 1
    finally:
        conn.close()
