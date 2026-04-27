# 파일 위치: packages/worker/src/analytics_agent_worker/agent/worker.py
# 목적: LangGraph 실행 서비스와 Celery 워커 실행 진입점을 제공한다.

import asyncio
import logging
import subprocess
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any

from analytics_agent_core.state import AgentLLMConfigs, LLMConfig
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    BaseMessageChunk,
    HumanMessage,
    SystemMessage,
)
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from analytics_agent_worker.agent.celery_app import celery_app
from analytics_agent_worker.agent.progress import build_node_lifecycle_event
from analytics_agent_worker.agent.settings import get_worker_setting_section


@dataclass
class ChartJSArtifact:
    """Sentinel type that carries a single Chart.js payload emitted by viz_agent as a custom event."""

    title: str
    config: dict
    filtered_by: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.filtered_by is None:
            self.filtered_by = []


@dataclass
class DashboardFilterArtifact:
    """Sentinel type that carries a dashboard filter definition from the analysis_agent node."""

    filter: dict


@dataclass
class QueryArtifact:
    """Sentinel type that carries a query/sql artifact emitted by query_agent."""

    query: dict


@dataclass
class SuggestedQuestionsArtifact:
    """Sentinel type that carries suggested follow-up questions to the UI."""

    questions: list[str]


@dataclass
class HitlArtifact:
    """Sentinel type that carries HITL approval payload for the UI."""

    stage: str
    request_id: str
    question: str
    plan_preview: str
    allowed_decisions: list[str]
    plan_note: dict[str, Any] | None = None


DEFAULT_USER_ID = "unknown"
DEFAULT_THREAD_ID = "unknown"
DISPLAY_RESPONSE_STATE_NODE = "suggested_questions"
FINAL_RESPONSE_STATE_NODE = "history_saver"
_VIZ_AGENT_NODE_NAME = "viz_agent"
logger = logging.getLogger(__name__)


class ArtifactBuffer:
    """Buffer viz_agent custom artifacts for a single astream invocation.

    reset() is triggered by the top-level LangGraph node named "viz_agent". add() stores payloads
    from the "chartjs_artifact" and "dashboard_filter_artifact" custom events. flush() returns a
    snapshot without clearing so late-arriving events in the same stream are not silently discarded.
    clear() is called only after the stream finishes consuming the flushed artifacts.
    """

    def __init__(self) -> None:
        self._artifacts: list[ChartJSArtifact | DashboardFilterArtifact | QueryArtifact] = []

    def reset(self) -> None:
        """Clear all buffered artifacts."""
        count = len(self._artifacts)
        self._artifacts.clear()
        logger.debug("ArtifactBuffer.reset: cleared %d buffered artifact(s)", count)

    def add(self, event_name: str, payload: dict[str, Any]) -> None:
        """Append a buffered artifact built from a custom event payload."""
        if event_name == "chartjs_artifact":
            config = payload.get("config")
            if config is not None:
                self._artifacts.append(
                    ChartJSArtifact(
                        title=payload.get("title", ""),
                        config=config,
                        filtered_by=payload.get("filtered_by") or [],
                    )
                )
                logger.debug("ArtifactBuffer.add: buffered chartjs_artifact; total=%d", len(self._artifacts))
        elif event_name == "dashboard_filter_artifact" and payload is not None:
            self._artifacts.append(DashboardFilterArtifact(filter=payload))
            logger.debug("ArtifactBuffer.add: buffered dashboard_filter_artifact; total=%d", len(self._artifacts))
        elif event_name == "query_artifact" and payload is not None:
            self._artifacts.append(QueryArtifact(query=payload))
            logger.debug("ArtifactBuffer.add: buffered query_artifact; total=%d", len(self._artifacts))

    def flush(self) -> list[ChartJSArtifact | DashboardFilterArtifact | QueryArtifact]:
        """Return buffered artifacts in order without clearing the buffer."""
        artifacts = self._artifacts.copy()
        logger.debug("ArtifactBuffer.flush: emitted %d artifact(s)", len(artifacts))
        return artifacts

    def clear(self) -> None:
        """Clear buffered artifacts after they have been emitted."""
        count = len(self._artifacts)
        self._artifacts.clear()
        logger.debug("ArtifactBuffer.clear: dropped %d buffered artifact(s)", count)
        return None


