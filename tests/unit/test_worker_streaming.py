from analytics_agent_core.state import ChatMessage, LLMConfig
from analytics_agent_worker.agent.worker import (
    ChartJSArtifact,
    HitlArtifact,
    LLMService,
    QueryArtifact,
    SuggestedQuestionsArtifact,
    _build_graph_input,
)
from langchain_core.messages import HumanMessage


class _FakeApp:
    history_saver_seen = False

    async def astream_events(self, _graph_input, config=None, version=None):
        _ = config, version
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "governance_pii_checker_agent"},
            "data": {
                "output": {
                    "final_response": "안녕하세요. 반갑습니다.",
                }
            },
        }
        # 최종 사용자 출력은 suggested_questions node output의 display_response에서 방출된다.
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "suggested_questions"},
            "data": {
                "output": {
                    "display_response": "안녕하세요. 반갑습니다.",
                    "final_response": "안녕하세요. 반갑습니다.",
                    "suggested_questions": ["질문 1", "질문 2", "질문 3"],
                }
            },
        }
        _FakeApp.history_saver_seen = True
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "history_saver"},
            "data": {
                "output": {
                    "display_response": "안녕하세요. 반갑습니다.",
                    "final_response": "안녕하세요. 반갑습니다.",
                    "suggested_questions": ["질문 1", "질문 2", "질문 3"],
                }
            },
        }

    async def ainvoke(self, _graph_input, config=None):
        _ = config
        return {
            "display_response": "안녕하세요. 반갑습니다.",
            "final_response": "안녕하세요. 반갑습니다.",
            "suggested_questions": ["질문 1", "질문 2", "질문 3"],
            "messages": [],
        }


class _FakeAppNoFinalResponse:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "suggested_questions"},
            "data": {
                "output": {
                    "display_response": "",
                    "final_response": "",
                    "suggested_questions": ["질문 1", "질문 2", "질문 3"],
                }
            },
        }
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "history_saver"},
            "data": {
                "output": {
                    "display_response": "",
                    "final_response": "",
                    "suggested_questions": ["질문 1", "질문 2", "질문 3"],
                }
            },
        }

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "",
            "final_response": "",
            "suggested_questions": ["질문 1", "질문 2", "질문 3"],
            "messages": [],
        }


class _FakeAppFallbackNoFinalResponse:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        if False:
            yield {}
        raise RuntimeError("v2 stream unavailable")

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "",
            "final_response": "",
            "suggested_questions": ["질문 1", "질문 2", "질문 3"],
            "messages": [],
        }


class _FakeAppNoHistoryReemit:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "suggested_questions"},
            "data": {
                "output": {
                    "display_response": "suggested response",
                    "final_response": "suggested response",
                    "suggested_questions": ["질문 1"],
                }
            },
        }
        yield {
            "event": "on_chain_end",
            "metadata": {"langgraph_node": "history_saver"},
            "data": {
                "output": {
                    "display_response": "history response",
                    "final_response": "history response",
                    "suggested_questions": ["질문 1"],
                }
            },
        }

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "suggested response",
            "final_response": "suggested response",
            "suggested_questions": ["질문 1"],
            "messages": [],
        }


class _FakeAppTextThenArtifacts:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        yield {
            "event": "on_chain_start",
            "name": "viz_agent",
            "metadata": {"langgraph_node": "viz_agent"},
            "data": {"input": {}},
        }
        yield {
            "event": "on_custom_event",
            "name": "chartjs_artifact",
            "metadata": {"langgraph_node": "viz_agent"},
            "data": {"title": "매출 차트", "config": {"type": "bar", "data": {"labels": ["1월"], "datasets": []}}},
        }
        yield {
            "event": "on_chain_end",
            "name": "suggested_questions",
            "metadata": {"langgraph_node": "suggested_questions"},
            "data": {
                "output": {
                    "display_response": "설명 텍스트",
                    "final_response": "설명 텍스트",
                    "suggested_questions": [],
                }
            },
        }
        yield {
            "event": "on_chain_end",
            "name": "history_saver",
            "metadata": {"langgraph_node": "history_saver"},
            "data": {
                "output": {
                    "display_response": "설명 텍스트",
                    "final_response": "설명 텍스트",
                    "suggested_questions": [],
                }
            },
        }

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "설명 텍스트",
            "final_response": "설명 텍스트",
            "suggested_questions": [],
            "messages": [],
        }


