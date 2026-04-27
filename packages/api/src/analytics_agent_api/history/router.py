# 파일 위치: packages/api/src/analytics_agent_api/history/router.py
# 목적: Chainlit SQLite 대화 이력을 읽고 저장하는 API 엔드포인트를 제공한다.
# Worker와 UI는 SQLite에 직접 접근하지 않고 이 라우터를 통해 이력을 읽고 쓴다.

import contextlib
import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from analytics_agent_api.auth.service_key import get_service_user
from analytics_agent_api.settings import get_api_setting_section

router = APIRouter(prefix="/history", tags=["history"], dependencies=[Depends(get_service_user)])

_SQLITE_CONNECT_TIMEOUT_S = 1.0
_SQLITE_BUSY_TIMEOUT_MS = 2000

_PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _get_db_path() -> Path:
    """Resolve the Chainlit SQLite DB path from TOML config."""
    data_cfg = get_api_setting_section("chainlit").get("data", {})
    raw = data_cfg.get("sqlite_path", "db/chainlit.db")
    p = Path(raw)
    return p if p.is_absolute() else (_PROJECT_ROOT / p).resolve()


# ---------------------------------------------------------------------------
# Generic SQLite helpers
# ---------------------------------------------------------------------------


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _json_loads_or_default(raw: object, default: Any) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _fetchone_dict(conn: sqlite3.Connection, query: str, parameters: tuple = ()) -> dict | None:
    row = conn.execute(query, parameters).fetchone()
    if row is None:
        return None
    return dict(row)


def _normalize_timestamp(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    parsed = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    return parsed.isoformat().replace("+00:00", "Z")


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=_SQLITE_CONNECT_TIMEOUT_S)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {_SQLITE_BUSY_TIMEOUT_MS}")
    return conn


# ---------------------------------------------------------------------------
# Schema bootstrap
# ---------------------------------------------------------------------------


def _ensure_sqlite_schema(db_path: Path) -> None:
    """Ensure the minimal Chainlit SQLite schema exists."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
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
              metadata TEXT,
              FOREIGN KEY ("userId") REFERENCES users (id) ON DELETE SET NULL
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
              "defaultOpen" INTEGER,
              "autoCollapse" INTEGER,
              generation TEXT,
              "showInput" TEXT,
              language TEXT,
              FOREIGN KEY ("threadId") REFERENCES threads (id) ON DELETE CASCADE,
              FOREIGN KEY ("parentId") REFERENCES steps (id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS feedbacks (
              id TEXT PRIMARY KEY,
              "forId" TEXT NOT NULL,
              value REAL,
              comment TEXT,
              FOREIGN KEY ("forId") REFERENCES steps (id) ON DELETE CASCADE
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
              props TEXT NOT NULL DEFAULT '{}',
              FOREIGN KEY ("threadId") REFERENCES threads (id) ON DELETE CASCADE,
              FOREIGN KEY ("forId") REFERENCES steps (id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_threads_user_id ON threads ("userId");
            CREATE INDEX IF NOT EXISTS idx_steps_thread_id ON steps ("threadId");
            CREATE INDEX IF NOT EXISTS idx_feedbacks_for_id ON feedbacks ("forId");
            CREATE INDEX IF NOT EXISTS idx_elements_thread_id ON elements ("threadId");
            """
        )
        existing_cols = {row[1] for row in conn.execute('PRAGMA table_info("steps")').fetchall()}
        if "defaultOpen" not in existing_cols:
            conn.execute('ALTER TABLE steps ADD COLUMN "defaultOpen" INTEGER')
        if "autoCollapse" not in existing_cols:
            conn.execute('ALTER TABLE steps ADD COLUMN "autoCollapse" INTEGER')
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Phase 1 helpers: thread message history read/write
# ---------------------------------------------------------------------------


