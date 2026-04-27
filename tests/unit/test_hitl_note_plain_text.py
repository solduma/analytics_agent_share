from pathlib import Path

APP_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/app.py"


def _format_hitl_message_content_body() -> str:
    source = APP_PATH.read_text()
    start = source.index("def _format_hitl_message_content(hitl_event: dict) -> str:")
    end = source.index("\n\n\nasync def _show_hitl_message(hitl_event: dict) -> None:", start)
    return source[start:end]


def test_hitl_formatter_uses_plain_text_note_when_plan_note_exists() -> None:
    body = _format_hitl_message_content_body()
    assert "if isinstance(plan_note, dict) and plan_note:" in body
    assert 'lines.extend(["", f"- 부족한 부분: {summary}"])' in body
    assert 'lines.extend(["", "아래 내용을 참고하여 추가 정보를 입력하면 바로 진행할 수 있습니다."])' in body
    assert 'lines.extend(f"- {item} (필수)" for item in required_inputs[:1])' in body
    assert 'lines.append("- 추가 확인 정보 (선택)")' in body
    assert 'lines.extend(f"  - {hint}" for hint in optional_hints)' in body
    assert "HITL_EDIT_GUIDANCE_TEXT" in body


def test_hitl_formatter_does_not_attach_custom_element_for_plan_note() -> None:
    body = _format_hitl_message_content_body()
    assert "CustomElement(" not in body
    assert ".elements" not in body