class _FakeAppTextThenQueryArtifacts:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        yield {
            "event": "on_chain_start",
            "name": "query_agent",
            "metadata": {"langgraph_node": "query_agent"},
            "data": {"input": {}},
        }
        yield {
            "event": "on_custom_event",
            "name": "query_artifact",
            "metadata": {"langgraph_node": "query_agent"},
            "data": {
                "source": "rag",
                "language": "sql",
                "query_sql": "SELECT 1;",
                "similarity_score": 0.91,
                "rank": 1,
            },
        }
        yield {
            "event": "on_chain_end",
            "name": "suggested_questions",
            "metadata": {"langgraph_node": "suggested_questions"},
            "data": {
                "output": {
                    "display_response": "설명 텍스트",
                    "final_response": "설명 텍스트",
                    "suggested_questions": [],
                }
            },
        }
        yield {
            "event": "on_chain_end",
            "name": "history_saver",
            "metadata": {"langgraph_node": "history_saver"},
            "data": {
                "output": {
                    "display_response": "설명 텍스트",
                    "final_response": "설명 텍스트",
                    "suggested_questions": [],
                }
            },
        }

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "설명 텍스트",
            "final_response": "설명 텍스트",
            "suggested_questions": [],
            "messages": [],
        }


class _FakeAppQueryRetrySecondRunNoArtifact:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        # first query_agent attempt emits query artifact
        yield {
            "event": "on_chain_start",
            "name": "query_agent",
            "metadata": {"langgraph_node": "query_agent"},
            "data": {"input": {}},
        }
        yield {
            "event": "on_custom_event",
            "name": "query_artifact",
            "metadata": {"langgraph_node": "query_agent"},
            "data": {
                "source": "rag",
                "language": "sql",
                "query_sql": "SELECT 1;",
                "similarity_score": 0.91,
                "rank": 1,
            },
        }
        # second query_agent attempt starts, but does not emit a new artifact
        yield {
            "event": "on_chain_start",
            "name": "query_agent",
            "metadata": {"langgraph_node": "query_agent"},
            "data": {"input": {}},
        }
        yield {
            "event": "on_chain_end",
            "name": "suggested_questions",
            "metadata": {"langgraph_node": "suggested_questions"},
            "data": {
                "output": {
                    "display_response": "설명 텍스트",
                    "final_response": "설명 텍스트",
                    "suggested_questions": [],
                }
            },
        }
        yield {
            "event": "on_chain_end",
            "name": "history_saver",
            "metadata": {"langgraph_node": "history_saver"},
            "data": {
                "output": {
                    "display_response": "설명 텍스트",
                    "final_response": "설명 텍스트",
                    "suggested_questions": [],
                }
            },
        }

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "설명 텍스트",
            "final_response": "설명 텍스트",
            "suggested_questions": [],
            "messages": [],
        }


def test_astream_emits_display_response_before_history_saver(monkeypatch) -> None:
    _FakeApp.history_saver_seen = False
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeApp(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())

    text = "".join(
        str(getattr(chunk, "content", "")) for chunk in chunks if not isinstance(chunk, SuggestedQuestionsArtifact)
    )
    suggestions = [chunk for chunk in chunks if isinstance(chunk, SuggestedQuestionsArtifact)]

    assert text == "안녕하세요. 반갑습니다."
    assert len(suggestions) == 1
    assert suggestions[0].questions == ["질문 1", "질문 2", "질문 3"]
    assert _FakeApp.history_saver_seen is True


def test_build_graph_input_initializes_transient_response_state() -> None:
    state = _build_graph_input(
        [HumanMessage(content="안녕")],
        user_id="user-1",
        thread_id="thread-1",
    )

    assert state["final_response"] == ""
    assert state["display_response"] == ""
    assert state["suggested_questions"] == []
    assert state["execution"] == {}