def _message_from_role(role: str, content: str) -> BaseMessage:
    """OpenAI 스타일 role 문자열을 LangChain 메시지 객체로 변환한다."""
    if role == "system":
        return SystemMessage(content=content)
    if role == "user":
        return HumanMessage(content=content)
    return AIMessage(content=content)


def to_lc_messages(messages: list[dict[str, str]]) -> list[BaseMessage]:
    """OpenAI 스타일 메시지 dict 목록을 LangChain 메시지 객체 목록으로 변환한다."""
    return [_message_from_role(message["role"], message["content"]) for message in messages]


def _build_graph_input(
    messages: list[BaseMessage],
    *,
    user_id: str = DEFAULT_USER_ID,
    thread_id: str = DEFAULT_THREAD_ID,
    department_id: str | None = None,
    skip_history_save: bool = False,
    allow_hitl: bool = True,
) -> dict[str, Any]:
    """그래프 실행에 필요한 공통 입력 state를 구성한다."""
    return {
        "messages": messages,
        "final_response": "",
        "display_response": "",
        "suggested_questions": [],
        "planner": {},
        "routing": {},
        "auth_probe": {},
        "execution": {},
        "governance": {},
        "hitl": {},
        "user_id": user_id,
        "thread_id": thread_id,
        "department_id": department_id,
        "skip_history_save": skip_history_save,
        "allow_hitl": allow_hitl,
        "run_id": str(uuid.uuid4()),
        "run_total_tokens": 0,
    }


def _coerce_request_messages(messages: Any) -> list[BaseMessage]:
    """Pydantic 메시지 목록을 LangChain 메시지 목록으로 변환한다."""
    return to_lc_messages([message.model_dump() for message in messages])


def _is_stream_message_chunk(chunk: Any) -> bool:
    """LangGraph 스트림에서 전달되는 메시지/메시지 청크 타입 여부를 판별한다."""
    return isinstance(chunk, (BaseMessage, BaseMessageChunk))


def _is_ai_message(chunk: Any) -> bool:
    """assistant/ai 계열 메시지만 스트림 전송 대상으로 허용한다."""
    return getattr(chunk, "type", "") == "ai"


def _is_full_ai_message(chunk: Any) -> bool:
    """스트림 청크가 아닌 완성된 assistant 메시지인지 판별한다."""
    return isinstance(chunk, BaseMessage) and not isinstance(chunk, BaseMessageChunk) and _is_ai_message(chunk)


def _iter_text_chunks(message: BaseMessage, *, chunk_size: int = 24) -> Iterator[AIMessageChunk]:
    """최종 메시지를 작은 assistant 청크들로 쪼개 스트리밍 형태로 맞춘다."""
    content = getattr(message, "content", None)
    if isinstance(content, str):
        for start in range(0, len(content), chunk_size):
            yield AIMessageChunk(content=content[start : start + chunk_size])


def _iter_text_value_chunks(text: str, *, chunk_size: int = 24) -> Iterator[AIMessageChunk]:
    """GraphState에 저장된 최종 응답 문자열을 assistant 청크로 쪼갠다."""
    for start in range(0, len(text), chunk_size):
        yield AIMessageChunk(content=text[start : start + chunk_size])


def _build_graph_config(*, user_id: str, thread_id: str) -> dict[str, Any]:
    """LangGraph 실행 간 동일한 요청 식별자를 config에 전달한다."""
    return {
        "configurable": {
            "user_id": user_id,
            "thread_id": thread_id,
        }
    }


