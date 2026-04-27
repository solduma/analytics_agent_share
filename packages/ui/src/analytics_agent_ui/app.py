# 파일 위치: packages/ui/src/analytics_agent_ui/app.py
# 목적: Chainlit UI 앱 실행, 인증, SQLite 데이터 레이어, API 연동을 담당한다.

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import subprocess
import uuid
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv

load_dotenv()

# Tell Chainlit where APP_ROOT is so public_dir and .chainlit config resolve
# to this package's directory, not the process CWD.
os.environ.setdefault("CHAINLIT_APP_ROOT", str(Path(__file__).resolve().parent))

import chainlit as cl
from analytics_agent_core.port_utils import kill_port
from chainlit.chat_context import chat_context
from chainlit.data import get_data_layer as get_chainlit_data_layer
from chainlit.data.base import BaseDataLayer
from chainlit.types import Feedback, PageInfo, PaginatedResponse
from chainlit.user import PersistedUser, User

from analytics_agent_ui.settings import get_prompt_path, get_ui_setting_section

_chainlit_cfg = get_ui_setting_section("chainlit")
_auth_cfg = _chainlit_cfg.get("auth", {})
_data_cfg = _chainlit_cfg.get("data", {})

if _auth_cfg.get("enabled", True):
    os.environ.setdefault("CHAINLIT_CUSTOM_AUTH", "true")
    secret = _auth_cfg.get("secret")
    if secret:
        os.environ.setdefault("CHAINLIT_AUTH_SECRET", str(secret))

CHAT_API_BASE = (_chainlit_cfg.get("chat_api_base") or "http://localhost:8000").rstrip("/")

logger = logging.getLogger(__name__)

# Validate auth secret — warn in dev, raise in production if insecure
_INSECURE_SECRETS = {"dev-secret-change-me", "replace-with-chainlit-auth-secret", "replace-with-strong-random-secret"}
_resolved_secret = os.getenv("CHAINLIT_AUTH_SECRET", "")
_is_dev = os.getenv("APP_ENV", "").lower() == "dev"
if not _resolved_secret or _resolved_secret in _INSECURE_SECRETS:
    if _is_dev:
        logger.warning(
            "CHAINLIT_AUTH_SECRET is not set or uses an insecure default (%r). "
            "This is acceptable in development but MUST be changed for production.",
            _resolved_secret or "(empty)",
        )
    else:
        raise RuntimeError(
            "CHAINLIT_AUTH_SECRET must be set to a secure value in production. "
            "Set it in the [tool.analytics_agent.chainlit.auth] section of pyproject.toml or as an environment variable."
        )

# Validate HISTORY_API_KEY — required for service-to-service history API calls
_INSECURE_API_KEYS = {"replace-with-a-random-secret"}
_history_api_key = os.getenv("HISTORY_API_KEY", "")
if not _history_api_key or _history_api_key in _INSECURE_API_KEYS:
    if _is_dev:
        logger.warning(
            "HISTORY_API_KEY is not set or uses a placeholder (%r). "
            "This is acceptable in development but MUST be changed for production.",
            _history_api_key or "(empty)",
        )
    else:
        raise RuntimeError(
            "HISTORY_API_KEY must be set to a secure value in production. "
            "Set the HISTORY_API_KEY environment variable to a random secret string."
        )

INITIAL_SUGGESTED_QUESTIONS = [
    "매출액 차트 예시로 그려줘",
    "매출액 구하는 식 알려줘",
    "너가 할 수 있는 역할이 뭐야?",
]
SUGGESTED_QUESTION_ACTION_NAME = "send_suggested_question"
SUGGESTED_QUESTION_MARKER = "[[suggested-questions]]"
HITL_DECISION_ACTION_NAME = "submit_hitl_decision"
HITL_EDIT_PENDING_SESSION_KEY = "pending_hitl_edit_request_id"
HITL_MESSAGE_SESSION_KEY = "active_hitl_message"
HITL_EDIT_GUIDANCE_TEXT = "수정 요청 내용을 입력창에 입력해 주세요."

HITL_APPROVE_LABEL = "승인"
HITL_REJECT_LABEL = "중단"

HITL_DECISIONS = {"approve", "reject"}

USER_VISIBLE_BACKEND_ERRORS = {
    "Internal server error": "백엔드 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
}
GENERIC_STREAM_ERROR_MESSAGE = "백엔드 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."


# -----------------------------
# 1) API-backed data layer
# -----------------------------
_DATA_LAYER_TIMEOUT_S = 5.0


