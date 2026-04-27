import pytest
from analytics_agent_core.state import LLMConfig
from analytics_agent_worker.tools.suggested_questions import (
    create_suggested_questions_tool,
    invoke_suggested_questions_tool,
    normalize_suggested_questions,
)


def _llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-4.1-mini", streaming=True)


def test_normalize_suggested_questions_caps_and_deduplicates() -> None:
    questions = normalize_suggested_questions(["  질문 하나 ", "질문 둘", "질문 하나", "질문 셋", "질문 넷"])

    assert questions == ["질문 하나", "질문 둘", "질문 셋"]


def test_normalize_suggested_questions_extracts_text_from_dict_items() -> None:
    questions = normalize_suggested_questions(
        [
            {"text": "  질문 하나  "},
            {"question": "질문 둘"},
            {"content": "질문 셋"},
            {"text": "질문 넷"},
        ]
    )

    assert questions == ["질문 하나", "질문 둘", "질문 셋"]


@pytest.mark.asyncio
async def test_suggested_questions_tool_returns_normalized_questions(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.tools.suggested_questions.read_prompt_text",
        lambda *_args, **_kwargs: "suggest questions",
    )

    captured_messages: dict[str, object] = {}

    class _StructuredLLM:
        async def ainvoke(self, messages):
            captured_messages["messages"] = messages

            class _Result:
                content = '{"questions":["질문 하나","질문 둘","질문 하나","질문 셋"]}'

                def __init__(self) -> None:
                    self.usage_metadata = {"input_tokens": 12, "output_tokens": 8, "total_tokens": 20}

            return _Result()

    monkeypatch.setattr(
        "analytics_agent_worker.tools.suggested_questions.create_chat_llm",
        lambda _config: _StructuredLLM(),
    )

    tool = create_suggested_questions_tool(_llm_config())
    result = await tool(final_response="매출이 증가했습니다.")

    assert result["questions"] == ["질문 하나", "질문 둘", "질문 셋"]
    assert result["total_tokens"] == 20
    messages = captured_messages["messages"]
    assert "json" in str(messages[0].content).lower()
    assert str(messages[1].content) == "매출이 증가했습니다."


@pytest.mark.asyncio
async def test_invoke_suggested_questions_tool_returns_fallback_when_tool_errors() -> None:
    class _FailingTool:
        async def __call__(self, *, final_response):
            _ = final_response
            raise RuntimeError("llm unavailable")

    result = await invoke_suggested_questions_tool(
        _FailingTool(),
        final_response="매출이 증가했습니다.",
        model="gpt-4.1-mini",
    )

    assert result["questions"] == [
        "이 결과를 한 줄로 요약해줘",
        "다음으로 확인하면 좋은 항목을 추천해줘",
        "핵심 내용을 표로 정리해줘",
    ]
    assert result["model"] == "gpt-4.1-mini"
    assert result["total_tokens"] == 0


@pytest.mark.asyncio
async def test_invoke_suggested_questions_tool_accepts_object_results() -> None:
    class _ToolResult:
        content = '{"questions":[{"text":"질문 하나"},{"question":"질문 둘"},{"content":"질문 셋"}]}'
        model = "gpt-4.1-mini"
        prompt_tokens = 3
        completion_tokens = 4
        total_tokens = 7

    class _ObjectTool:
        async def __call__(self, *, final_response):
            _ = final_response
            return _ToolResult()

    result = await invoke_suggested_questions_tool(
        _ObjectTool(),
        final_response="매출이 증가했습니다.",
        model="gpt-4.1-mini",
    )

    assert result["questions"] == ["질문 하나", "질문 둘", "질문 셋"]
    assert result["model"] == "gpt-4.1-mini"
    assert result["total_tokens"] == 7
