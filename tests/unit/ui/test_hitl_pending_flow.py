from pathlib import Path

APP_PATH = Path(__file__).parents[3] / "packages/ui/src/analytics_agent_ui/app.py"


def _source() -> str:
    return APP_PATH.read_text()


def _relay_user_query_body() -> str:
    src = _source()
    start = src.index("async def _relay_user_query(")
    end = src.index("\n\n\n# -----------------------------\n# 4) Message handler", start)
    return src[start:end]


def _on_message_body() -> str:
    src = _source()
    start = src.index("@cl.on_message")
    end = src.index("\n\n\n@cl.action_callback(SUGGESTED_QUESTION_ACTION_NAME)", start)
    return src[start:end]


def test_hitl_event_sets_pending_request_id_for_input_based_edit() -> None:
    body = _relay_user_query_body()
    assert 'pending_request_id = str(hitl_event.get("request_id") or "").strip() or None' in body
    assert "cl.user_session.set(HITL_EDIT_PENDING_SESSION_KEY, pending_request_id)" in body


def test_on_message_converts_pending_hitl_input_to_edit_resume_payload() -> None:
    body = _on_message_body()
    assert 'pending_request_id = str(cl.user_session.get(HITL_EDIT_PENDING_SESSION_KEY) or "").strip()' in body
    assert '"decision": "edit"' in body
    assert '"request_id": pending_request_id' in body
    assert '"edit_instruction": str(message.content or "").strip()' in body


def test_on_message_keeps_normal_path_when_no_pending_hitl_request() -> None:
    body = _on_message_body()
    assert "await _relay_user_query(message.content)" in body