def _step_to_raw_chat_message(step: dict[str, Any]) -> dict[str, str] | None:
    """Convert a Chainlit step row to a role/content dict without sanitization."""
    role_raw = (step.get("type") or step.get("role") or step.get("name") or "").lower()

    if role_raw in {"user_message", "user"} or "user" in role_raw or "human" in role_raw:
        role = "user"
        content = step.get("output") or step.get("input") or step.get("content") or step.get("message") or ""
    elif role_raw in {"assistant_message", "assistant"} or "assistant" in role_raw or "ai" in role_raw:
        role = "assistant"
        content = step.get("output") or step.get("content") or step.get("message") or step.get("input") or ""
    elif "system" in role_raw:
        role = "system"
        content = step.get("output") or step.get("input") or step.get("content") or step.get("message") or ""
    else:
        return None

    if not isinstance(content, str) or not content.strip():
        return None

    return {"role": role, "content": content}


def _load_history_rows(thread_id: str, max_messages: int) -> list[dict[str, str]]:
    db_path = _get_db_path()
    if not db_path.exists():
        return []

    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT type, name, input, output, "createdAt", start
            FROM steps
            WHERE "threadId" = ?
            ORDER BY COALESCE("createdAt", start, '') ASC, id ASC
            """,
            (thread_id,),
        ).fetchall()
    finally:
        conn.close()

    messages: list[dict[str, str]] = []
    for row in rows:
        converted = _step_to_raw_chat_message(dict(row))
        if converted:
            messages.append(converted)

    return messages[-max_messages:] if max_messages > 0 else messages


def _ensure_thread_row(
    conn: sqlite3.Connection,
    *,
    thread_id: str,
    user_identifier: str,
    thread_name: str,
) -> None:
    existing = conn.execute("SELECT id FROM threads WHERE id = ?", (thread_id,)).fetchone()
    if existing:
        return

    conn.execute(
        """
        INSERT INTO threads (id, "createdAt", name, "userId", "userIdentifier", tags, metadata)
        VALUES (?, ?, ?, NULL, ?, NULL, NULL)
        """,
        (thread_id, _utc_now_iso(), thread_name, user_identifier),
    )


def _touch_thread_row(conn: sqlite3.Connection, *, thread_id: str) -> None:
    conn.execute(
        'UPDATE threads SET "createdAt" = ? WHERE id = ?',
        (_utc_now_iso(), thread_id),
    )


def _insert_step(
    conn: sqlite3.Connection,
    *,
    thread_id: str,
    step_type: str,
    name: str,
    output_text: str,
) -> str:
    now = _utc_now_iso()
    step_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO steps (
            id, name, type, "threadId", "parentId", streaming, "waitForAnswer",
            "isError", metadata, tags, input, output, "createdAt", start, "end",
            generation, "showInput", language
        )
        VALUES (?, ?, ?, ?, NULL, 0, 0, 0, '{}', NULL, '', ?, ?, ?, ?, NULL, NULL, NULL)
        """,
        (step_id, name, step_type, thread_id, output_text, now, now, now),
    )
    return step_id