class AnalyticsDataLayer(BaseDataLayer):
    """API-backed Chainlit data layer — delegates all persistence to the history API."""

    def __init__(self, api_base: str):
        self._api_base = api_base.rstrip("/")

    def _url(self, path: str) -> str:
        return f"{self._api_base}{path}"

    @staticmethod
    def _service_headers() -> dict[str, str]:
        """Return headers for service-to-service history API calls.

        Sends the shared HISTORY_API_KEY for authentication and X-User-ID
        for authorization scoping (so the API can filter data by user).
        """
        headers = {"X-Api-Key": _history_api_key}
        try:
            user = cl.user_session.get("user") if cl.user_session else None
            if user and hasattr(user, "identifier"):
                headers["X-User-ID"] = str(user.identifier)
        except Exception:
            pass
        return headers

    async def _get(self, path: str) -> dict | None:
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=_DATA_LAYER_TIMEOUT_S) as client:
                resp = await client.get(self._url(path), headers=self._service_headers())
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                return resp.json()
        return None

    async def _post(self, path: str, body: dict) -> dict | None:
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=_DATA_LAYER_TIMEOUT_S) as client:
                resp = await client.post(self._url(path), json=body, headers=self._service_headers())
                resp.raise_for_status()
                return resp.json()
        return None

    async def _delete(self, path: str) -> dict | None:
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=_DATA_LAYER_TIMEOUT_S) as client:
                resp = await client.delete(self._url(path), headers=self._service_headers())
                resp.raise_for_status()
                return resp.json()
        return None

    @staticmethod
    def _to_persisted_user(data: dict | None) -> PersistedUser | None:
        if not data:
            return None
        return PersistedUser(
            id=str(data.get("id") or ""),
            identifier=str(data.get("identifier") or ""),
            display_name=data.get("display_name"),
            metadata=data.get("metadata") or {},
            createdAt=str(data.get("createdAt") or ""),
        )

    async def get_user(self, identifier: str) -> PersistedUser | None:
        """Return the persisted user matching identifier, or None if not found."""
        return self._to_persisted_user(await self._get(f"/history/users/{identifier}"))

    async def create_user(self, user: User) -> PersistedUser | None:
        """Get-or-create a user row via the history API."""
        metadata = {k: v for k, v in (user.metadata or {}).items() if k != "_auth_token"}
        return self._to_persisted_user(
            await self._post("/history/users", {"identifier": user.identifier, "metadata": metadata})
        )

    async def delete_feedback(self, feedback_id: str) -> bool:
        """Delete a feedback row; returns True if removed."""
        result = await self._delete(f"/history/feedback/{feedback_id}")
        return bool(result and result.get("deleted"))

    async def upsert_feedback(self, feedback: Feedback) -> str:
        """Persist feedback via the history API."""
        if not feedback.id or not feedback.forId:
            return str(feedback.id or "")
        await self._post(
            "/history/feedback",
            {
                "id": feedback.id,
                "for_id": feedback.forId,
                "value": float(feedback.value),
                "comment": feedback.comment,
            },
        )
        return str(feedback.id)

    async def create_element(self, element) -> None:
        """Persist a custom (chart) element and its parent step stub."""
        if getattr(element, "type", None) != "custom":
            return
        step_id = getattr(element, "for_id", None)
        thread_id = getattr(element, "thread_id", None)
        if not step_id or not thread_id:
            return
        await self._post(
            "/history/elements",
            {
                "thread_id": thread_id,
                "step_id": step_id,
                "element_id": element.id,
                "element_name": element.name,
                "element_display": getattr(element, "display", "inline") or "inline",
                "element_props": getattr(element, "props", {}),
                "element_mime": getattr(element, "mime", "application/json") or "application/json",
            },
        )

    async def get_element(self, thread_id: str, element_id: str) -> dict | None:
        """Return a single element dict by ID from the thread, or None."""
        return await self._get(f"/history/elements/{thread_id}/{element_id}")

    async def delete_element(self, element_id: str, thread_id: str | None = None):
        """No-op: element deletion is not implemented."""
        _ = element_id, thread_id
        return None

    async def create_step(self, step_dict):
        """No-op: step persistence is handled inside create_element for custom elements."""
        _ = step_dict
        return None

    async def update_step(self, step_dict):
        """No-op: step updates are not persisted."""
        _ = step_dict
        return None

    async def delete_step(self, step_id: str):
        """No-op: step deletion is not implemented."""
        _ = step_id
        return None

    async def get_thread_author(self, thread_id: str) -> str:
        """Return the identifier of the user who owns the given thread."""
        result = await self._get(f"/history/threads/{thread_id}/author")
        return str((result or {}).get("identifier") or "")

    async def delete_thread(self, thread_id: str):
        """Delete a thread and cascade to related history rows."""
        await self._delete(f"/history/threads/{thread_id}")
        return None

    async def list_threads(self, pagination, filters) -> PaginatedResponse:
        """Return a paginated list of threads for the requesting user."""
        params: dict = {"first": pagination.first}
        if filters.userId:
            params["user_id"] = filters.userId
        if pagination.cursor:
            params["cursor"] = pagination.cursor
        if filters.search:
            params["search"] = filters.search
        if filters.feedback is not None:
            params["feedback"] = filters.feedback

        result: dict = {}
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=_DATA_LAYER_TIMEOUT_S) as client:
                resp = await client.get(self._url("/history/threads"), params=params, headers=self._service_headers())
                resp.raise_for_status()
                result = resp.json()

        page_info = result.get("pageInfo") or {}
        return PaginatedResponse(
            pageInfo=PageInfo(
                hasNextPage=bool(page_info.get("hasNextPage")),
                startCursor=page_info.get("startCursor"),
                endCursor=page_info.get("endCursor"),
            ),
            data=result.get("data") or [],
        )

    async def get_thread(self, thread_id: str) -> dict | None:
        """Return the full thread dict (steps + elements) for the given ID."""
        return await self._get(f"/history/threads/{thread_id}")

    async def update_thread(
        self,
        thread_id: str,
        name: str | None = None,
        user_id: str | None = None,
        metadata: dict | None = None,
        tags: list[str] | None = None,
    ):
        """No-op: thread metadata updates are not persisted."""
        _ = thread_id, name, user_id, metadata, tags
        return None

    async def build_debug_url(self) -> str:
        """Return an empty string (no debug URL configured)."""
        return ""

    async def close(self) -> None:
        """No-op: no persistent connections to close."""
        return None

    async def get_favorite_steps(self, user_id: str) -> list[dict]:
        """Return an empty list (favourites are not implemented)."""
        _ = user_id
        return []


