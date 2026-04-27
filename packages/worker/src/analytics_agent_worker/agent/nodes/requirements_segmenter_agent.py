import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import build_current_turn_messages
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_request_context

NODE_NAME = "analysis.requirements_segmenter_agent"


class RequirementSegmentOutputItem(BaseModel):
    text: str
    negatives: list[str] = Field(default_factory=list)
    resolved_from_history: bool = False
    reference_target: str = "none"
    reference_summary: str = ""
    reference_message_indexes: list[int] = Field(default_factory=list)


class RequirementSegmentOutput(BaseModel):
    segments: list[RequirementSegmentOutputItem] = Field(default_factory=list)


def _build_history_reference(messages: list[BaseMessage], max_messages: int = 6) -> tuple[str, dict[int, int]]:
    """후속 요청 복원용 recent history와 표시 인덱스 -> 실제 인덱스 매핑을 만든다."""
    recent_start_index = max(len(messages) - max_messages, 0)
    recent_messages = messages[recent_start_index:]
    lines: list[str] = []
    display_index_map: dict[int, int] = {}

    for display_index, (actual_index, message) in enumerate(
        zip(range(recent_start_index, len(messages)), recent_messages, strict=False),
        start=1,
    ):
        content = getattr(message, "content", None)
        if not isinstance(content, str) or not content.strip():
            continue

        role = "user" if getattr(message, "type", "") == "human" else "assistant"
        display_index_map[display_index] = actual_index
        lines.append(f"- [{display_index}] {role}: {content.strip()}")

    return "\n".join(lines), display_index_map


def _normalize_reference_target(raw_target: str) -> str:
    normalized = str(raw_target or "").strip().lower()
    if normalized in {"assistant", "assistant_response"}:
        return "assistant_response"
    if normalized in {"user", "user_request"}:
        return "user_request"
    return "none"


def _find_latest_history_index(messages: list[BaseMessage], *, role_type: str) -> int | None:
    for index in range(len(messages) - 1, -1, -1):
        if getattr(messages[index], "type", "") == role_type:
            return index
    return None


def _normalize_reference_message_indexes(
    *,
    requested_indexes: list[int],
    display_index_map: dict[int, int],
    history_messages: list[BaseMessage],
    reference_target: str,
) -> list[int]:
    normalized_indexes: list[int] = []
    seen_indexes: set[int] = set()
    for requested_index in requested_indexes:
        actual_index = display_index_map.get(int(requested_index))
        if actual_index is None or actual_index in seen_indexes:
            continue
        seen_indexes.add(actual_index)
        normalized_indexes.append(actual_index)

    if normalized_indexes:
        return normalized_indexes

    fallback_role = "ai" if reference_target == "assistant_response" else "human"
    if reference_target in {"assistant_response", "user_request"}:
        fallback_index = _find_latest_history_index(history_messages, role_type=fallback_role)
        if fallback_index is not None:
            return [fallback_index]
    return []


def _normalize_segment_output(
    segment: RequirementSegmentOutputItem,
    *,
    display_index_map: dict[int, int],
    history_messages: list[BaseMessage],
) -> dict[str, Any]:
    reference_target = _normalize_reference_target(segment.reference_target)
    resolved_from_history = bool(segment.resolved_from_history)
    reference_message_indexes = _normalize_reference_message_indexes(
        requested_indexes=segment.reference_message_indexes,
        display_index_map=display_index_map,
        history_messages=history_messages,
        reference_target=reference_target,
    )

    if reference_target == "none":
        resolved_from_history = False
        reference_summary = ""
        reference_message_indexes = []
    else:
        resolved_from_history = resolved_from_history or bool(reference_message_indexes)
        reference_summary = str(segment.reference_summary).strip()

    return {
        "text": segment.text,
        "negatives": list(segment.negatives),
        "resolved_from_history": resolved_from_history,
        "reference_target": reference_target,
        "reference_summary": reference_summary if reference_target != "none" else "",
        "reference_message_indexes": reference_message_indexes,
    }


def _build_segmenter_messages(state: GraphState, system_prompt: str) -> list[SystemMessage | HumanMessage]:
    """프롬프트 계약에 맞춰 현재 요청과 선택적 참조 대화를 함께 구성한다."""
    current_messages = build_current_turn_messages(state)
    history_messages = list(state.get("history_messages") or [])
    current_content = ""
    if current_messages:
        current_content = str(getattr(current_messages[-1], "content", "")).strip()

    history_reference, _ = _build_history_reference(history_messages)
    payload_lines = [f'Current request:\n"{current_content}"']
    if history_reference:
        payload_lines.extend(
            [
                "",
                "Reference conversation:",
                history_reference,
            ]
        )

    return [
        SystemMessage(content=system_prompt),
        HumanMessage(content="\n".join(payload_lines)),
    ]


def requirements_segmenter_agent_node(llm_config: LLMConfig):
    """현재 요청을 실행 가능한 세그먼트 목록으로 정리하는 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    structured_llm = llm.with_structured_output(
        RequirementSegmentOutput,
        include_raw=True,
    )

    node_system_prompt = read_prompt_text("nodes.requirements_segmenter_agent")

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id, run_total_tokens = get_request_context(state)
        started_at = time.perf_counter()

        log_agent_event(
            level="DEBUG",
            event="node_start",
            user_id=user_id,
            department_id=department_id,
            run_id=run_id,
            thread_id=thread_id,
            node=NODE_NAME,
            status="running",
            duration_ms=0,
        )

        try:
            history_messages = list(state.get("history_messages") or [])
            _, display_index_map = _build_history_reference(history_messages)
            input_messages = _build_segmenter_messages(state, node_system_prompt)
            result = await structured_llm.ainvoke(input_messages)

            parsed_result = result["parsed"]
            raw_result = result["raw"]
            parsing_error = result.get("parsing_error")
            if parsing_error is not None:
                raise parsing_error

            prompt_tokens, completion_tokens, total_tokens = extract_usage(raw_result)
            run_total_tokens += total_tokens
            duration_ms = int((time.perf_counter() - started_at) * 1000)

            log_agent_event(
                level="DEBUG",
                event="node_end",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="ok",
                duration_ms=duration_ms,
                model=llm_config.model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                run_total_tokens=run_total_tokens,
                **build_agent_response_log_kwargs(parsed_result),
            )

            return {
                "requirement_segments": [
                    _normalize_segment_output(
                        segment,
                        display_index_map=display_index_map,
                        history_messages=history_messages,
                    )
                    for segment in parsed_result.segments
                ],
                "run_total_tokens": run_total_tokens,
            }

        except Exception as e:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            log_agent_event(
                level="ERROR",
                event="error",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status="error",
                duration_ms=duration_ms,
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    return node
