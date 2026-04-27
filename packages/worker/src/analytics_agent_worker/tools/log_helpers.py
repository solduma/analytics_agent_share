import json
import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from analytics_agent_worker.agent.settings import should_log_node_responses


def elapsed_ms(started_at: float) -> int:
    """node_start 시점부터 현재까지의 경과 시간을 공통 단위로 계산한다."""
    return int((time.perf_counter() - started_at) * 1000)


def log_node_start(
    *,
    user_id: str,
    department_id: str | None,
    run_id: str,
    thread_id: str,
    node: str,
) -> None:
    """모든 node가 같은 JSONL 계약으로 시작 로그를 남기게 한다."""
    log_agent_event(
        level="DEBUG",
        event="node_start",
        user_id=user_id,
        department_id=department_id,
        run_id=run_id,
        thread_id=thread_id,
        node=node,
        status="running",
        duration_ms=0,
    )


def log_node_end(
    *,
    user_id: str,
    department_id: str | None,
    run_id: str,
    thread_id: str,
    node: str,
    started_at: float,
    **extra: Any,
) -> None:
    """성공 종료 로그에서 duration 계산과 공통 필드를 한곳에서 맞춘다."""
    log_agent_event(
        level="DEBUG",
        event="node_end",
        user_id=user_id,
        department_id=department_id,
        run_id=run_id,
        thread_id=thread_id,
        node=node,
        status="ok",
        duration_ms=elapsed_ms(started_at),
        **extra,
    )


def log_node_error(
    *,
    user_id: str,
    department_id: str | None,
    run_id: str,
    thread_id: str,
    node: str,
    started_at: float,
    error: Exception,
    **extra: Any,
) -> None:
    """예외 로그가 node마다 다른 형식으로 찍히지 않도록 공통화한다."""
    log_agent_event(
        level="ERROR",
        event="error",
        user_id=user_id,
        department_id=department_id,
        run_id=run_id,
        thread_id=thread_id,
        node=node,
        status="error",
        duration_ms=elapsed_ms(started_at),
        error_type=type(error).__name__,
        error=str(error),
        **extra,
    )


def _truncate_for_log(text: str, *, max_chars: int = 4000) -> str:
    """로그 필드 길이를 제한해 JSONL 한 줄이 과도하게 커지지 않게 한다."""
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}... [truncated]"


def _to_loggable_value(value: Any) -> Any:
    """메시지/모델을 포함한 임의 값을 JSON 직렬화 가능한 형태로 변환한다."""
    if isinstance(value, BaseModel):
        return {key: _to_loggable_value(item) for key, item in value.model_dump(mode="python").items()}
    if isinstance(value, BaseMessage):
        return {
            "type": getattr(value, "type", value.__class__.__name__),
            "content": _to_loggable_value(getattr(value, "content", "")),
        }
    if isinstance(value, dict):
        return {str(key): _to_loggable_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_loggable_value(item) for item in value]
    return value


def serialize_agent_response_for_log(response: Any) -> str:
    """LLM 응답을 로그용 문자열로 안정적으로 직렬화한다."""
    if isinstance(response, BaseModel):
        return _truncate_for_log(response.model_dump_json(ensure_ascii=False))
    if isinstance(response, BaseMessage):
        content = getattr(response, "content", "")
        if isinstance(content, str):
            return _truncate_for_log(content)
        return _truncate_for_log(json.dumps(_to_loggable_value(content), ensure_ascii=False))
    if isinstance(response, dict):
        return _truncate_for_log(json.dumps(_to_loggable_value(response), ensure_ascii=False))
    if isinstance(response, (list, tuple)):
        return _truncate_for_log(json.dumps(_to_loggable_value(response), ensure_ascii=False))
    return _truncate_for_log(str(response))


def build_agent_response_log_kwargs(response: Any) -> dict[str, str]:
    """설정이 켜진 경우에만 node_end 로그에 agent_response 필드를 추가한다."""
    if not should_log_node_responses():
        return {}
    return {"agent_response": serialize_agent_response_for_log(response)}