async def _save_feedback(feedback: Feedback) -> None:
    """Persist Chainlit feedback via the history API."""
    if not feedback.id or not feedback.forId:
        return
    svc_headers = AnalyticsDataLayer._service_headers()
    with contextlib.suppress(Exception):
        async with httpx.AsyncClient(timeout=_DATA_LAYER_TIMEOUT_S) as client:
            resp = await client.post(
                f"{CHAT_API_BASE}/history/feedback",
                json={
                    "id": feedback.id,
                    "for_id": feedback.forId,
                    "value": float(feedback.value),
                    "comment": feedback.comment,
                },
                headers=svc_headers,
            )
            resp.raise_for_status()


async def _ensure_visible_thread(
    *,
    thread_id: str,
    user: User | None,
    thread_name: str,
) -> None:
    if not thread_id:
        return
    payload = {
        "thread_id": thread_id,
        "thread_name": thread_name,
        "user_identifier": user.identifier if user else "anonymous",
        "user_metadata": user.metadata if user and isinstance(user.metadata, dict) else {},
    }
    svc_headers = AnalyticsDataLayer._service_headers()
    with contextlib.suppress(Exception):
        async with httpx.AsyncClient(timeout=_DATA_LAYER_TIMEOUT_S) as client:
            resp = await client.post(f"{CHAT_API_BASE}/history/threads", json=payload, headers=svc_headers)
            resp.raise_for_status()


@cl.data_layer
def get_data_layer():
    """Return the API-backed data layer when data persistence is enabled."""
    if not _data_cfg.get("enabled", False):
        return None
    return AnalyticsDataLayer(api_base=CHAT_API_BASE)


# -----------------------------
# 2) UI text helpers
# -----------------------------
def load_welcome_template() -> str:
    """환영 메시지 템플릿 파일을 읽고, 없으면 기본 문구를 반환한다."""
    path = get_prompt_path("welcome", default_rel_path="prompts/welcome.md")
    if path and path.exists():
        return path.read_text(encoding="utf-8").strip()
    return "안녕하세요, {name}님!"


async def _finalize_ephemeral_message(message: cl.Message) -> None:
    """Persist 없이 UI와 세션 메모리에만 assistant 메시지를 반영한다."""
    if not message.content:
        return

    chat_context.add(message)

    if message.streaming:
        message.streaming = False
        await message.update()
        return

    await message.send()


