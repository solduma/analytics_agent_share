"""Suggested follow-up question generation helpers."""

import inspect
import json
from contextlib import suppress
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import HumanMessage, SystemMessage

from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage

FALLBACK_SUGGESTED_QUESTIONS = [
    "이 결과를 한 줄로 요약해줘",
    "다음으로 확인하면 좋은 항목을 추천해줘",
    "핵심 내용을 표로 정리해줘",
]
JSON_RESPONSE_INSTRUCTION = (
    "Return a valid json object with a single key named 'questions'. "
    "The value must be an array of exactly three short Korean follow-up questions."
)
SUGGESTED_QUESTIONS_FAST_PATH_INSTRUCTION = (
    "Use only the user's final assistant response below as context. Do not infer extra background or add explanations."
)
SUGGESTED_QUESTIONS_REQUEST_TIMEOUT_S = 3


def _normalize_question_text(question: Any) -> str:
    if isinstance(question, dict):
        for key in ("text", "question", "content", "label", "value"):
            value = question.get(key)
            if value is None:
                continue
            text = str(value).strip()
            if text:
                return " ".join(text.split())
        return ""

    for attr in ("text", "question", "content", "label", "value"):
        value = getattr(question, attr, None)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return " ".join(text.split())

    text = str(question or "").strip()
    if not text:
        return ""
    return " ".join(text.split())


def _extract_result_value(result: Any, key: str, default: Any = None) -> Any:
    if isinstance(result, dict):
        return result.get(key, default)

    return getattr(result, key, default)


def _extract_questions_from_response_text(content: str) -> list[Any]:
    text = str(content or "").strip()
    if not text:
        return []

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return [line.strip("- ").strip() for line in text.splitlines() if line.strip()]

    if isinstance(payload, dict):
        questions = payload.get("questions")
        if isinstance(questions, list):
            return questions
        return []

    if isinstance(payload, list):
        return payload

    return []


def normalize_suggested_questions(questions: list[Any] | None) -> list[str]:
    """Deduplicate and cap suggested questions to three short items."""
    normalized: list[str] = []
    seen: set[str] = set()
    for question in questions or []:
        text = _normalize_question_text(question)
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(text)
        if len(normalized) == 3:
            return normalized

    for fallback in FALLBACK_SUGGESTED_QUESTIONS:
        if len(normalized) == 3:
            break
        key = fallback.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(fallback)
    return normalized[:3]


def create_suggested_questions_tool(llm_config: LLMConfig):
    """Create an async helper that returns suggested questions plus token usage metadata."""
    node_system_prompt = read_prompt_text(
        "nodes.suggested_questions",
        default_rel_path="prompts/nodes/suggested_questions_system.md",
    )
    active_llm = create_chat_llm(
        llm_config.model_copy(
            update={
                "streaming": False,
                "request_timeout": min(int(llm_config.request_timeout or 30), SUGGESTED_QUESTIONS_REQUEST_TIMEOUT_S),
            }
        )
    )

    async def generate_suggested_questions(
        final_response: str,
    ) -> dict[str, Any]:
        """Generate three short follow-up questions for the current conversation."""
        fallback_questions = normalize_suggested_questions([])
        if not node_system_prompt.strip():
            return {
                "questions": fallback_questions,
                "model": llm_config.model,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            }

        input_messages = [
            SystemMessage(
                content=(
                    f"{node_system_prompt.rstrip()}\n\n"
                    f"{JSON_RESPONSE_INSTRUCTION}\n"
                    f"{SUGGESTED_QUESTIONS_FAST_PATH_INSTRUCTION}"
                )
            ),
            HumanMessage(content=str(final_response or "-").strip() or "-"),
        ]
        log_agent_event(
            level="DEBUG",
            event="suggested_questions_llm_invoke_start",
            user_id="unknown",
            department_id=None,
            run_id="unknown",
            thread_id="unknown",
            node="analysis.history_saver",
            status="running",
            duration_ms=0,
            model=llm_config.model,
        )
        result = await active_llm.ainvoke(input_messages)
        prompt_tokens, completion_tokens, total_tokens = extract_usage(result)
        questions = _extract_questions_from_response_text(getattr(result, "content", ""))
        log_agent_event(
            level="DEBUG",
            event="suggested_questions_llm_invoke_end",
            user_id="unknown",
            department_id=None,
            run_id="unknown",
            thread_id="unknown",
            node="analysis.history_saver",
            status="ok",
            duration_ms=0,
            suggested_questions_count=len(list(questions or [])),
            model=llm_config.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )
        return {
            "questions": normalize_suggested_questions(questions),
            "model": llm_config.model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
        }

    return generate_suggested_questions