def test_astream_does_not_emit_suggestions_without_final_response_in_v2(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppNoFinalResponse(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    suggestions = [chunk for chunk in chunks if isinstance(chunk, SuggestedQuestionsArtifact)]

    assert suggestions == []


def test_astream_does_not_emit_suggestions_without_final_response_in_fallback(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppFallbackNoFinalResponse(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    suggestions = [chunk for chunk in chunks if isinstance(chunk, SuggestedQuestionsArtifact)]

    assert suggestions == []


def test_astream_does_not_reemit_text_at_history_saver_when_suggested_response_already_emitted(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppNoHistoryReemit(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    text = "".join(
        str(getattr(chunk, "content", "")) for chunk in chunks if not isinstance(chunk, SuggestedQuestionsArtifact)
    )
    assert text == "suggested response"


def test_astream_emits_text_before_chart_artifacts(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppTextThenArtifacts(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    first_text_index = next((idx for idx, chunk in enumerate(chunks) if str(getattr(chunk, "content", "")).strip()), -1)
    first_chart_index = next((idx for idx, chunk in enumerate(chunks) if isinstance(chunk, ChartJSArtifact)), -1)

    assert first_text_index >= 0
    assert first_chart_index >= 0
    assert first_text_index < first_chart_index


def test_astream_emits_text_before_query_artifacts(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppTextThenQueryArtifacts(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    first_text_index = next((idx for idx, chunk in enumerate(chunks) if str(getattr(chunk, "content", "")).strip()), -1)
    first_query_index = next((idx for idx, chunk in enumerate(chunks) if isinstance(chunk, QueryArtifact)), -1)

    assert first_text_index >= 0
    assert first_query_index >= 0
    assert first_text_index < first_query_index


def test_astream_keeps_query_artifacts_across_query_agent_retry_until_history_saver(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppQueryRetrySecondRunNoArtifact(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    query_artifacts = [chunk for chunk in chunks if isinstance(chunk, QueryArtifact)]

    assert len(query_artifacts) == 1
    assert query_artifacts[0].query.get("query_sql") == "SELECT 1;"


class _InterruptStub:
    def __init__(self, value: dict) -> None:
        self.value = value


class _StateSnapshotStub:
    def __init__(self, interrupts: tuple[_InterruptStub, ...]) -> None:
        self.interrupts = interrupts


class _FakeAppHitlInterrupt:
    async def astream_events(self, _graph_input, config=None, version=None):
        _ = _graph_input, config, version
        yield {
            "event": "on_chain_start",
            "metadata": {"langgraph_node": "plan_approval_gate"},
            "name": "plan_approval_gate",
            "data": {"input": {}},
        }
        yield {
            "event": "on_chain_end",
            "metadata": {"thread_id": "thread-1"},
            "name": "LangGraph",
            "data": {"output": {}},
        }

    def get_state(self, _config=None):
        return _StateSnapshotStub(
            interrupts=(
                _InterruptStub(
                    {
                        "type": "plan_approval",
                        "stage": "planner",
                        "request_id": "req-123",
                        "question": "아래 분석 계획으로 진행할까요?",
                        "plan_preview": "1. route=report_agent",
                        "plan_note": {
                            "summary": "정보가 부족합니다.",
                            "required_inputs": ["데이터 출처"],
                            "clarifying_questions": ["어떤 기간인가요?"],
                        },
                        "allowed_decisions": ["approve", "reject"],
                    }
                ),
            )
        )

    async def ainvoke(self, _graph_input, config=None):
        _ = _graph_input, config
        return {
            "display_response": "",
            "final_response": "",
            "suggested_questions": [],
            "messages": [],
        }


class _FakeAppHitlInterruptNoAllowedDecisions(_FakeAppHitlInterrupt):
    def get_state(self, _config=None):
        return _StateSnapshotStub(
            interrupts=(
                _InterruptStub(
                    {
                        "type": "plan_approval",
                        "stage": "planner",
                        "request_id": "req-456",
                        "question": "아래 분석 계획으로 진행할까요?",
                        "plan_preview": "1. route=report_agent",
                    }
                ),
            )
        )


def test_astream_emits_hitl_artifact_on_interrupt(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppHitlInterrupt(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    hitl_chunks = [chunk for chunk in chunks if isinstance(chunk, HitlArtifact)]

    assert len(hitl_chunks) == 1
    assert hitl_chunks[0].stage == "planner"
    assert hitl_chunks[0].request_id == "req-123"
    assert hitl_chunks[0].allowed_decisions == ["approve", "reject"]
    assert hitl_chunks[0].plan_note == {
        "summary": "정보가 부족합니다.",
        "required_inputs": ["데이터 출처"],
        "clarifying_questions": ["어떤 기간인가요?"],
    }


def test_astream_resume_emits_hitl_artifact_on_edit_replan_interrupt(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _FakeAppResumeInterrupt(_FakeAppHitlInterrupt):
        async def astream_events(self, _graph_input, config=None, version=None):
            captured["graph_input_type"] = type(_graph_input).__name__
            captured["config"] = config
            captured["version"] = version
            async for event in super().astream_events(_graph_input, config=config, version=version):
                yield event

    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppResumeInterrupt(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream_resume(
            user_id="user-1",
            thread_id="thread-1",
            decision="edit",
            request_id="req-123",
            edit_instruction="표 중심으로 다시",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    hitl_chunks = [chunk for chunk in chunks if isinstance(chunk, HitlArtifact)]

    assert captured["graph_input_type"] == "Command"
    assert captured["version"] == "v2"
    assert len(hitl_chunks) == 1
    assert hitl_chunks[0].request_id == "req-123"
    assert hitl_chunks[0].allowed_decisions == ["approve", "reject"]


def test_astream_hitl_defaults_allowed_decisions_to_approve_reject(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.agent.graph.build_graph",
        lambda _agent_llm_configs, **_kwargs: _FakeAppHitlInterruptNoAllowedDecisions(),
    )

    service = LLMService(LLMConfig(model="gpt-4.1-mini", streaming=True))

    async def _collect():
        chunks = []
        async for chunk in service.astream(
            [ChatMessage(role="user", content="안녕")],
            user_id="user-1",
            thread_id="thread-1",
        ):
            chunks.append(chunk)
        return chunks

    import asyncio

    chunks = asyncio.run(_collect())
    hitl_chunks = [chunk for chunk in chunks if isinstance(chunk, HitlArtifact)]

    assert len(hitl_chunks) == 1
    assert hitl_chunks[0].request_id == "req-456"
    assert hitl_chunks[0].allowed_decisions == ["approve", "reject"]
