import pytest
from analytics_agent_core.state import LLMConfig
from analytics_agent_worker.agent.nodes.history_saver import history_saver_node
from langchain_core.messages import AIMessage, HumanMessage


@pytest.mark.asyncio
async def test_history_saver_passes_through_suggested_questions_and_saves_history(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def _fake_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        captured["thread_id"] = thread_id
        captured["user_id"] = user_id
        captured["user_message"] = user_message
        captured["assistant_message"] = assistant_message
        captured["query_summary_line"] = query_summary_line
        captured["query_items"] = list(query_items or [])

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _fake_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 10,
            "sanitized_messages": [HumanMessage(content="매출 분석해줘")],
            "messages": [HumanMessage(content="매출 분석해줘"), AIMessage(content="매출이 증가했습니다.")],
            "display_response": "매출이 증가했습니다.",
            "final_response": "매출이 증가했습니다.",
            "suggested_questions": ["질문 1", "질문 2", "질문 3"],
        }
    )

    assert result["display_response"] == "매출이 증가했습니다."
    assert result["final_response"] == "매출이 증가했습니다."
    assert result["suggested_questions"] == ["질문 1", "질문 2", "질문 3"]
    assert result["run_total_tokens"] == 10
    assert captured["assistant_message"] == "매출이 증가했습니다."
    assert captured["query_summary_line"] == ""
    assert captured["query_items"] == []


@pytest.mark.asyncio
async def test_history_saver_returns_response_even_when_history_save_fails(monkeypatch) -> None:
    async def _failing_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _failing_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 3,
            "sanitized_messages": [HumanMessage(content="매출 분석해줘")],
            "messages": [HumanMessage(content="매출 분석해줘"), AIMessage(content="매출이 증가했습니다.")],
            "display_response": "매출이 증가했습니다.",
            "final_response": "매출이 증가했습니다.",
            "suggested_questions": ["질문 A", "질문 B", "질문 C"],
        }
    )

    assert result["display_response"] == "매출이 증가했습니다."
    assert result["final_response"] == "매출이 증가했습니다."
    assert result["suggested_questions"] == ["질문 A", "질문 B", "질문 C"]
    assert result["run_total_tokens"] == 3


@pytest.mark.asyncio
async def test_history_saver_skip_history_save_still_returns_payload(monkeypatch) -> None:
    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "skip_history_save": True,
            "run_total_tokens": 7,
            "messages": [AIMessage(content="응답입니다.")],
            "display_response": "응답입니다.",
            "final_response": "응답입니다.",
            "suggested_questions": ["질문 A", "질문 B", "질문 C"],
        }
    )

    assert result["display_response"] == "응답입니다."
    assert result["final_response"] == "응답입니다."
    assert result["suggested_questions"] == ["질문 A", "질문 B", "질문 C"]
    assert result["run_total_tokens"] == 7


@pytest.mark.asyncio
async def test_history_saver_uses_display_response_first_then_final_response(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def _fake_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        captured["assistant_message"] = assistant_message

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _fake_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "sanitized_messages": [HumanMessage(content="매출 분석해줘")],
            "messages": [HumanMessage(content="매출 분석해줘")],
            "display_response": "UI 출력 텍스트",
            "final_response": "내부 최종 텍스트",
            "suggested_questions": ["다음 질문 1", "다음 질문 2", "다음 질문 3"],
        }
    )

    assert result["display_response"] == "UI 출력 텍스트"
    assert result["final_response"] == "내부 최종 텍스트"
    assert captured["assistant_message"] == "UI 출력 텍스트"


@pytest.mark.asyncio
async def test_history_saver_falls_back_to_final_response_when_display_response_missing(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def _fake_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        captured["assistant_message"] = assistant_message

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _fake_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "sanitized_messages": [HumanMessage(content="매출 분석해줘")],
            "messages": [HumanMessage(content="매출 분석해줘")],
            "display_response": "",
            "final_response": "내부 최종 텍스트",
            "suggested_questions": [],
        }
    )

    assert result["display_response"] == ""
    assert result["final_response"] == "내부 최종 텍스트"
    assert captured["assistant_message"] == "내부 최종 텍스트"


