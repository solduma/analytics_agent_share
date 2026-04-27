import asyncio

import pytest
from analytics_agent_core.state import LLMConfig
from analytics_agent_worker.agent.nodes.suggested_questions import suggested_questions_node
from langchain_core.messages import AIMessage, HumanMessage


@pytest.mark.asyncio
async def test_suggested_questions_node_generates_questions_and_updates_tokens(monkeypatch) -> None:
    class _FakeTool:
        async def __call__(self, *, final_response):
            _ = final_response
            return {
                "questions": ["다음 질문 1", "다음 질문 2", "다음 질문 3"],
                "model": "gpt-4.1-mini",
                "prompt_tokens": 5,
                "completion_tokens": 4,
                "total_tokens": 9,
            }

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.suggested_questions.create_suggested_questions_tool",
        lambda _config: _FakeTool(),
    )

    node = suggested_questions_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 10,
            "final_response": "매출이 증가했습니다.",
            "messages": [HumanMessage(content="매출 분석해줘"), AIMessage(content="매출이 증가했습니다.")],
        }
    )

    assert result["final_response"] == "매출이 증가했습니다."
    assert result["display_response"] == "매출이 증가했습니다."
    assert result["suggested_questions"] == ["다음 질문 1", "다음 질문 2", "다음 질문 3"]
    assert result["run_total_tokens"] == 19


@pytest.mark.asyncio
async def test_suggested_questions_node_falls_back_on_generation_error(monkeypatch) -> None:
    class _FailingTool:
        async def __call__(self, *, final_response):
            _ = final_response
            raise RuntimeError("llm unavailable")

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.suggested_questions.create_suggested_questions_tool",
        lambda _config: _FailingTool(),
    )

    node = suggested_questions_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "final_response": "응답입니다.",
            "messages": [AIMessage(content="응답입니다.")],
        }
    )

    assert result["display_response"] == "응답입니다."
    assert result["suggested_questions"] == [
        "이 결과를 한 줄로 요약해줘",
        "다음으로 확인하면 좋은 항목을 추천해줘",
        "핵심 내용을 표로 정리해줘",
    ]
    assert result["run_total_tokens"] == 0


@pytest.mark.asyncio
async def test_suggested_questions_node_falls_back_on_timeout(monkeypatch) -> None:
    class _SlowTool:
        async def __call__(self, *, final_response):
            _ = final_response
            await asyncio.sleep(60)
            return {"questions": ["질문 A", "질문 B", "질문 C"]}

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.suggested_questions.create_suggested_questions_tool",
        lambda _config: _SlowTool(),
    )

    node = suggested_questions_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "final_response": "응답입니다.",
            "messages": [AIMessage(content="응답입니다.")],
        }
    )

    assert result["display_response"] == "응답입니다."
    assert result["suggested_questions"] == [
        "이 결과를 한 줄로 요약해줘",
        "다음으로 확인하면 좋은 항목을 추천해줘",
        "핵심 내용을 표로 정리해줘",
    ]


@pytest.mark.asyncio
async def test_suggested_questions_node_uses_latest_ai_message_when_final_response_missing(monkeypatch) -> None:
    class _FakeTool:
        async def __call__(self, *, final_response):
            assert final_response == "마지막 AI 응답"
            return {
                "questions": ["다음 질문 1", "다음 질문 2", "다음 질문 3"],
                "model": "gpt-4.1-mini",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.suggested_questions.create_suggested_questions_tool",
        lambda _config: _FakeTool(),
    )

    node = suggested_questions_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "messages": [HumanMessage(content="요청"), AIMessage(content="마지막 AI 응답")],
        }
    )

    assert result["final_response"] == "마지막 AI 응답"
    assert result["display_response"] == "마지막 AI 응답"