async def _persist_query_artifact_element(
    *,
    answer: cl.Message,
    summary_line: str,
    query_items: list[dict],
) -> None:
    """Query artifacts를 Chainlit DataLayer element로 SQLite에 저장한다."""
    if not query_items:
        return

    data_layer = get_chainlit_data_layer()
    if data_layer is None:
        return

    for_id = str(getattr(answer, "id", "") or "").strip()
    if not for_id:
        return

    thread_id = str(getattr(answer, "thread_id", "") or cl.context.session.thread_id).strip()
    if not thread_id:
        return

    payload = {
        "summary_line": str(summary_line or "").strip(),
        "items": [item for item in query_items if isinstance(item, dict)],
    }
    element = cl.CustomElement(
        id=str(uuid.uuid4()),
        name="QuerySQL",
        props=payload,
        display="inline",
    )
    element.for_id = for_id
    element.thread_id = thread_id

    try:
        await data_layer.create_element(element)
    except Exception:
        logger.exception("Failed to persist query artifact element")


def _normalize_suggested_questions(questions: list[object] | None) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for question in questions or []:
        text = " ".join(str(question or "").split()).strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(text)
        if len(normalized) == 3:
            break
    return normalized


def _build_suggested_question_actions(questions: list[str]) -> list[cl.Action]:
    return [
        cl.Action(
            name=SUGGESTED_QUESTION_ACTION_NAME,
            payload={"question": question},
            label=question,
        )
        for question in questions
    ]


async def _clear_suggested_questions_message() -> None:
    message = cl.user_session.get("suggested_questions_message")
    if message is None:
        return
    with contextlib.suppress(Exception):
        await message.remove()
    cl.user_session.set("suggested_questions_message", None)


async def _show_suggested_questions(questions: list[str]) -> None:
    questions = _normalize_suggested_questions(questions)
    if not questions:
        return
    await _clear_suggested_questions_message()
    suggestion_message = cl.Message(
        content="추천 질문",
        actions=_build_suggested_question_actions(questions),
        type="system_message",
    )
    await suggestion_message.send()
    cl.user_session.set("suggested_questions_message", suggestion_message)


async def _clear_hitl_message() -> None:
    message = cl.user_session.get(HITL_MESSAGE_SESSION_KEY)
    if message is None:
        return
    with contextlib.suppress(Exception):
        await message.remove()
    cl.user_session.set(HITL_MESSAGE_SESSION_KEY, None)


def _label_for_hitl_decision(decision: str) -> str:
    return {
        "approve": HITL_APPROVE_LABEL,
        "reject": HITL_REJECT_LABEL,
    }.get(decision, decision)


def _build_hitl_actions(request_id: str, allowed_decisions: list[str]) -> list[cl.Action]:
    actions: list[cl.Action] = []
    for decision in allowed_decisions:
        if decision not in HITL_DECISIONS:
            continue
        actions.append(
            cl.Action(
                name=HITL_DECISION_ACTION_NAME,
                payload={"decision": decision, "request_id": request_id},
                label=_label_for_hitl_decision(decision),
            )
        )
    return actions


def _format_hitl_message_content(hitl_event: dict) -> str:
    question = str(hitl_event.get("question") or "아래 분석 계획으로 진행할까요?").strip()
    plan_preview = str(hitl_event.get("plan_preview") or "").strip()
    plan_note = hitl_event.get("plan_note")

    lines = [question]
    if isinstance(plan_note, dict) and plan_note:
        summary = str(plan_note.get("summary") or "").strip()
        required_inputs = [
            str(item).strip() for item in list(plan_note.get("required_inputs") or []) if str(item).strip()
        ]
        clarifying_questions = [
            str(item).strip() for item in list(plan_note.get("clarifying_questions") or []) if str(item).strip()
        ]
        if summary:
            lines.extend(["", f"- 부족한 부분: {summary}"])
        if required_inputs or clarifying_questions:
            lines.extend(["", "아래 내용을 참고하여 추가 정보를 입력하면 바로 진행할 수 있습니다."])
        if required_inputs:
            lines.extend(f"- {item} (필수)" for item in required_inputs[:1])
        optional_hints = clarifying_questions[:2]
        if optional_hints:
            lines.append("- 추가 확인 정보 (선택)")
            lines.extend(f"  - {hint}" for hint in optional_hints)
    elif plan_preview:
        lines.extend(["", plan_preview])

    lines.extend(["", HITL_EDIT_GUIDANCE_TEXT])
    return "\n".join(lines).strip()


