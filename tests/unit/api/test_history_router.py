"""Unit tests for GET /history/thread/{id}/messages and POST /history/thread/{id}/turn."""

import sqlite3

import pytest
from analytics_agent_api.auth.service_key import get_service_user
from analytics_agent_api.history.router import _utc_now_iso
from analytics_agent_api.main import app
from fastapi.testclient import TestClient

_THREAD_ID = "thread-abc-123"
_USER_ID = "user-42"

_MOCK_SERVICE_USER = {"user_id": _USER_ID}


@pytest.fixture(autouse=True)
def _override_auth():
    """Override get_service_user for all history router tests."""
    app.dependency_overrides[get_service_user] = lambda: _MOCK_SERVICE_USER
    yield
    app.dependency_overrides.pop(get_service_user, None)


def _bootstrap_db(db_path, thread_id: str = _THREAD_ID, user_id: str = _USER_ID) -> None:
    """Create schema and insert a minimal thread + two steps."""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
              id TEXT PRIMARY KEY,
              identifier TEXT NOT NULL UNIQUE,
              metadata TEXT NOT NULL DEFAULT '{}',
              "createdAt" TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS threads (
              id TEXT PRIMARY KEY,
              "createdAt" TEXT NOT NULL,
              name TEXT,
              "userId" TEXT,
              "userIdentifier" TEXT,
              tags TEXT,
              metadata TEXT
            );
            CREATE TABLE IF NOT EXISTS steps (
              id TEXT PRIMARY KEY,
              name TEXT,
              type TEXT NOT NULL,
              "threadId" TEXT NOT NULL,
              "parentId" TEXT,
              streaming INTEGER,
              "waitForAnswer" INTEGER,
              "isError" INTEGER,
              metadata TEXT NOT NULL DEFAULT '{}',
              tags TEXT,
              input TEXT,
              output TEXT,
              "createdAt" TEXT,
              start TEXT,
              "end" TEXT,
              generation TEXT,
              "showInput" TEXT,
              language TEXT
            );
            CREATE TABLE IF NOT EXISTS elements (
              id TEXT PRIMARY KEY,
              "threadId" TEXT,
              type TEXT NOT NULL,
              "chainlitKey" TEXT,
              url TEXT,
              "objectKey" TEXT,
              name TEXT NOT NULL,
              display TEXT NOT NULL,
              size TEXT,
              language TEXT,
              page INTEGER,
              "autoPlay" INTEGER,
              "playerConfig" TEXT,
              "forId" TEXT,
              mime TEXT,
              props TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS feedbacks (
              id TEXT PRIMARY KEY,
              "forId" TEXT NOT NULL,
              value REAL,
              comment TEXT
            );
            """
        )
        now = _utc_now_iso()
        conn.execute(
            'INSERT INTO threads (id, "createdAt", name, "userId", "userIdentifier") VALUES (?, ?, ?, NULL, ?)',
            (thread_id, now, "test thread", user_id),
        )
        from datetime import UTC, datetime, timedelta

        t1 = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        t2 = (datetime.now(UTC) + timedelta(seconds=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
        conn.execute(
            'INSERT INTO steps (id, name, type, "threadId", metadata, output, "createdAt", start, "end") '
            "VALUES (?, ?, ?, ?, '{}', ?, ?, ?, ?)",
            ("s-user", user_id, "user_message", thread_id, "Hello", t1, t1, t1),
        )
        conn.execute(
            'INSERT INTO steps (id, name, type, "threadId", metadata, output, "createdAt", start, "end") '
            "VALUES (?, ?, ?, ?, '{}', ?, ?, ?, ?)",
            ("s-asst", "Assistant", "assistant_message", thread_id, "Hi there", t2, t2, t2),
        )
        conn.commit()
    finally:
        conn.close()


def test_get_messages_returns_role_content_pairs(tmp_path, monkeypatch):
    """GET /history/thread/{id}/messages returns ordered role/content list."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.get(f"/history/thread/{_THREAD_ID}/messages")
    assert resp.status_code == 200
    messages = resp.json()
    assert len(messages) == 2
    assert messages[0] == {"role": "user", "content": "Hello"}
    assert messages[1] == {"role": "assistant", "content": "Hi there"}


def test_get_messages_respects_max_messages(tmp_path, monkeypatch):
    """max_messages param limits the returned messages to the most recent N."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.get(f"/history/thread/{_THREAD_ID}/messages?max_messages=1")
    assert resp.status_code == 200
    messages = resp.json()
    assert len(messages) == 1
    assert messages[0]["role"] == "assistant"


def test_get_messages_missing_thread_returns_empty(tmp_path, monkeypatch):
    """GET for a thread_id that has no rows returns an empty list, not 404."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.get("/history/thread/does-not-exist/messages")
    assert resp.status_code == 200
    assert resp.json() == []


def test_get_messages_db_missing_returns_empty(tmp_path, monkeypatch):
    """When the DB file does not exist yet, the endpoint returns an empty list."""
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: tmp_path / "missing.db")

    client = TestClient(app)
    resp = client.get(f"/history/thread/{_THREAD_ID}/messages")
    assert resp.status_code == 200
    assert resp.json() == []