def _is_history_saver_end_event(event: dict[str, Any]) -> bool:
    """history_saver 노드 종료 이벤트인지 판별한다."""
    metadata = event.get("metadata")
    if not isinstance(metadata, dict):
        return False
    if metadata.get("langgraph_node") != FINAL_RESPONSE_STATE_NODE:
        return False
    return event.get("event") == "on_chain_end"


def _is_suggested_questions_end_event(event: dict[str, Any]) -> bool:
    """suggested_questions 노드 종료 이벤트인지 판별한다."""
    metadata = event.get("metadata")
    if not isinstance(metadata, dict):
        return False
    if metadata.get("langgraph_node") != DISPLAY_RESPONSE_STATE_NODE:
        return False
    return event.get("event") == "on_chain_end"


def _extract_display_response_from_output_event(event: dict[str, Any]) -> str:
    """노드 종료 이벤트 output에서 외부 표시용 응답 텍스트를 추출한다."""
    data = event.get("data")
    if not isinstance(data, dict):
        return ""
    output = data.get("output")
    if not isinstance(output, dict):
        return ""
    display_response = str(output.get("display_response") or "").strip()
    if display_response:
        return display_response
    final_response = str(output.get("final_response") or "").strip()
    if final_response:
        return final_response
    return ""


def _extract_suggested_questions_from_output_event(event: dict[str, Any]) -> list[str]:
    """노드 종료 이벤트 output에서 추천 질문 목록을 추출한다."""
    data = event.get("data")
    if not isinstance(data, dict):
        return []
    output = data.get("output")
    if not isinstance(output, dict):
        return []
    questions = output.get("suggested_questions")
    if not isinstance(questions, list):
        return []
    return [str(question).strip() for question in questions if str(question).strip()][:3]


def _extract_hitl_artifact(snapshot: Any) -> HitlArtifact | None:
    """LangGraph state snapshot에서 planner HITL interrupt payload를 꺼낸다."""
    interrupts = list(getattr(snapshot, "interrupts", ()) or [])
    if not interrupts:
        return None

    first_interrupt = interrupts[0]
    value = getattr(first_interrupt, "value", None)
    if not isinstance(value, dict):
        return None

    if str(value.get("type", "")).strip() != "plan_approval":
        return None

    request_id = str(value.get("request_id", "")).strip()
    if not request_id:
        return None

    allowed_decisions = value.get("allowed_decisions")
    normalized_allowed_decisions = (
        [str(item).strip() for item in allowed_decisions if str(item).strip()]
        if isinstance(allowed_decisions, list)
        else []
    )
    return HitlArtifact(
        stage=str(value.get("stage", "")).strip() or "planner",
        request_id=request_id,
        question=str(value.get("question", "")).strip() or "아래 분석 계획으로 진행할까요?",
        plan_preview=str(value.get("plan_preview", "")).strip(),
        allowed_decisions=normalized_allowed_decisions or ["approve", "reject"],
        plan_note=value.get("plan_note") if isinstance(value.get("plan_note"), dict) else None,
    )