async def _show_hitl_message(hitl_event: dict) -> None:
    request_id = str(hitl_event.get("request_id") or "").strip()
    if not request_id:
        await cl.Message(content="분석 계획 승인 요청을 표시하지 못했습니다. 다시 시도해 주세요.").send()
        return

    allowed_decisions = [
        str(item).strip().lower() for item in list(hitl_event.get("allowed_decisions") or []) if str(item).strip()
    ]
    if not allowed_decisions:
        allowed_decisions = ["approve", "reject"]

    actions = _build_hitl_actions(request_id, allowed_decisions)
    await _clear_hitl_message()
    hitl_message = cl.Message(
        content=_format_hitl_message_content(hitl_event),
        actions=actions,
        type="assistant_message",
    )
    await hitl_message.send()
    cl.user_session.set(HITL_MESSAGE_SESSION_KEY, hitl_message)


# -----------------------------
# 3) Auth / lifecycle hooks
# -----------------------------

_async_redis = None
_async_redis_initialized = False
_VERIFY_CACHE_TTL = 60  # seconds; short enough that a logout denylist takes effect quickly


async def _get_async_redis():
    """Return a cached async Redis client, or None if unavailable."""
    global _async_redis, _async_redis_initialized
    if _async_redis_initialized:
        return _async_redis
    _async_redis_initialized = True
    try:
        import redis.asyncio as aioredis

        redis_cfg = get_ui_setting_section("redis")
        port = int(redis_cfg.get("port", 6379))
        url = f"redis://localhost:{port}/0"
        _async_redis = aioredis.from_url(url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)
    except Exception:
        _async_redis = None
    return _async_redis


async def _verify_session_token(token: str) -> dict | None:
    """Validate a session token via API /auth/verify, caching the result in Redis.

    The cache TTL is 60 s — a logged-out token will be rejected within one minute
    because the API checks the Redis denylist on every cache miss.
    Returns None on invalid token or if the API is unreachable.
    """
    cache_key = f"auth_verify:{hashlib.sha256(token.encode()).hexdigest()}"

    redis = await _get_async_redis()
    if redis is not None:
        try:
            cached = await redis.get(cache_key)
            if cached is not None:
                return json.loads(cached)
        except Exception:
            pass

    try:
        async with httpx.AsyncClient(timeout=5) as http:
            resp = await http.get(
                f"{CHAT_API_BASE}/auth/verify",
                headers={"Authorization": f"Bearer {token}"},
            )
        if resp.status_code != 200:
            return None
        user: dict = resp.json()
    except Exception:
        return None

    if redis is not None:
        with contextlib.suppress(Exception):
            await redis.setex(cache_key, _VERIFY_CACHE_TTL, json.dumps(user))

    return user


@cl.header_auth_callback
async def auth_callback(headers) -> cl.User | None:
    """Chainlit Cookie 헤더에서 auth_token을 읽어 세션 사용자 객체를 만든다."""
    cookie_header = headers.get("cookie", "")
    auth_token = None
    for item in cookie_header.split(";"):
        name, sep, value = item.strip().partition("=")
        if sep and name == "auth_token":
            auth_token = value
            break

    if not auth_token:
        return None

    user = await _verify_session_token(auth_token)
    if not user:
        return None

    user_id = str(user.get("user_id") or user.get("userid") or "").strip()
    if not user_id:
        return None

    username = str(user.get("username") or user_id)
    display_name = str(user.get("name") or username)
    department_id = str(user.get("department_id") or "").strip() or None
    roles = user.get("roles")
    if not isinstance(roles, list):
        roles = []

    return cl.User(
        identifier=user_id,
        metadata={
            "roles": roles,
            "username": username,
            "name": display_name,
            "department_id": department_id,
        },
    )


@cl.on_chat_start
async def on_chat_start():
    """새 채팅 세션 시작 시 세션 상태를 초기화하고 환영 메시지를 보낸다."""
    user = cl.user_session.get("user")  # Chainlit이 인증 후 넣어줌
    cl.user_session.set("thread_id", cl.context.session.thread_id)

    if user:
        display_name = str(user.metadata.get("name") or user.metadata.get("username") or user.identifier)
        template = load_welcome_template()
        content = template.format(name=display_name)
        await cl.Message(content).send()
    else:
        await cl.Message("안녕하세요!").send()

    cl.user_session.set("suggested_questions_message", None)
    cl.user_session.set(HITL_EDIT_PENDING_SESSION_KEY, None)
    cl.user_session.set(HITL_MESSAGE_SESSION_KEY, None)
    await _show_suggested_questions(INITIAL_SUGGESTED_QUESTIONS)