def test_save_turn_creates_steps(tmp_path, monkeypatch):
    """POST /history/thread/{id}/turn inserts user and assistant step rows."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.post(
        f"/history/thread/{_THREAD_ID}/turn",
        json={
            "user_id": _USER_ID,
            "user_message": "What is the revenue?",
            "assistant_message": "The revenue is $1M.",
            "query_summary_line": "",
            "query_items": [],
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}

    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            'SELECT type, output FROM steps WHERE "threadId" = ? ORDER BY "createdAt" ASC',
            (_THREAD_ID,),
        ).fetchall()
    finally:
        conn.close()

    # existing 2 + new 2
    assert len(rows) == 4
    assert ("user_message", "What is the revenue?") in rows
    assert ("assistant_message", "The revenue is $1M.") in rows


def test_save_turn_creates_thread_if_missing(tmp_path, monkeypatch):
    """POST creates the thread row when it does not exist yet."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    new_thread = "brand-new-thread"
    client = TestClient(app)
    resp = client.post(
        f"/history/thread/{new_thread}/turn",
        json={
            "user_id": _USER_ID,
            "user_message": "Hello new thread",
            "assistant_message": "Got it.",
            "query_summary_line": "",
            "query_items": [],
        },
    )
    assert resp.status_code == 200

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT id FROM threads WHERE id = ?", (new_thread,)).fetchone()
    finally:
        conn.close()

    assert row is not None


def test_save_turn_empty_payload_is_noop(tmp_path, monkeypatch):
    """POST with no messages and no query_items returns ok without writing rows."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.post(
        f"/history/thread/{_THREAD_ID}/turn",
        json={"user_id": _USER_ID, "user_message": "", "assistant_message": ""},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}

    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute('SELECT COUNT(*) FROM steps WHERE "threadId" = ?', (_THREAD_ID,)).fetchone()[0]
    finally:
        conn.close()

    assert count == 2  # unchanged from fixture


def test_save_turn_query_items_persisted(tmp_path, monkeypatch):
    """query_items trigger a QuerySQL custom element row in the elements table."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    client = TestClient(app)
    resp = client.post(
        f"/history/thread/{_THREAD_ID}/turn",
        json={
            "user_id": _USER_ID,
            "user_message": "Run query",
            "assistant_message": "",
            "query_summary_line": "SELECT revenue FROM sales",
            "query_items": [{"sql": "SELECT revenue FROM sales", "rows": []}],
        },
    )
    assert resp.status_code == 200

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            'SELECT name, props FROM elements WHERE "threadId" = ? AND name = "QuerySQL"',
            (_THREAD_ID,),
        ).fetchone()
    finally:
        conn.close()

    assert row is not None
    import json

    props = json.loads(row[1])
    assert props["summary_line"] == "SELECT revenue FROM sales"


def test_unauthenticated_get_messages_returns_401(tmp_path, monkeypatch):
    """GET /history/thread/{id}/messages without service API key returns 401."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    # Remove auth override so the real dependency runs (requires X-Api-Key header)
    app.dependency_overrides.pop(get_service_user, None)
    client = TestClient(app)
    resp = client.get(f"/history/thread/{_THREAD_ID}/messages")
    assert resp.status_code == 401


def test_delete_thread_by_non_owner_returns_403(tmp_path, monkeypatch):
    """DELETE /history/threads/{id} by a different user returns 403."""
    db_path = tmp_path / "chainlit.db"
    _bootstrap_db(db_path)
    monkeypatch.setattr("analytics_agent_api.history.router._get_db_path", lambda: db_path)

    # Override auth to return a different user than the thread owner
    other_user = {"user_id": "other-user"}
    app.dependency_overrides[get_service_user] = lambda: other_user
    client = TestClient(app)
    resp = client.delete(f"/history/threads/{_THREAD_ID}")
    assert resp.status_code == 403