class LLMService:
    """LangGraph 앱 래퍼: invoke/ainvoke/astream 인터페이스 제공."""

    def __init__(self, llm_config: LLMConfig | AgentLLMConfigs):
        """LLM 설정으로 그래프 앱을 초기화한다."""
        from analytics_agent_worker.agent.graph import build_graph

        if isinstance(llm_config, AgentLLMConfigs):
            self.agent_llm_configs = llm_config
            self.llm_config = llm_config.default_chat
        else:
            self.llm_config = llm_config
            self.agent_llm_configs = AgentLLMConfigs(
                default_chat=llm_config,
                light_chat=llm_config.model_copy(),
                fallback_chat=llm_config.model_copy(),
                optional_chat=llm_config.model_copy(),
            )
        # HITL interrupt/resume를 위해 서비스 단위 메모리 checkpointer를 유지한다.
        self._checkpointer = InMemorySaver()
        # 그래프를 1회 컴파일하여 재사용
        self.app = build_graph(self.agent_llm_configs, checkpointer=self._checkpointer)

    def _build_request_state(
        self,
        messages: Any,
        *,
        user_id: str = DEFAULT_USER_ID,
        thread_id: str = DEFAULT_THREAD_ID,
        department_id: str | None = None,
        skip_history_save: bool = False,
        allow_hitl: bool = True,
    ) -> dict[str, Any]:
        """외부 요청 메시지를 그래프 입력 state로 정규화한다."""
        return _build_graph_input(
            _coerce_request_messages(messages),
            user_id=user_id,
            thread_id=thread_id,
            department_id=department_id,
            skip_history_save=skip_history_save,
            allow_hitl=allow_hitl,
        )

    async def ainvoke(
        self,
        messages,
        *,
        user_id: str = DEFAULT_USER_ID,
        thread_id: str = DEFAULT_THREAD_ID,
        department_id: str | None = None,
        allow_hitl: bool = False,
    ) -> str:
        """비동기 non-stream 호출을 수행하고 마지막 assistant 응답 텍스트를 반환한다."""
        graph_config = _build_graph_config(user_id=user_id, thread_id=thread_id)
        final_state = await self.app.ainvoke(
            self._build_request_state(
                messages,
                user_id=user_id,
                thread_id=thread_id,
                department_id=department_id,
                allow_hitl=allow_hitl,
            ),
            config=graph_config,
        )
        display_response = str(final_state.get("display_response") or "").strip()
        if display_response:
            return display_response
        final_response = str(final_state.get("final_response") or "").strip()
        if final_response:
            return final_response
        last = final_state["messages"][-1]
        return getattr(last, "content", "")

    def invoke(
        self,
        messages,
        *,
        user_id: str = DEFAULT_USER_ID,
        thread_id: str = DEFAULT_THREAD_ID,
        department_id: str | None = None,
        allow_hitl: bool = False,
    ) -> str:
        """비동기 호출을 감싸 동기 방식으로 최종 응답 텍스트를 반환한다."""
        return asyncio.run(
            self.ainvoke(
                messages,
                user_id=user_id,
                thread_id=thread_id,
                department_id=department_id,
                allow_hitl=allow_hitl,
            )
        )

    async def _astream_v2_events(self, graph_request: Any, graph_config: dict[str, Any]) -> AsyncIterator[Any]:
        """Node lifecycle/custom artifact를 전달하고 최종 텍스트는 suggested_questions에서 내보낸다.

        viz/query agent dispatch custom artifacts during node execution. These are buffered here
        rather than yielded immediately for two reasons:
        1. synthesize_reviewer_agent may retry node execution; the buffer is reset on each new node
           attempt so only the final approved run's charts reach the UI.
        2. 최종 사용자 텍스트를 먼저 내보낸 뒤 아티팩트를 flush해 텍스트-산출물 순서를 고정한다.
        """
        artifact_buffer = ArtifactBuffer()
        display_emitted = False

        async for event in self.app.astream_events(graph_request, config=graph_config, version="v2"):
            event_name = event.get("event")
            data = event.get("data")
            if _is_suggested_questions_end_event(event):
                node_event = build_node_lifecycle_event(event)
                if node_event is not None:
                    yield node_event
                display_response = _extract_display_response_from_output_event(event)
                if display_response:
                    suggested_questions = _extract_suggested_questions_from_output_event(event)
                    if suggested_questions:
                        yield SuggestedQuestionsArtifact(questions=suggested_questions)
                    for chunk in _iter_text_value_chunks(display_response):
                        yield chunk
                    display_emitted = True
                # 최종 텍스트를 먼저 내보낸 뒤, 최종 viz run artifact를 전송한다.
                for artifact in artifact_buffer.flush():
                    yield artifact
                artifact_buffer.clear()
                continue

            if _is_history_saver_end_event(event):
                node_event = build_node_lifecycle_event(event)
                if node_event is not None:
                    yield node_event
                if not display_emitted:
                    # Fallback: suggested_questions output이 없는 비정상 케이스만 history_saver output을 사용한다.
                    display_response = _extract_display_response_from_output_event(event)
                    if display_response:
                        suggested_questions = _extract_suggested_questions_from_output_event(event)
                        if suggested_questions:
                            yield SuggestedQuestionsArtifact(questions=suggested_questions)
                        for chunk in _iter_text_value_chunks(display_response):
                            yield chunk
                    for artifact in artifact_buffer.flush():
                        yield artifact
                    artifact_buffer.clear()
                # query artifacts are preserved across query_agent retries and
                # invalidated after history_saver completes.
                artifact_buffer.reset()
                return

            node_event = build_node_lifecycle_event(event)
            if node_event is not None:
                # viz_agent retries should invalidate buffered charts/filters.
                # query_agent retries are intentionally preserved until history_saver completes.
                if event_name == "on_chain_start" and node_event.node == _VIZ_AGENT_NODE_NAME:
                    artifact_buffer.reset()
                yield node_event
                continue

            if not isinstance(data, dict):
                continue

            # Buffer chart artifacts — do not yield immediately. The buffer is reset on each
            # viz_agent retry so stale charts from denied attempts are never forwarded.
            if event_name == "on_custom_event" and event.get("name") in {
                "chartjs_artifact",
                "dashboard_filter_artifact",
                "query_artifact",
            }:
                artifact_buffer.add(str(event.get("name")), data)
                continue

        # history_saver 없이 종료되면 interrupt 가능성을 확인해 HITL payload를 전달한다.
        try:
            snapshot = self.app.get_state(graph_config)
        except Exception:
            snapshot = None
        hitl_artifact = _extract_hitl_artifact(snapshot)
        if hitl_artifact is not None:
            yield hitl_artifact

    async def astream(
        self,
        messages,
        *,
        user_id: str = DEFAULT_USER_ID,
        thread_id: str = DEFAULT_THREAD_ID,
        department_id: str | None = None,
    ) -> AsyncIterator[Any]:
        """비동기 스트리밍 호출을 수행하고 응답 청크를 순차적으로 반환한다.

        우선 v2 이벤트 스트림을 시도하고, 없으면 최종 응답 fallback을 사용한다.
        """
        graph_input = self._build_request_state(
            messages,
            user_id=user_id,
            thread_id=thread_id,
            department_id=department_id,
            allow_hitl=True,
        )
        graph_config = _build_graph_config(user_id=user_id, thread_id=thread_id)
        emitted = False

        try:
            async for chunk in self._astream_v2_events(graph_input, graph_config):
                emitted = True
                yield chunk
            if emitted:
                return
        except Exception:
            # 라이브러리 버전 차이로 v2 이벤트 스트림이 없을 수 있다.
            pass

        # Guardrail처럼 스트림 이벤트 없이 종료되는 경로는 최종 메시지를 1회 내보낸다.
        final_state = await self.app.ainvoke(
            {
                **graph_input,
                "skip_history_save": True,
            },
            config=graph_config,
        )
        display_response = str(final_state.get("display_response") or "").strip()
        if not display_response:
            display_response = str(final_state.get("final_response") or "").strip()
        if display_response:
            suggested_questions = [
                str(question).strip()
                for question in list(final_state.get("suggested_questions") or [])
                if str(question).strip()
            ][:3]
            if suggested_questions:
                yield SuggestedQuestionsArtifact(questions=suggested_questions)
            for chunk in _iter_text_value_chunks(display_response):
                yield chunk
            return

        last_ai = next((message for message in reversed(final_state["messages"]) if _is_full_ai_message(message)), None)
        if last_ai is not None:
            suggested_questions = [
                str(question).strip()
                for question in list(final_state.get("suggested_questions") or [])
                if str(question).strip()
            ][:3]
            if suggested_questions:
                yield SuggestedQuestionsArtifact(questions=suggested_questions)
            for chunk in _iter_text_chunks(last_ai):
                yield chunk

    async def astream_resume(
        self,
        *,
        user_id: str = DEFAULT_USER_ID,
        thread_id: str = DEFAULT_THREAD_ID,
        decision: str,
        request_id: str | None = None,
        edit_instruction: str | None = None,
    ) -> AsyncIterator[Any]:
        """중단된 HITL 실행을 decision payload로 재개하고 결과를 스트리밍한다."""
        graph_config = _build_graph_config(user_id=user_id, thread_id=thread_id)
        resume_payload: dict[str, Any] = {
            "decision": str(decision).strip().lower(),
            "request_id": str(request_id or "").strip() or None,
            "edit_instruction": str(edit_instruction or "").strip(),
        }

        emitted = False
        try:
            async for chunk in self._astream_v2_events(Command(resume=resume_payload), graph_config):
                emitted = True
                yield chunk
            if emitted:
                return
        except Exception:
            pass

        final_state = await self.app.ainvoke(Command(resume=resume_payload), config=graph_config)
        display_response = str(final_state.get("display_response") or "").strip()
        if not display_response:
            display_response = str(final_state.get("final_response") or "").strip()
        if display_response:
            suggested_questions = [
                str(question).strip()
                for question in list(final_state.get("suggested_questions") or [])
                if str(question).strip()
            ][:3]
            if suggested_questions:
                yield SuggestedQuestionsArtifact(questions=suggested_questions)
            for chunk in _iter_text_value_chunks(display_response):
                yield chunk
            return

        last_ai = next((message for message in reversed(final_state["messages"]) if _is_full_ai_message(message)), None)
        if last_ai is not None:
            for chunk in _iter_text_chunks(last_ai):
                yield chunk


