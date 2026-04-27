import json

import pytest
from analytics_agent_worker.agent.nodes.query_agent import (
    _build_query_summary_line,
    _build_query_tool_defaults,
    query_agent_node,
)
from langchain_core.messages import AIMessage


class _DummyLLM:
    def __init__(self, response):
        self._response = response
        self.calls = 0

    async def ainvoke(self, _messages):
        self.calls += 1
        return self._response


def _base_state() -> dict:
    return {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "messages": [],
        "planner": {
            "analysis_plan": "",
            "plan": [
                {
                    "route": "query_agent",
                    "source_segment_indexes": [1],
                    "exclusion_filters": [],
                    "rationale": "query 필요",
                    "objective": "query 생성",
                    "required_data": [],
                    "expected_output": "SQL",
                }
            ],
            "sufficient_info": True,
            "data_readiness": "ready",
            "followup_message": "",
            "current_step_index": 0,
        },
        "routing": {
            "entry_route": "analysis_subgraph",
            "selected_branch": "query_agent",
            "skill_route": "query_agent",
            "rationale": "test",
            "auth_status": "authorized",
            "post_history_destination": "history_saver",
        },
    }


def test_build_query_tool_defaults_extracts_semantic_extraction_query_fields() -> None:
    state = {
        "semantic_extraction": json.dumps(
            {
                "branch": "query_agent",
                "query_text": "지난달 매출 SQL",
                "from_tables": ["sales_data", "sales_data"],
                "select_columns": ["customer_id", "total_amount", "customer_id"],
                "top_k": 6,
            },
            ensure_ascii=False,
        )
    }

    defaults = _build_query_tool_defaults(state)
    assert defaults["query_text"] == "지난달 매출 SQL"
    assert defaults["from_tables"] == ["sales_data"]
    assert defaults["select_columns"] == ["customer_id", "total_amount"]
    assert defaults["k"] == 6


def test_build_query_summary_line_hides_filter_meta_when_fallback_used() -> None:
    summary_line = _build_query_summary_line(
        query_text="거래 내역 조회",
        from_tables=["transaction"],
        select_columns=["transaction_id", "amount"],
        filter_applied=True,
        fallback_used=True,
    )

    assert summary_line == "> 검색한 문구: 거래 내역 조회"


@pytest.mark.asyncio
async def test_query_agent_rag_hit_builds_summary_and_populates_query_artifacts(monkeypatch) -> None:
    state = _base_state()
    state["semantic_extraction"] = json.dumps(
        {
            "branch": "query_agent",
            "query_text": "주문 상태별 집계",
            "from_tables": ["orders"],
            "select_columns": ["status", "total_amount"],
            "top_k": 2,
        },
        ensure_ascii=False,
    )

    dummy_llm = _DummyLLM(AIMessage(content="응답 근거: RAG reference SQL\n검색 결과를 요약했습니다."))
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.create_chat_llm",
        lambda _config: dummy_llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.read_prompt_text",
        lambda *_args, **_kwargs: "query prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.retrieve_related_raw_sql_with_scores",
        lambda **_kwargs: (
            [
                {
                    "content": "SELECT status, SUM(total_amount) FROM orders GROUP BY status;",
                    "similarity_score": 0.93,
                    "rank": 1,
                },
                {
                    "content": "SELECT status, COUNT(*) FROM orders GROUP BY status;",
                    "similarity_score": 0.89,
                    "rank": 2,
                },
            ],
            False,
        ),
    )

    node = query_agent_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(state)

    assert dummy_llm.calls == 1
    assert result["run_total_tokens"] == 0
    step_output = result["execution"]["step_outputs"][0]
    assert "응답 근거: RAG reference SQL" in step_output["text_output"]
    assert len(step_output["artifacts"]["query"]) == 2
    assert step_output["artifacts"]["query"][0]["source"] == "rag"
    assert step_output["artifacts"]["query"][0]["language"] == "sql"
    assert (
        step_output["artifacts"]["query"][0]["query_sql"]
        == "SELECT status, SUM(total_amount) FROM orders GROUP BY status;"
    )
    assert step_output["artifacts"]["query"][0]["similarity_score"] == 0.93
    assert step_output["artifacts"]["query"][0]["rank"] == 1
    assert step_output["artifacts"]["query"][0]["query_text"] == "주문 상태별 집계"
    assert step_output["artifacts"]["query"][0]["from_tables"] == ["orders"]
    assert step_output["artifacts"]["query"][0]["select_columns"] == ["status", "total_amount"]
    assert (
        step_output["artifacts"]["query"][0]["query_summary_line"]
        == "> 검색한 문구: 주문 상태별 집계 (테이블 필터: orders, 컬럼 필터: status, total_amount)"
    )
    assert "참고 SQL 쿼리:" in step_output["artifacts"]["query"][0]["query_section_markdown"]
    assert (
        "SELECT status, SUM(total_amount) FROM orders GROUP BY status;"
        in step_output["artifacts"]["query"][0]["query_section_markdown"]
    )
    assert step_output["artifacts"]["query"][0]["k"] == 2
    assert step_output["artifacts"]["query"][0]["fallback_used"] is False
    assert step_output["artifacts"]["query"][0]["filter_applied"] is True


@pytest.mark.asyncio
async def test_query_agent_rag_miss_falls_back_to_llm(monkeypatch) -> None:
    state = _base_state()
    state["semantic_extraction"] = json.dumps(
        {
            "branch": "query_agent",
            "query_text": "유사 SQL 없는 질의",
            "from_tables": [],
            "select_columns": [],
            "top_k": 4,
        },
        ensure_ascii=False,
    )

    dummy_llm = _DummyLLM(AIMessage(content="```sql\nSELECT 1;\n```"))
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.create_chat_llm",
        lambda _config: dummy_llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.read_prompt_text",
        lambda *_args, **_kwargs: "query prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.retrieve_related_raw_sql_with_scores",
        lambda **_kwargs: ([], False),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.extract_usage",
        lambda _raw: (10, 5, 15),
    )

    node = query_agent_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(state)

    assert dummy_llm.calls == 1
    assert result["run_total_tokens"] == 15
    step_output = result["execution"]["step_outputs"][0]
    assert step_output["text_output"] == "```sql\nSELECT 1;\n```"
    assert step_output["artifacts"]["query"] == []


@pytest.mark.asyncio
async def test_query_agent_uses_default_top_k_three_when_missing(monkeypatch) -> None:
    state = _base_state()
    state["semantic_extraction"] = json.dumps(
        {
            "branch": "query_agent",
            "query_text": "기본 top_k 확인",
            "from_tables": [],
            "select_columns": [],
        },
        ensure_ascii=False,
    )

    captured: dict[str, int] = {}

    def _fake_retrieve(**kwargs):
        captured["k"] = int(kwargs.get("k", -1))
        return ([], False)

    dummy_llm = _DummyLLM(AIMessage(content="```sql\nSELECT 1;\n```"))
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.create_chat_llm",
        lambda _config: dummy_llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.read_prompt_text",
        lambda *_args, **_kwargs: "query prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.query_agent.retrieve_related_raw_sql_with_scores",
        _fake_retrieve,
    )

    node = query_agent_node(type("Cfg", (), {"model": "test-model"})())
    await node(state)

    assert captured["k"] == 3