def _insert_custom_query_element(
    conn: sqlite3.Connection,
    *,
    thread_id: str,
    step_id: str,
    summary_line: str,
    query_items: list[dict[str, Any]],
) -> None:
    payload = {
        "summary_line": str(summary_line or "").strip(),
        "items": [item for item in query_items if isinstance(item, dict)],
    }
    conn.execute(
        """
        INSERT OR REPLACE INTO elements (id, "threadId", type, name, display, "forId", mime, props)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            thread_id,
            "custom",
            "QuerySQL",
            "inline",
            step_id,
            "application/json",
            json.dumps(payload, ensure_ascii=False, default=str),
        ),
    )


def _save_turn_rows(
    thread_id: str,
    user_id: str,
    user_message: str,
    assistant_message: str,
    query_summary_line: str,
    query_items: list[dict[str, Any]],
) -> None:
    db_path = _get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")

        _ensure_thread_row(
            conn,
            thread_id=thread_id,
            user_identifier=user_id,
            thread_name=(user_message or "새 대화").strip()[:40],
        )

        if user_message:
            _insert_step(
                conn,
                thread_id=thread_id,
                step_type="user_message",
                name=user_id or "user",
                output_text=user_message,
            )

        assistant_step_id = ""
        if assistant_message:
            assistant_step_id = _insert_step(
                conn,
                thread_id=thread_id,
                step_type="assistant_message",
                name="Assistant",
                output_text=assistant_message,
            )
        elif query_items:
            assistant_step_id = _insert_step(
                conn,
                thread_id=thread_id,
                step_type="assistant_message",
                name="Assistant",
                output_text="",
            )

        if assistant_step_id and query_items:
            with contextlib.suppress(sqlite3.Error):
                _insert_custom_query_element(
                    conn,
                    thread_id=thread_id,
                    step_id=assistant_step_id,
                    summary_line=query_summary_line,
                    query_items=query_items,
                )

        _touch_thread_row(conn, thread_id=thread_id)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Phase 2 helpers: user/thread/feedback/element CRUD
# ---------------------------------------------------------------------------


def _get_user_by_identifier_sync(identifier: str) -> dict | None:
    db_path = _get_db_path()
    if not db_path.exists():
        return None
    conn = _connect(db_path)
    try:
        row = _fetchone_dict(
            conn,
            'SELECT id, identifier, metadata, "createdAt" FROM users WHERE identifier = ? LIMIT 1',
            (identifier,),
        )
    finally:
        conn.close()
    if not row:
        return None
    metadata = _json_loads_or_default(row.get("metadata"), {})
    return {
        "id": str(row["id"]),
        "identifier": str(row["identifier"]),
        "display_name": metadata.get("name") if isinstance(metadata, dict) else None,
        "metadata": metadata if isinstance(metadata, dict) else {},
        "createdAt": str(row["createdAt"]),
    }


def _create_user_sync(identifier: str, metadata: dict) -> dict:
    existing = _get_user_by_identifier_sync(identifier)
    if existing:
        # Upsert: merge new metadata into existing so identity fields
        # (name, roles, department_id) stay in sync with LDAP on re-login.
        merged = {**existing.get("metadata", {}), **metadata}
        db_path = _get_db_path()
        if db_path.exists():
            conn = _connect(db_path)
            try:
                conn.execute(
                    "UPDATE users SET metadata = ? WHERE identifier = ?",
                    (json.dumps(merged, ensure_ascii=False), identifier),
                )
                conn.commit()
            finally:
                conn.close()
        existing["metadata"] = merged
        existing["display_name"] = merged.get("name") if isinstance(merged, dict) else None
        return existing

    db_path = _get_db_path()
    _ensure_sqlite_schema(db_path)

    user_id = os.urandom(16).hex()
    created_at = _utc_now_iso()
    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            'INSERT INTO users (id, identifier, metadata, "createdAt") VALUES (?, ?, ?, ?)',
            (user_id, identifier, json.dumps(metadata, ensure_ascii=False), created_at),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "id": user_id,
        "identifier": identifier,
        "display_name": metadata.get("name") if isinstance(metadata, dict) else None,
        "metadata": metadata,
        "createdAt": created_at,
    }


def _load_elements_for_thread(conn: sqlite3.Connection, thread_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT
          id, "threadId", type, "chainlitKey", url, "objectKey", name, display,
          size, language, page, "autoPlay", "playerConfig", "forId", mime, props
        FROM elements
        WHERE "threadId" = ?
        """,
        (thread_id,),
    ).fetchall()
    elements: list[dict] = []
    for row in rows:
        item = dict(row)
        item["props"] = _json_loads_or_default(item.get("props"), {})
        elements.append(
            {
                "id": item["id"],
                "threadId": item["threadId"],
                "type": item["type"],
                "chainlitKey": item.get("chainlitKey"),
                "url": item.get("url"),
                "objectKey": item.get("objectKey"),
                "name": item["name"],
                "display": item["display"],
                "size": item.get("size"),
                "language": item.get("language"),
                "page": item.get("page"),
                "autoPlay": item.get("autoPlay"),
                "playerConfig": item.get("playerConfig"),
                "forId": item.get("forId"),
                "mime": item.get("mime"),
                "props": item["props"],
            }
        )
    return elements


