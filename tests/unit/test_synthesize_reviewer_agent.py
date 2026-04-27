import pytest
from analytics_agent_worker.agent.nodes.synthesize_reviewer_agent import (
    synthesize_reviewer_agent_node,
)
from langchain_core.messages import AIMessage


class _DummyStructuredLLM:
    def __init__(self, result):
        self._result = result
        self.messages = None
        self.calls = 0

    async def ainvoke(self, messages):
        self.messages = messages
        self.calls += 1
        return self._result


class _DummyLLM:
    def __init__(self, *, structured_result, synthesis_content=""):
        self.structured = _DummyStructuredLLM(structured_result)
        self.synthesis_content = synthesis_content
        self.synthesis_messages = None
        self.synthesis_calls = 0

    def with_structured_output(self, *_args, **_kwargs):
        return self.structured

    async def ainvoke(self, messages):
        self.synthesis_messages = messages
        self.synthesis_calls += 1
        return AIMessage(content=self.synthesis_content)


def _review_result(*, sufficient: bool, feedback: str):
    return {
        "parsed": type(
            "Parsed",
            (),
            {
                "sufficient": sufficient,
                "feedback": feedback,
            },
        )(),
        "raw": AIMessage(content='{"sufficient": true, "feedback": "ok"}'),
        "parsing_error": None,
    }


@pytest.mark.asyncio
async def test_synthesize_reviewer_skips_llm_for_viz_chart_output(monkeypatch) -> None:
    llm = _DummyLLM(structured_result=_review_result(sufficient=False, feedback="unused"))
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.read_prompt_text",
        lambda _key, default_rel_path=None: "prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.extract_usage",
        lambda _raw: (0, 0, 0),
    )

    node = synthesize_reviewer_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "planner": {
            "plan": [
                {
                    "route": "viz_agent",
                    "objective": "매출 차트를 생성한다.",
                    "expected_output": "차트와 설명",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                }
            ],
            "current_step_index": 0,
        },
        "execution": {
            "latest_step_index": 0,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "viz_agent",
                    "objective": "매출 차트를 생성한다.",
                    "expected_output": "차트와 설명",
                    "text_output": "차트를 생성했고 추세 설명도 준비했다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [{"title": "월별 매출", "config": {}}],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                }
            ],
            "review": {
                "feedback": "",
                "passed": False,
                "retry_count": 0,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "",
            },
        },
    }

    result = await node(state)

    assert result["execution"]["review"]["passed"] is True
    assert llm.structured.calls == 0
    assert llm.synthesis_calls == 0
    assert result["final_response"] == "차트를 생성했고 추세 설명도 준비했다."


@pytest.mark.asyncio
async def test_synthesize_reviewer_skips_llm_for_query_sql_markdown_output(monkeypatch) -> None:
    llm = _DummyLLM(structured_result=_review_result(sufficient=False, feedback="unused"))
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.read_prompt_text",
        lambda _key, default_rel_path=None: "prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.extract_usage",
        lambda _raw: (0, 0, 0),
    )

    node = synthesize_reviewer_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "planner": {
            "plan": [
                {
                    "route": "query_agent",
                    "objective": "이벤트 분석 SQL을 준비한다.",
                    "expected_output": "실행 가능한 SQL 레퍼런스",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                }
            ],
            "current_step_index": 0,
        },
        "execution": {
            "latest_step_index": 0,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "query_agent",
                    "objective": "이벤트 분석 SQL을 준비한다.",
                    "expected_output": "실행 가능한 SQL 레퍼런스",
                    "text_output": "응답 근거: RAG reference SQL\n검색 결과를 준비했습니다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [
                            {
                                "source": "rag",
                                "language": "sql",
                                "query_sql": "SELECT channel, region, COUNT(*) FROM events GROUP BY channel, region;",
                                "query_sql_markdown": "```sql\nSELECT channel, region, COUNT(*) FROM events GROUP BY channel, region;\n```",
                            }
                        ],
                        "sql_query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                }
            ],
            "review": {
                "feedback": "",
                "passed": False,
                "retry_count": 0,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "",
            },
        },
    }

    result = await node(state)

    assert result["execution"]["review"]["passed"] is True
    assert llm.structured.calls == 0
    assert llm.synthesis_calls == 0
    assert result["final_response"] == "응답 근거: RAG reference SQL\n검색 결과를 준비했습니다."