@cl.on_chat_resume
async def on_chat_resume(thread: dict):
    """기존 채팅 복원 시 thread ID만 세션에 적재한다."""
    thread_id = str(thread.get("id") or "")
    if thread_id:
        cl.user_session.set("thread_id", thread_id)

    cl.user_session.set("suggested_questions_message", None)
    cl.user_session.set(HITL_EDIT_PENDING_SESSION_KEY, None)
    cl.user_session.set(HITL_MESSAGE_SESSION_KEY, None)
    await _show_suggested_questions(INITIAL_SUGGESTED_QUESTIONS)


@cl.set_starters
async def set_starters(user: User | None, language: str | None):
    """검색 바 위에 고정 starter 질문 3개를 노출한다."""
    return [cl.Starter(label=question, message=question) for question in INITIAL_SUGGESTED_QUESTIONS]


@cl.on_feedback
async def on_feedback(feedback: Feedback):
    """사용자 피드백을 현재 Chainlit SQLite DB에 반영한다."""
    await _save_feedback(feedback)


def _extract_auth_token() -> str | None:
    """Return the session JWT from the WebSocket cookie header, falling back to user metadata.

    The cookie always carries the current token; user.metadata._auth_token may be stale
    because Chainlit replaces the header_auth_callback User with a PersistedUser whose
    metadata comes from the history DB (which is not updated on re-login).
    """
    # 1) Primary: read from the WebSocket connection cookie (always current).
    environ = getattr(cl.context, "session", None) and getattr(cl.context.session, "environ", None)
    if isinstance(environ, dict):
        cookie_header = environ.get("HTTP_COOKIE") or environ.get("http_cookie") or ""
        for item in cookie_header.split(";"):
            name, sep, value = item.strip().partition("=")
            if sep and name == "auth_token" and value:
                return value

    # 2) Fallback: user metadata (may be stale after re-login).
    user = cl.user_session.get("user")
    if user and isinstance(user.metadata, dict):
        token = user.metadata.get("_auth_token")
        if isinstance(token, str) and token:
            return token
    return None