@pytest.mark.asyncio
async def test_history_saver_passes_latest_query_artifacts_to_store(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def _fake_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        captured["query_summary_line"] = query_summary_line
        captured["query_items"] = list(query_items or [])

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _fake_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 10,
            "sanitized_messages": [HumanMessage(content="쿼리 보여줘")],
            "messages": [HumanMessage(content="쿼리 보여줘"), AIMessage(content="결과입니다.")],
            "display_response": "결과입니다.",
            "final_response": "결과입니다.",
            "execution": {
                "context_summary": "",
                "latest_step_index": 1,
                "step_outputs": [
                    {
                        "step_index": 0,
                        "route": "query_agent",
                        "objective": "이전",
                        "expected_output": "SQL",
                        "text_output": "이전 SQL",
                        "artifacts": {
                            "query": [
                                {
                                    "query_sql_markdown": "```sql\nSELECT 1;\n```",
                                    "query_text": "이전 검색",
                                }
                            ]
                        },
                        "status": "passed",
                    },
                    {
                        "step_index": 1,
                        "route": "query_agent",
                        "objective": "현재",
                        "expected_output": "SQL",
                        "text_output": "현재 SQL",
                        "artifacts": {
                            "query": [
                                {
                                    "query_sql_markdown": "```sql\nSELECT status, COUNT(*) FROM orders GROUP BY status;\n```",
                                    "query_text": "주문 상태별 집계",
                                    "from_tables": ["orders"],
                                    "select_columns": ["status"],
                                    "query_summary_line": "> 검색한 문구: 주문 상태별 집계 (테이블 필터: orders, 컬럼 필터: status)",
                                }
                            ]
                        },
                        "status": "passed",
                    },
                ],
                "review": {
                    "feedback": "",
                    "passed": True,
                    "retry_count": 0,
                    "retry_step_index": 0,
                    "escalation_reason": "",
                    "transition_reason": "",
                },
            },
        }
    )

    assert captured["query_summary_line"] == "> 검색한 문구: 주문 상태별 집계 (테이블 필터: orders, 컬럼 필터: status)"
    query_items = captured["query_items"]
    assert isinstance(query_items, list)
    assert len(query_items) == 1
    assert query_items[0]["query_text"] == "주문 상태별 집계"


@pytest.mark.asyncio
async def test_history_saver_prefers_query_summary_line_from_artifact(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def _fake_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        captured["query_summary_line"] = query_summary_line

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _fake_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 10,
            "sanitized_messages": [HumanMessage(content="쿼리 보여줘")],
            "messages": [HumanMessage(content="쿼리 보여줘"), AIMessage(content="결과입니다.")],
            "display_response": "결과입니다.",
            "final_response": "결과입니다.",
            "execution": {
                "context_summary": "",
                "latest_step_index": 0,
                "step_outputs": [
                    {
                        "step_index": 0,
                        "route": "query_agent",
                        "objective": "현재",
                        "expected_output": "SQL",
                        "text_output": "현재 SQL",
                        "artifacts": {
                            "query": [
                                {
                                    "query_sql_markdown": "```sql\nSELECT 1;\n```",
                                    "query_text": "주문 상태별 집계",
                                    "from_tables": ["orders"],
                                    "select_columns": ["status"],
                                    "query_summary_line": "> 검색한 문구: 주문 상태별 집계",
                                }
                            ]
                        },
                        "status": "passed",
                    }
                ],
                "review": {
                    "feedback": "",
                    "passed": True,
                    "retry_count": 0,
                    "retry_step_index": 0,
                    "escalation_reason": "",
                    "transition_reason": "",
                },
            },
        }
    )

    assert captured["query_summary_line"] == "> 검색한 문구: 주문 상태별 집계"


@pytest.mark.asyncio
async def test_history_saver_does_not_reconstruct_query_summary_line(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def _fake_append_thread_turn_messages(
        thread_id, *, user_id, user_message, assistant_message, query_summary_line="", query_items=None
    ):
        captured["query_summary_line"] = query_summary_line

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.history_saver.append_thread_turn_messages",
        _fake_append_thread_turn_messages,
    )

    node = history_saver_node(LLMConfig(model="gpt-4.1-mini"))
    await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 10,
            "sanitized_messages": [HumanMessage(content="쿼리 보여줘")],
            "messages": [HumanMessage(content="쿼리 보여줘"), AIMessage(content="결과입니다.")],
            "display_response": "결과입니다.",
            "final_response": "결과입니다.",
            "execution": {
                "context_summary": "",
                "latest_step_index": 0,
                "step_outputs": [
                    {
                        "step_index": 0,
                        "route": "query_agent",
                        "objective": "현재",
                        "expected_output": "SQL",
                        "text_output": "현재 SQL",
                        "artifacts": {
                            "query": [
                                {
                                    "query_sql_markdown": "```sql\nSELECT 1;\n```",
                                    "query_text": "주문 상태별 집계",
                                    "from_tables": ["orders"],
                                    "select_columns": ["status"],
                                }
                            ]
                        },
                        "status": "passed",
                    }
                ],
                "review": {
                    "feedback": "",
                    "passed": True,
                    "retry_count": 0,
                    "retry_step_index": 0,
                    "escalation_reason": "",
                    "transition_reason": "",
                },
            },
        }
    )

    assert captured["query_summary_line"] == ""