@celery_app.task(bind=True, name="analytics_agent_worker.run_agent")
def run_agent_task(
    self,
    messages: list[dict],
    user_id: str = DEFAULT_USER_ID,
    thread_id: str = DEFAULT_THREAD_ID,
    department_id: str | None = None,
) -> str:
    """LLM 에이전트를 Celery 태스크로 동기 실행한다.

    Args:
        self: Celery task instance (bound task).
        messages: OpenAI 스타일 메시지 dict 목록 (JSON 직렬화 가능해야 함).
        user_id:  요청 사용자 ID.
        thread_id: 대화 스레드 ID.
        department_id: 사용자 부서 ID (선택).

    Returns:
        마지막 assistant 응답 텍스트.

    """
    from analytics_agent_worker.agent.graph import build_graph
    from analytics_agent_worker.agent.settings import load_agent_llm_configs

    graph_input = _build_graph_input(
        to_lc_messages(messages),
        user_id=user_id,
        thread_id=thread_id,
        department_id=department_id,
        allow_hitl=False,
    )
    graph_config = _build_graph_config(user_id=user_id, thread_id=thread_id)
    app = build_graph(load_agent_llm_configs())
    final_state = asyncio.run(app.ainvoke(graph_input, config=graph_config))
    display_response = str(final_state.get("display_response") or "").strip()
    if display_response:
        return display_response
    final_response = str(final_state.get("final_response") or "").strip()
    if final_response:
        return final_response
    messages = list(final_state.get("messages") or [])
    if not messages:
        return ""
    return str(getattr(messages[-1], "content", "") or "").strip()


def main() -> None:
    """Celery 워커 프로세스를 현재 모듈 경로 기준으로 실행한다."""
    celery_cfg = get_worker_setting_section("celery")
    loglevel = celery_cfg.get("log_level", "INFO")
    # 워커 프로세스 실행 명령
    cmd = [
        "celery",
        "-A",
        "analytics_agent_worker.agent.worker",
        "worker",
        "--loglevel",
        loglevel,
    ]
    # 종료 코드를 그대로 전달
    raise SystemExit(subprocess.call(cmd))