async def _relay_user_query(
    message_content: str,
    *,
    show_user_message: bool = False,
    hitl_payload: dict | None = None,
) -> None:
    """사용자 입력과 추천 질문 버튼 클릭을 같은 백엔드 스트림 경로로 처리한다."""
    message_text = str(message_content or "")

    if show_user_message:
        user = cl.user_session.get("user")
        display_name = (
            str(user.metadata.get("name") or user.metadata.get("username") or user.identifier)
            if user and isinstance(user.metadata, dict)
            else "You"
        )
        await cl.Message(content=message_text, author=display_name, type="user_message").send()

    await _clear_suggested_questions_message()

    user = cl.user_session.get("user")
    user_id = user.identifier if user else "anonymous"
    department_id = (
        str(user.metadata.get("department_id")).strip()
        if user and isinstance(user.metadata, dict) and user.metadata.get("department_id") is not None
        else None
    )

    thread_id = cl.user_session.get("thread_id") or cl.context.session.thread_id
    if hitl_payload is None and message_text.strip():
        await _ensure_visible_thread(
            thread_id=thread_id,
            user=user,
            thread_name=message_text,
        )

    payload: dict = {
        "user_id": user_id,
        "thread_id": thread_id,
        "department_id": department_id,
        "messages": [{"role": "user", "content": message_text}] if hitl_payload is None else [],
    }
    if hitl_payload is not None:
        payload["hitl"] = hitl_payload

    # UI 응답 메시지 객체를 준비한다.
    # 텍스트 이력은 worker history_saver가 저장하고,
    # chart/query custom output은 아래 element/message 반영 단계에서 DataLayer를 통해 저장될 수 있다.
    answer = cl.Message(content="")

    _api_token = _extract_auth_token()
    _auth_headers = {"Authorization": f"Bearer {_api_token}"} if _api_token else {}

    client = httpx.AsyncClient(timeout=None)
    resp: httpx.Response | None = None
    chartjs_events: list[dict] = []
    filter_events: list[dict] = []
    query_events: list[dict] = []
    suggested_questions: list[str] = []
    hitl_event: dict | None = None
    progress_step: cl.Step | None = None
    progress_history: list[str] = []
    final_response_started = False
    try:
        req = client.build_request("POST", f"{CHAT_API_BASE}/chat/stream", json=payload, headers=_auth_headers)
        resp = await client.send(req, stream=True)
        resp.raise_for_status()

        done_received = False

        async for line in resp.aiter_lines():
            if not line:
                continue

            # SSE는 보통 "data: {...}" 형태
            if line.startswith("data:"):
                data_str = line[len("data:") :].strip()
                try:
                    obj = json.loads(data_str)
                except Exception:
                    continue

                if obj.get("done") is True:
                    # 서버가 연결을 닫기 전까지 스트림을 끝까지 소비해서
                    # HTTPX/HTTPCore의 GeneratorExit 경고를 방지
                    done_received = True
                    if progress_step is not None:
                        with contextlib.suppress(Exception):
                            await progress_step.remove()
                        progress_step = None
                    error = obj.get("error")
                    if isinstance(error, str) and error:
                        safe_error = USER_VISIBLE_BACKEND_ERRORS.get(error, GENERIC_STREAM_ERROR_MESSAGE)
                        logger.warning("Backend stream ended with error: %s", error)
                        await answer.stream_token(f"\n\n[백엔드 오류] {safe_error}")
                    continue

                if obj.get("type") == "node":
                    phase = str(obj.get("phase") or "").strip()
                    node_name = str(obj.get("node") or "node").strip()
                    label = str(obj.get("label") or node_name or "처리 중입니다.").strip()

                    if progress_step is None:
                        progress_step = cl.Step(
                            name=label,
                            type="tool",
                            show_input=False,
                            default_open=False,
                        )
                        progress_step.output = ""
                        await progress_step.send()

                    if phase == "start":
                        progress_step.name = label
                    elif phase in {"end", "error"}:
                        progress_history.append(label)
                        progress_step.name = label

                    progress_step.output = "\n".join(progress_history) if progress_history else "진행 중입니다."
                    await progress_step.update()
                    continue

                # Chart.js payload: {"type": "chartjs", "config": {...}, "title": "..."}
                if obj.get("type") == "chartjs":
                    chartjs_events.append(obj)
                    continue

                # Filter definition payload: {"type": "dashboard_filter", "filter": {...}}
                if obj.get("type") == "dashboard_filter":
                    filter_events.append(obj)
                    continue

                # Query payload: {"type": "query", "query": {...}}
                if obj.get("type") == "query":
                    query_events.append(obj)
                    continue

                if obj.get("type") == "suggested_questions":
                    suggested_questions = _normalize_suggested_questions(obj.get("questions"))
                    continue

                if obj.get("type") == "hitl":
                    hitl_event = obj
                    continue

                token = obj.get("token")
                if isinstance(token, str) and token and not done_received:
                    if not final_response_started:
                        final_response_started = True
                        if progress_step is not None:
                            with contextlib.suppress(Exception):
                                await progress_step.remove()
                            progress_step = None
                    await answer.stream_token(token)
    except Exception:
        logger.exception("Unhandled UI streaming error while relaying backend response")
        if progress_step is not None:
            progress_history.append("스트림이 중단되었습니다.")
            progress_step.output = "\n".join(progress_history)
            with contextlib.suppress(Exception):
                await progress_step.update()
        await answer.stream_token(f"\n\n[백엔드 오류] {GENERIC_STREAM_ERROR_MESSAGE}")
    finally:
        if resp is not None:
            with contextlib.suppress(Exception):
                await asyncio.shield(resp.aclose())
        with contextlib.suppress(Exception):
            await client.aclose()

    # 마무리: 텍스트 응답을 UI에 반영한다.
    # 실제 저장은 worker history_saver(텍스트)와 DataLayer(create_element 등) 경로에서 처리된다.
    await _finalize_ephemeral_message(answer)

    # Render all charts and filters as a single dashboard CustomElement
    if chartjs_events or filter_events:
        thread_id_val = cl.user_session.get("thread_id") or cl.context.session.thread_id
        dashboard_id = f"{thread_id_val}-{answer.id or 'unknown'}"

        charts = [
            {
                "id": f"chart-{i}",
                "title": ev.get("title", ""),
                "config": ev.get("config", {}),
                "filteredBy": ev.get("filtered_by") or [],
            }
            for i, ev in enumerate(chartjs_events)
        ]
        filters = [{"id": f"filter-{i}", **ev.get("filter", {})} for i, ev in enumerate(filter_events)]
        rows = [{"id": f"row-chart-{i}", "chartIds": [f"chart-{i}"]} for i in range(len(charts))]
        element = cl.CustomElement(
            name="ChartJS",
            props={
                "dashboardId": dashboard_id,
                "charts": charts,
                "rows": rows,
                "filters": filters,
                "apiBase": CHAT_API_BASE,
                "authToken": _api_token or "",
            },
        )
        answer.elements = [element]
        await answer.update()

    if query_events:
        query_items: list[dict] = []
        seen_query_markdown: set[str] = set()
        for event in query_events:
            payload = event.get("query")
            if not isinstance(payload, dict):
                continue
            query_sql_markdown = str(payload.get("query_sql_markdown") or "").strip()
            if not query_sql_markdown or query_sql_markdown in seen_query_markdown:
                continue
            seen_query_markdown.add(query_sql_markdown)
            query_items.append(payload)

        if query_items:
            query_section = ""
            for item in query_items:
                query_section = str(item.get("query_section_markdown") or "").strip()
                if query_section:
                    break
            if query_section and query_section not in str(answer.content or ""):
                answer.content = (
                    f"{str(answer.content or '').rstrip()}\n\n{query_section}".strip()
                    if str(answer.content or "").strip()
                    else query_section
                )
                await answer.update()

            # QuerySQL element persistence is handled by worker history_saver.

    if hitl_event is not None:
        pending_request_id = str(hitl_event.get("request_id") or "").strip() or None
        cl.user_session.set(HITL_EDIT_PENDING_SESSION_KEY, pending_request_id)
        await _show_hitl_message(hitl_event)

    if suggested_questions:
        await _show_suggested_questions(suggested_questions)