@pytest.mark.asyncio
async def test_synthesize_reviewer_prefers_current_step_text_output_on_last_step(monkeypatch) -> None:
    llm = _DummyLLM(
        structured_result=_review_result(sufficient=True, feedback="충분합니다."),
        synthesis_content="최종 응답으로 두 step 결과를 자연스럽게 합쳤습니다.",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.read_prompt_text",
        lambda _key, default_rel_path=None: "prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )

    node = synthesize_reviewer_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "planner": {
            "analysis_plan": "차트와 설명을 함께 제공한다.",
            "plan": [
                {
                    "route": "viz_agent",
                    "objective": "매출 차트를 만든다.",
                    "expected_output": "차트와 짧은 설명",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                },
                {
                    "route": "report_agent",
                    "objective": "차트 해설을 정리한다.",
                    "expected_output": "최종 사용자 설명",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                },
            ],
            "current_step_index": 1,
        },
        "execution": {
            "latest_step_index": 1,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "viz_agent",
                    "objective": "매출 차트를 만든다.",
                    "expected_output": "차트와 짧은 설명",
                    "text_output": "차트와 1차 설명을 준비했습니다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [{"title": "월별 매출", "config": {}}],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 1,
                    "route": "report_agent",
                    "objective": "차트 해설을 정리한다.",
                    "expected_output": "최종 사용자 설명",
                    "text_output": "보고용 해설 초안입니다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                },
            ],
            "review": {
                "feedback": "",
                "passed": False,
                "retry_count": 0,
                "retry_step_index": 1,
                "escalation_reason": "",
                "transition_reason": "",
            },
        },
    }

    result = await node(state)

    assert result["execution"]["review"]["passed"] is True
    assert llm.structured.calls == 1
    assert llm.synthesis_calls == 0
    assert result["final_response"] == "보고용 해설 초안입니다."


@pytest.mark.asyncio
async def test_synthesize_reviewer_prefers_current_step_text_over_viz_anchor(monkeypatch) -> None:
    llm = _DummyLLM(
        structured_result=_review_result(sufficient=True, feedback="충분합니다."),
        synthesis_content="추가 설명은 이 차트가 최근 상승 추세를 보여준다는 점입니다.",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.read_prompt_text",
        lambda _key, default_rel_path=None: "prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )

    node = synthesize_reviewer_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "planner": {
            "analysis_plan": "차트와 후속 해설을 함께 제공한다.",
            "plan": [
                {
                    "route": "viz_agent",
                    "objective": "차트를 만든다.",
                    "expected_output": "차트와 설명",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                },
                {
                    "route": "query_agent",
                    "objective": "후속 설명을 더한다.",
                    "expected_output": "최종 사용자 설명",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                },
            ],
            "current_step_index": 1,
        },
        "execution": {
            "latest_step_index": 1,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "viz_agent",
                    "objective": "차트를 만든다.",
                    "expected_output": "차트와 설명",
                    "text_output": "이 차트는 월별 매출이 1월부터 3월까지 꾸준히 증가했음을 보여줍니다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [{"title": "월별 매출", "config": {}}],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "passed",
                },
                {
                    "step_index": 1,
                    "route": "query_agent",
                    "objective": "후속 설명을 더한다.",
                    "expected_output": "최종 사용자 설명",
                    "text_output": "후속 설명 초안입니다.",
                    "artifacts": {
                        "sqldb": [],
                        "chartjs": [],
                        "query": [{"language": "python", "content": "print('ok')"}],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                },
            ],
            "review": {
                "feedback": "",
                "passed": False,
                "retry_count": 0,
                "retry_step_index": 1,
                "escalation_reason": "",
                "transition_reason": "",
            },
        },
    }

    result = await node(state)

    assert result["final_response"] == "후속 설명 초안입니다."
    assert llm.synthesis_calls == 0


@pytest.mark.asyncio
async def test_synthesize_reviewer_does_not_synthesize_before_last_step(monkeypatch) -> None:
    llm = _DummyLLM(
        structured_result=_review_result(sufficient=True, feedback="좋습니다."),
        synthesis_content="should not be used",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.read_prompt_text",
        lambda _key, default_rel_path=None: "prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.synthesize_reviewer_agent.extract_usage",
        lambda _raw: (1, 1, 2),
    )

    node = synthesize_reviewer_agent_node(type("Cfg", (), {"model": "test-model"})())
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 0,
        "planner": {
            "analysis_plan": "두 step을 순서대로 수행한다.",
            "plan": [
                {
                    "route": "sqldb_agent",
                    "objective": "데이터를 조회한다.",
                    "expected_output": "집계 결과",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                },
                {
                    "route": "report_agent",
                    "objective": "설명을 정리한다.",
                    "expected_output": "최종 사용자 설명",
                    "required_data": [],
                    "source_segment_indexes": [],
                    "exclusion_filters": [],
                },
            ],
            "current_step_index": 0,
        },
        "execution": {
            "latest_step_index": 0,
            "step_outputs": [
                {
                    "step_index": 0,
                    "route": "sqldb_agent",
                    "objective": "데이터를 조회한다.",
                    "expected_output": "집계 결과",
                    "text_output": "SQL 결과 초안",
                    "artifacts": {
                        "sqldb": [{"type": "sql", "content": "SQL 결과 초안"}],
                        "chartjs": [],
                        "query": [],
                        "file": [],
                        "export": [],
                        "in_house": [],
                    },
                    "status": "draft",
                }
            ],
            "review": {
                "feedback": "",
                "passed": False,
                "retry_count": 0,
                "retry_step_index": 0,
                "escalation_reason": "",
                "transition_reason": "",
            },
        },
    }

    result = await node(state)

    assert result["execution"]["review"]["passed"] is True
    assert "final_response" not in result
    assert llm.structured.calls == 1
    assert llm.synthesis_calls == 0