def _load_steps_for_thread(conn: sqlite3.Connection, thread_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT
          s.id, s.name, s.type, s."threadId", s."parentId", s.streaming,
          s."waitForAnswer", s."isError", s.metadata, s.tags, s.input, s.output,
          s."createdAt", s.start, s."end", s.generation, s."showInput", s.language,
          f.value AS feedback_value, f.comment AS feedback_comment, f.id AS feedback_id
        FROM steps s
        LEFT JOIN feedbacks f ON s.id = f."forId"
        WHERE s."threadId" = ?
        ORDER BY s."createdAt" ASC
        """,
        (thread_id,),
    ).fetchall()

    steps: list[dict] = []
    for row in rows:
        item = dict(row)
        metadata = _json_loads_or_default(item.get("metadata"), {})
        generation = _json_loads_or_default(item.get("generation"), {})
        feedback = None
        if item.get("feedback_value") is not None:
            feedback = {
                "forId": item["id"],
                "id": item.get("feedback_id"),
                "value": item["feedback_value"],
                "comment": item.get("feedback_comment"),
            }
        steps.append(
            {
                "id": item["id"],
                "name": item.get("name"),
                "type": item["type"],
                "threadId": item["threadId"],
                "parentId": item.get("parentId"),
                "streaming": item.get("streaming", False),
                "waitForAnswer": item.get("waitForAnswer"),
                "isError": item.get("isError"),
                "metadata": metadata,
                "tags": _json_loads_or_default(item.get("tags"), item.get("tags")),
                "input": item.get("input", "") if item.get("showInput") not in [None, "false"] else "",
                "output": item.get("output", ""),
                "createdAt": item.get("createdAt"),
                "start": item.get("start"),
                "end": item.get("end"),
                "generation": generation,
                "showInput": item.get("showInput"),
                "language": item.get("language"),
                "feedback": feedback,
            }
        )
    return steps


def _load_thread_dict(thread_id: str) -> dict | None:
    db_path = _get_db_path()
    if not db_path.exists():
        return None
    conn = _connect(db_path)
    try:
        row = _fetchone_dict(
            conn,
            """
            SELECT t.id, t."createdAt", t.name, t."userId", t."userIdentifier", t.tags, t.metadata
            FROM threads t
            WHERE t.id = ?
            LIMIT 1
            """,
            (thread_id,),
        )
        if not row:
            return None
        thread = {
            "id": row["id"],
            "createdAt": row["createdAt"],
            "name": row.get("name"),
            "userId": row.get("userId"),
            "userIdentifier": row.get("userIdentifier"),
            "tags": _json_loads_or_default(row.get("tags"), row.get("tags")),
            "metadata": _json_loads_or_default(row.get("metadata"), {}),
            "steps": _load_steps_for_thread(conn, str(row["id"])),
            "elements": _load_elements_for_thread(conn, str(row["id"])),
        }
    finally:
        conn.close()

    normalized_thread_created_at = _normalize_timestamp(thread["createdAt"])
    latest_step_created_at = max(
        (
            normalized_created_at
            for step in thread["steps"]
            if (normalized_created_at := _normalize_timestamp(step.get("createdAt")))
        ),
        default=normalized_thread_created_at,
    )
    thread["createdAt"] = latest_step_created_at or thread["createdAt"]
    return thread


def _list_threads_for_user(user_id: str | None) -> list[dict]:
    db_path = _get_db_path()
    if not db_path.exists():
        return []
    conn = _connect(db_path)
    try:
        identifier = None
        if user_id:
            user_row = _fetchone_dict(conn, "SELECT identifier FROM users WHERE id = ? LIMIT 1", (user_id,))
            if user_row:
                identifier = user_row.get("identifier")

        rows = conn.execute(
            """
            SELECT id FROM threads
            WHERE "userId" = ? OR "userIdentifier" = ?
            ORDER BY "createdAt" DESC
            """,
            (user_id, identifier),
        ).fetchall()
    finally:
        conn.close()

    threads: list[dict] = []
    for row in rows:
        thread = _load_thread_dict(str(row["id"]))
        if thread:
            threads.append(thread)

    threads.sort(key=lambda item: _normalize_timestamp(item.get("createdAt")) or "", reverse=True)
    return threads


def _delete_thread_sync(thread_id: str) -> None:
    db_path = _get_db_path()
    _ensure_sqlite_schema(db_path)
    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
        conn.commit()
    finally:
        conn.close()


def _upsert_feedback_sync(feedback_id: str, for_id: str, value: float, comment: str | None) -> None:
    db_path = _get_db_path()
    _ensure_sqlite_schema(db_path)
    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            """
            INSERT INTO feedbacks (id, "forId", value, comment)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE
            SET "forId" = excluded."forId",
                value = excluded.value,
                comment = excluded.comment
            """,
            (feedback_id, for_id, float(value), comment),
        )
        conn.commit()
    finally:
        conn.close()


def _delete_feedback_sync(feedback_id: str) -> bool:
    db_path = _get_db_path()
    if not db_path.exists():
        return False
    conn = _connect(db_path)
    try:
        cursor = conn.execute("DELETE FROM feedbacks WHERE id = ?", (feedback_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def _upsert_thread_sync(
    *,
    thread_id: str,
    user_identifier: str,
    user_metadata: dict,
    thread_name: str,
) -> None:
    db_path = _get_db_path()
    _ensure_sqlite_schema(db_path)

    persisted_user_id: str | None = None
    effective_identifier = user_identifier or "anonymous"
    if user_identifier and user_identifier != "anonymous":
        user_dict = _get_user_by_identifier_sync(user_identifier) or _create_user_sync(user_identifier, user_metadata)
        persisted_user_id = user_dict["id"]
        effective_identifier = user_dict["identifier"]

    normalized_name = (thread_name or "새 대화").strip()[:40] or "새 대화"
    now = _utc_now_iso()

    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        existing = conn.execute("SELECT name FROM threads WHERE id = ? LIMIT 1", (thread_id,)).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO threads (id, "createdAt", name, "userId", "userIdentifier", tags, metadata)
                VALUES (?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    thread_id,
                    now,
                    normalized_name,
                    persisted_user_id,
                    effective_identifier,
                    json.dumps(user_metadata, ensure_ascii=False) if user_metadata else None,
                ),
            )
        else:
            current_name = existing[0] if isinstance(existing[0], str) else ""
            conn.execute(
                """
                UPDATE threads
                SET "createdAt" = ?, name = ?, "userId" = COALESCE("userId", ?), "userIdentifier" = ?
                WHERE id = ?
                """,
                (now, current_name.strip() or normalized_name, persisted_user_id, effective_identifier, thread_id),
            )
        conn.commit()
    finally:
        conn.close()


def _save_element_sync(
    *,
    thread_id: str,
    step_id: str,
    element_id: str,
    element_name: str,
    element_display: str,
    element_props: dict,
    element_mime: str,
) -> None:
    db_path = _get_db_path()
    conn = _connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        now = _utc_now_iso()
        conn.execute(
            """
            INSERT OR IGNORE INTO steps (id, name, type, "threadId", output, "createdAt", start, "end")
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (step_id, "assistant", "assistant_message", thread_id, "", now, now, now),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO elements (id, "threadId", type, name, display, "forId", mime, props)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                element_id,
                thread_id,
                "custom",
                element_name,
                element_display,
                step_id,
                element_mime,
                json.dumps(element_props, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _load_thread_author_sync(thread_id: str) -> str:
    db_path = _get_db_path()
    if not db_path.exists():
        return ""
    conn = _connect(db_path)
    try:
        row = _fetchone_dict(
            conn,
            """
            SELECT t."userIdentifier" AS user_identifier, u.identifier AS joined_identifier
            FROM threads t
            LEFT JOIN users u ON t."userId" = u.id
            WHERE t.id = ?
            LIMIT 1
            """,
            (thread_id,),
        )
    finally:
        conn.close()
    if not row:
        return ""
    return str(row.get("joined_identifier") or row.get("user_identifier") or "")


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------


class ChatMessage(BaseModel):
    """A single role/content message returned from the history endpoint."""

    role: str
    content: str


class TurnRequest(BaseModel):
    """Payload for persisting one conversation turn."""

    user_id: str
    user_message: str = ""
    assistant_message: str = ""
    query_summary_line: str = ""
    query_items: list[dict[str, Any]] = []


class CreateUserRequest(BaseModel):
    identifier: str
    metadata: dict[str, Any] = {}


class UpsertThreadRequest(BaseModel):
    thread_id: str
    user_identifier: str = "anonymous"
    user_metadata: dict[str, Any] = {}
    thread_name: str = "새 대화"


class UpsertFeedbackRequest(BaseModel):
    id: str
    for_id: str
    value: float
    comment: str | None = None


class CreateElementRequest(BaseModel):
    thread_id: str
    step_id: str
    element_id: str
    element_name: str
    element_display: str = "inline"
    element_props: dict[str, Any] = {}
    element_mime: str = "application/json"


# ---------------------------------------------------------------------------
# Phase 1 endpoints
# ---------------------------------------------------------------------------


@router.get("/thread/{thread_id}/messages", response_model=list[ChatMessage])
def get_thread_messages(thread_id: str, max_messages: int = 10) -> list[dict[str, str]]:
    """Return the most recent messages for a thread in role/content format."""
    if not thread_id or thread_id == "unknown":
        return []
    return _load_history_rows(thread_id, max_messages)


@router.post("/thread/{thread_id}/turn")
def save_thread_turn(thread_id: str, req: TurnRequest) -> dict[str, bool]:
    """Persist one user+assistant conversation turn to the thread history."""
    if not thread_id or thread_id == "unknown":
        raise HTTPException(status_code=400, detail="Invalid thread_id")

    normalized_items = [item for item in req.query_items if isinstance(item, dict)]
    if not req.user_message and not req.assistant_message and not normalized_items:
        return {"ok": True}

    _save_turn_rows(
        thread_id,
        req.user_id,
        req.user_message,
        req.assistant_message,
        req.query_summary_line,
        normalized_items,
    )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Phase 2 endpoints
# ---------------------------------------------------------------------------


@router.post("/users", response_model=dict)
def create_user(req: CreateUserRequest) -> dict:
    """Get-or-create a user row and return the persisted user dict."""
    return _create_user_sync(req.identifier, req.metadata)


@router.get("/users/{identifier}", response_model=dict)
def get_user(identifier: str) -> dict:
    """Return the user matching identifier, or 404."""
    user = _get_user_by_identifier_sync(identifier)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/threads")
def upsert_thread(req: UpsertThreadRequest) -> dict[str, bool]:
    """Upsert a thread row (insert if new, update createdAt if existing)."""
    _upsert_thread_sync(
        thread_id=req.thread_id,
        user_identifier=req.user_identifier,
        user_metadata=req.user_metadata,
        thread_name=req.thread_name,
    )
    return {"ok": True}


@router.get("/threads")
def list_threads(
    current_user: dict = Depends(get_service_user),
    user_id: str | None = None,
    cursor: str | None = None,
    first: int = 30,
    search: str | None = None,
    feedback: float | None = None,
) -> dict:
    """Return a paginated, filtered list of threads for the given user."""
    # Use the authenticated user_id if not explicitly provided
    effective_user_id = user_id or current_user.get("user_id")
    all_threads = _list_threads_for_user(effective_user_id)

    search_keyword = search.lower() if search else None
    feedback_value = int(feedback) if feedback is not None else None

    filtered: list[dict] = []
    for thread in all_threads:
        keyword_match = True
        feedback_match = True
        if search_keyword:
            keyword_match = any(
                search_keyword in str(step.get("output", "")).lower() for step in thread.get("steps", [])
            )
        if feedback_value is not None:
            feedback_match = any(
                isinstance(step.get("feedback"), dict) and step["feedback"].get("value") == feedback_value
                for step in thread.get("steps", [])
            )
        if keyword_match and feedback_match:
            filtered.append(thread)

    start = 0
    if cursor:
        for index, thread in enumerate(filtered):
            if thread["id"] == cursor:
                start = index + 1
                break
    end = start + first
    page = filtered[start:end]

    return {
        "pageInfo": {
            "hasNextPage": len(filtered) > end,
            "startCursor": page[0]["id"] if page else None,
            "endCursor": page[-1]["id"] if page else None,
        },
        "data": page,
    }


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str) -> dict | None:
    """Return the full thread dict (steps + elements), or null."""
    return _load_thread_dict(thread_id)


@router.get("/threads/{thread_id}/author")
def get_thread_author(thread_id: str) -> dict[str, str]:
    """Return the identifier of the thread's owner."""
    return {"identifier": _load_thread_author_sync(thread_id)}


@router.delete("/threads/{thread_id}")
def delete_thread(thread_id: str, current_user: dict = Depends(get_service_user)) -> dict[str, bool]:
    """Delete a thread and cascade to related history rows."""
    # Only allow deleting threads owned by the calling user
    author = _load_thread_author_sync(thread_id)
    caller_id = current_user.get("user_id")
    if caller_id and author and author != caller_id:
        raise HTTPException(status_code=403, detail="Not authorized to delete this thread")
    _delete_thread_sync(thread_id)
    return {"ok": True}


@router.post("/feedback")
def upsert_feedback(req: UpsertFeedbackRequest) -> dict[str, bool]:
    """Upsert a feedback row."""
    _upsert_feedback_sync(req.id, req.for_id, req.value, req.comment)
    return {"ok": True}


@router.delete("/feedback/{feedback_id}")
def delete_feedback(feedback_id: str) -> dict[str, bool]:
    """Delete a feedback row; returns deleted=true if a row was removed."""
    deleted = _delete_feedback_sync(feedback_id)
    return {"deleted": deleted}


@router.post("/elements")
def create_element(req: CreateElementRequest) -> dict[str, bool]:
    """Persist a custom element and its parent step stub."""
    _save_element_sync(
        thread_id=req.thread_id,
        step_id=req.step_id,
        element_id=req.element_id,
        element_name=req.element_name,
        element_display=req.element_display,
        element_props=req.element_props,
        element_mime=req.element_mime,
    )
    return {"ok": True}


@router.get("/elements/{thread_id}/{element_id}")
def get_element(thread_id: str, element_id: str) -> dict | None:
    """Return a single element by ID within a thread, or null."""
    thread = _load_thread_dict(thread_id)
    if not thread:
        return None
    for element in thread.get("elements") or []:
        if element.get("id") == element_id:
            return element
    return None


def update_element_layout_sync(dashboard_id: str, charts: list[dict], rows: list[dict], filters: list[dict]) -> bool:
    """Update chart layout props for the element matching dashboard_id. Returns False if not found."""
    db_path = _get_db_path()
    if not db_path.exists():
        return False
    conn = sqlite3.connect(db_path, timeout=_SQLITE_CONNECT_TIMEOUT_S)
    try:
        conn.execute(f"PRAGMA busy_timeout = {_SQLITE_BUSY_TIMEOUT_MS}")
        row = conn.execute(
            "SELECT id, props FROM elements WHERE json_extract(props, '$.dashboardId') = ?",
            (dashboard_id,),
        ).fetchone()
        if row is None:
            return False
        element_id, props_json = row
        props = json.loads(props_json)
        props["charts"] = charts
        props["rows"] = rows
        props["filters"] = filters
        conn.execute("UPDATE elements SET props = ? WHERE id = ?", (json.dumps(props, ensure_ascii=False), element_id))
        conn.commit()
        return True
    finally:
        conn.close()