# -----------------------------
# 4) Message handler: FastAPI로 위임 (Streaming SSE)
# -----------------------------
@cl.on_message
async def on_message(message: cl.Message):
    """사용자 메시지를 API로 전달하고 SSE 응답을 Chainlit 화면에 스트리밍한다."""
    pending_request_id = str(cl.user_session.get(HITL_EDIT_PENDING_SESSION_KEY) or "").strip()
    if pending_request_id:
        cl.user_session.set(HITL_EDIT_PENDING_SESSION_KEY, None)
        await _clear_hitl_message()
        await _relay_user_query(
            "",
            hitl_payload={
                "decision": "edit",
                "request_id": pending_request_id,
                "edit_instruction": str(message.content or "").strip(),
            },
        )
        return

    await _relay_user_query(message.content)


@cl.action_callback(SUGGESTED_QUESTION_ACTION_NAME)
async def on_suggested_question(action: cl.Action):
    """추천 질문 버튼을 누르면 동일 질문을 즉시 전송한다."""
    question = str((action.payload or {}).get("question") or "").strip()
    if not question:
        return
    await _relay_user_query(question, show_user_message=True)


@cl.action_callback(HITL_DECISION_ACTION_NAME)
async def on_hitl_decision(action: cl.Action):
    """HITL 승인/중단 버튼을 처리한다."""
    payload = action.payload or {}
    decision = str(payload.get("decision") or "").strip().lower()
    request_id = str(payload.get("request_id") or "").strip()

    if decision not in HITL_DECISIONS:
        await cl.Message("알 수 없는 승인 액션입니다. 다시 시도해 주세요.").send()
        return
    if not request_id:
        await cl.Message("요청 식별자가 없어 승인을 처리하지 못했습니다. 다시 요청해 주세요.").send()
        return

    cl.user_session.set(HITL_EDIT_PENDING_SESSION_KEY, None)
    await _clear_hitl_message()

    await _relay_user_query(
        "",
        hitl_payload={
            "decision": decision,
            "request_id": request_id,
            "edit_instruction": "",
        },
    )


# -----------------------------
# 5) App bootstrap
# -----------------------------
def main() -> None:
    """Chainlit 앱을 직접 초기화한 뒤 Uvicorn으로 서비스한다."""
    subprocess.run(["uv", "run", "build"], check=True)
    app_file = Path(__file__).resolve()
    _cl_cfg = get_ui_setting_section("chainlit")
    host = _cl_cfg.get("host", "0.0.0.0")
    port = int(_cl_cfg.get("port", 8001))
    kill_port(port)
    debug = bool(_cl_cfg.get("debug", False))

    # Avoid `chainlit run` CLI (which patches asyncio via nest_asyncio and can break on Python 3.14).
    # Instead, initialize Chainlit runtime and serve the app directly with uvicorn.
    from chainlit.auth import ensure_jwt_secret
    from chainlit.cache import init_lc_cache
    from chainlit.config import config as cl_config
    from chainlit.config import load_module
    from chainlit.markdown import init_markdown
    from chainlit.server import app as chainlit_app
    from chainlit.utils import check_file

    module_target = str(app_file)
    check_file(module_target)
    cl_config.run.module_name = module_target
    cl_config.run.host = host
    cl_config.run.port = port
    load_module(module_target)
    ensure_jwt_secret()
    init_markdown(cl_config.root)
    init_lc_cache()

    log_level = "debug" if debug else "error"
    uvicorn.run(chainlit_app, host=host, port=port, log_level=log_level)


if __name__ == "__main__":
    main()