async def invoke_suggested_questions_tool(tool, *, final_response: str, model: str) -> dict[str, Any]:
    """Run the suggested-question tool and always return a normalized payload."""
    fallback_payload = {
        "questions": normalize_suggested_questions([]),
        "model": model,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }

    final_response_text = str(final_response or "").strip()
    tool_call = tool.__call__ if callable(tool) else None
    tool_ainvoke = getattr(tool, "ainvoke", None)
    tool_invoke = getattr(tool, "invoke", None)

    def _select_invocation_args(invoker: Any, *, prefer_keyword: bool) -> tuple[tuple[Any, ...], dict[str, Any]]:
        keyword_shape = ((), {"final_response": final_response_text})
        payload_shape = (({"final_response": final_response_text},), {})
        candidate_shapes = [keyword_shape, payload_shape] if prefer_keyword else [payload_shape, keyword_shape]

        try:
            signature = inspect.signature(invoker)
        except Exception:
            return candidate_shapes[0]

        for args, kwargs in candidate_shapes:
            try:
                signature.bind_partial(*args, **kwargs)
                return args, kwargs
            except TypeError:
                continue

        raise TypeError(
            "No compatible invocation signature for suggested questions tool: "
            f"invoker_type={type(invoker).__name__}, signature={signature!s}, "
            "supported_shapes=[keyword(final_response), positional({'final_response': ...})]"
        )

    try:
        if callable(tool_call):
            args, kwargs = _select_invocation_args(tool_call, prefer_keyword=True)
            result = tool_call(*args, **kwargs)
        elif callable(tool_ainvoke):
            args, kwargs = _select_invocation_args(tool_ainvoke, prefer_keyword=False)
            result = tool_ainvoke(*args, **kwargs)
        elif callable(tool_invoke):
            args, kwargs = _select_invocation_args(tool_invoke, prefer_keyword=False)
            result = tool_invoke(*args, **kwargs)
        else:
            with suppress(Exception):
                log_agent_event(
                    level="WARNING",
                    event="suggested_questions_tool_not_callable",
                    user_id="unknown",
                    department_id=None,
                    run_id="unknown",
                    thread_id="unknown",
                    node="analysis.history_saver",
                    status="error",
                    duration_ms=0,
                    tool_type=type(tool).__name__,
                )
            return fallback_payload

        if inspect.isawaitable(result):
            result = await result
    except Exception as e:
        with suppress(Exception):
            log_agent_event(
                level="ERROR",
                event="suggested_questions_tool_invoke_error",
                user_id="unknown",
                department_id=None,
                run_id="unknown",
                thread_id="unknown",
                node="analysis.history_saver",
                status="error",
                duration_ms=0,
                model=model,
                error_type=type(e).__name__,
                error=str(e),
            )
        return fallback_payload

    questions = _extract_result_value(result, "questions")
    if not questions:
        questions = _extract_questions_from_response_text(str(_extract_result_value(result, "content", "")))

    return {
        "questions": normalize_suggested_questions(questions),
        "model": str(_extract_result_value(result, "model") or model),
        "prompt_tokens": int(_extract_result_value(result, "prompt_tokens") or 0),
        "completion_tokens": int(_extract_result_value(result, "completion_tokens") or 0),
        "total_tokens": int(_extract_result_value(result, "total_tokens") or 0),
    }