@pytest.mark.asyncio
async def test_suggested_questions_node_uses_final_response_as_display_response(monkeypatch) -> None:
    class _FakeTool:
        async def __call__(self, *, final_response):
            assert final_response == "stale fallback"
            return {
                "questions": ["다음 질문 1", "다음 질문 2", "다음 질문 3"],
                "model": "gpt-4.1-mini",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.suggested_questions.create_suggested_questions_tool",
        lambda _config: _FakeTool(),
    )

    node = suggested_questions_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "final_response": "stale fallback",
            "messages": [HumanMessage(content="요청"), AIMessage(content="stale fallback")],
            "execution": {
                "latest_step_index": 2,
                "review": {
                    "feedback": "",
                    "passed": True,
                    "retry_count": 0,
                    "retry_step_index": 0,
                    "escalation_reason": "",
                    "transition_reason": "plan_completed",
                },
                "step_outputs": [
                    {
                        "step_index": 0,
                        "route": "viz_agent",
                        "objective": "시각화",
                        "expected_output": "차트",
                        "text_output": '월별 매출 차트를 렌더링합니다.\n{"type":"bar"}',
                        "artifacts": {
                            "sqldb": [],
                            "chartjs": [{"title": "월별 매출", "config": {"type": "bar"}}],
                            "query": [],
                            "file": [],
                            "export": [],
                            "in_house": [],
                        },
                        "status": "passed",
                    },
                    {
                        "step_index": 1,
                        "route": "sqldb_agent",
                        "objective": "SQL",
                        "expected_output": "집계 SQL",
                        "text_output": "```sql\nSELECT month, SUM(revenue) FROM sales GROUP BY month;\n```",
                        "artifacts": {
                            "sqldb": [
                                {"type": "sql", "content": "SELECT month, SUM(revenue) FROM sales GROUP BY month;"}
                            ],
                            "chartjs": [],
                            "query": [],
                            "file": [],
                            "export": [],
                            "in_house": [],
                        },
                        "status": "passed",
                    },
                    {
                        "step_index": 2,
                        "route": "report_agent",
                        "objective": "설명",
                        "expected_output": "보고서",
                        "text_output": "매출은 3월 저점 이후 증가 추세입니다.",
                        "artifacts": {
                            "sqldb": [],
                            "chartjs": [],
                            "query": [],
                            "file": [],
                            "export": [],
                            "in_house": [],
                        },
                        "status": "passed",
                    },
                ],
            },
        }
    )

    assert result["final_response"] == "stale fallback"
    assert result["display_response"] == "stale fallback"


@pytest.mark.asyncio
async def test_suggested_questions_node_keeps_viz_only_response_without_report(monkeypatch) -> None:
    class _FakeTool:
        async def __call__(self, *, final_response):
            assert final_response == "월별 매출 차트를 렌더링합니다."
            return {
                "questions": ["다음 질문 1", "다음 질문 2", "다음 질문 3"],
                "model": "gpt-4.1-mini",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.suggested_questions.create_suggested_questions_tool",
        lambda _config: _FakeTool(),
    )

    node = suggested_questions_node(LLMConfig(model="gpt-4.1-mini"))
    result = await node(
        {
            "user_id": "user-1",
            "department_id": None,
            "run_id": "run-1",
            "thread_id": "thread-1",
            "run_total_tokens": 0,
            "messages": [HumanMessage(content="요청"), AIMessage(content="월별 매출 차트를 렌더링합니다.")],
            "execution": {
                "latest_step_index": 0,
                "review": {
                    "feedback": "",
                    "passed": True,
                    "retry_count": 0,
                    "retry_step_index": 0,
                    "escalation_reason": "",
                    "transition_reason": "plan_completed",
                },
                "step_outputs": [
                    {
                        "step_index": 0,
                        "route": "viz_agent",
                        "objective": "시각화",
                        "expected_output": "차트",
                        "text_output": "월별 매출 차트를 렌더링합니다.",
                        "artifacts": {
                            "sqldb": [],
                            "chartjs": [{"title": "월별 매출", "config": {"type": "bar"}}],
                            "query": [],
                            "file": [],
                            "export": [],
                            "in_house": [],
                        },
                        "status": "passed",
                    }
                ],
            },
        }
    )

    assert result["display_response"] == "월별 매출 차트를 렌더링합니다."
