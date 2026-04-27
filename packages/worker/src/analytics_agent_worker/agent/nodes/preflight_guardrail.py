# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/preflight_guardrail.py
# 목적: 최신 사용자 입력의 개인정보를 감지하고 안전한 히스토리 표현으로 치환한다.

import re
import time
from dataclasses import dataclass
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from langchain_core.messages import AIMessage, BaseMessage

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs

NODE_NAME = "analysis.preflight_guardrail"


PII_LABELS = {
    "resident_registration_number": "주민등록번호",
    "foreigner_registration_number": "외국인등록번호",
    "drivers_license_number": "운전면허번호",
    "passport_number": "여권번호",
    "vin": "차대번호",
    "vehicle_plate": "차량번호",
    "credit_card_number": "신용카드번호",
    "mobile_phone_number": "휴대전화번호",
    "landline_phone_number": "유선전화번호",
    "email_address": "이메일 주소",
}

# 차단된 사용자 입력은 원문을 저장하지 않고 이 일반화된 문구로 대체한다.
HISTORY_REDACTED_USER_MESSAGE = "개인정보 포함된 문의"


@dataclass(frozen=True)
class PIIPattern:
    """탐지할 개인정보 유형 이름과 정규식을 묶는다."""

    name: str
    regex: re.Pattern[str]


# 탐지 대상만 정의하고, 흐름 제어는 아래 노드에서 처리한다.
PATTERNS: tuple[PIIPattern, ...] = (
    PIIPattern("resident_registration_number", re.compile(r"(?<!\d)\d{6}[- ]?[1-4]\d{6}(?!\d)")),
    PIIPattern("foreigner_registration_number", re.compile(r"(?<!\d)\d{6}[- ]?[5-8]\d{6}(?!\d)")),
    PIIPattern("drivers_license_number", re.compile(r"(?<!\d)\d{2}-\d{2}-\d{6}-\d{2}(?!\d)")),
    PIIPattern("passport_number", re.compile(r"(?<![A-Z0-9])[A-Z]{1,2}\d{7,8}(?![A-Z0-9])")),
    PIIPattern("vin", re.compile(r"(?<![A-HJ-NPR-Z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-HJ-NPR-Z0-9])")),
    PIIPattern("vehicle_plate", re.compile(r"(?<!\w)(?:[가-힣]{2}\s?)?\d{2,3}[가-힣]\s?\d{4}(?!\w)")),
    PIIPattern("credit_card_number", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")),
    PIIPattern("mobile_phone_number", re.compile(r"(?<!\d)01[016789][ -]?\d{2,4}[ -]?\d{3,4}(?!\d)")),
    PIIPattern(
        "landline_phone_number",
        re.compile(r"(?<!\d)(?:02|0[3-6][1-5]|070|050[2-8])[ -]?\d{3,4}[ -]?\d{4}(?!\d)"),
    ),
    PIIPattern(
        "email_address",
        re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![\w.-])"),
    ),
)


def _mask_keep_edges(value: str, left: int, right: int) -> str:
    """문자열 양 끝 일부만 남기고 중간을 마스킹한다."""
    if len(value) <= left + right:
        return "*" * len(value)
    masked_len = len(value) - left - right
    return f"{value[:left]}{'*' * masked_len}{value[-right:]}"


def _mask_digits(value: str, left_digits: int, right_digits: int) -> str:
    """숫자만 기준으로 앞/뒤 일부를 남기고 형식은 유지한 채 마스킹한다."""
    total_digits = sum(char.isdigit() for char in value)
    if total_digits == 0:
        return _mask_keep_edges(value, 1, 1)

    keep_until = left_digits
    keep_from = max(total_digits - right_digits, left_digits)
    current_digit = 0
    masked: list[str] = []

    for char in value:
        if not char.isdigit():
            masked.append(char)
            continue

        current_digit += 1
        if current_digit <= keep_until or current_digit > keep_from:
            masked.append(char)
        else:
            masked.append("*")

    return "".join(masked)


def _mask_email(value: str) -> str:
    """이메일은 로컬 파트와 도메인을 각각 축약 마스킹한다."""
    local, _, domain = value.partition("@")
    if not local or not domain:
        return _mask_keep_edges(value, 1, 1)

    masked_local = _mask_keep_edges(local, 1, 0)
    domain_name, dot, suffix = domain.rpartition(".")
    if not dot:
        return f"{masked_local}@{_mask_keep_edges(domain, 1, 0)}"

    return f"{masked_local}@{_mask_keep_edges(domain_name, 1, 0)}.{suffix}"


def _mask_value(name: str, value: str) -> str:
    """개인정보 유형별로 최소한의 식별 단서만 남기는 마스킹 문자열을 만든다."""
    if name in {"mobile_phone_number", "landline_phone_number"}:
        return _mask_digits(value, left_digits=3, right_digits=2)
    if name in {
        "resident_registration_number",
        "foreigner_registration_number",
        "drivers_license_number",
        "credit_card_number",
    }:
        return _mask_digits(value, left_digits=2, right_digits=2)
    if name == "email_address":
        return _mask_email(value)
    if name in {"passport_number", "vin"}:
        return _mask_keep_edges(value, 2, 2)
    if name == "vehicle_plate":
        return _mask_keep_edges(value, 0, 2)
    return _mask_keep_edges(value, 1, 1)


def detect_pii(text: str) -> list[dict[str, str]]:
    """입력 문자열에서 정책상 차단할 개인정보 후보를 중복 없이 수집한다."""
    detections: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for pattern in PATTERNS:
        for match in pattern.regex.finditer(text):
            value = match.group(0)
            # 같은 유형/값 조합이 여러 번 잡혀도 응답에는 한 번만 반영한다.
            dedupe_key = (pattern.name, value)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            detections.append(
                {
                    "type": pattern.name,
                    "label": PII_LABELS.get(pattern.name, pattern.name),
                    "value": value,
                    "masked_value": _mask_value(pattern.name, value),
                }
            )

    return detections


def _build_block_message(detections: list[dict[str, str]]) -> AIMessage:
    """개인정보 원문은 노출하지 않고 탐지된 유형만 안내하는 차단 응답을 만든다."""
    masked_items = ", ".join(sorted({f"{detection['label']}({detection['masked_value']})" for detection in detections}))
    return AIMessage(
        content=(
            "개인정보가 포함된 요청은 처리할 수 없습니다.\n"
            f"탐지된 개인정보: {masked_items}\n"
            "개인정보를 제거하거나 비식별화한 뒤 다시 요청해 주세요."
        )
    )


def sanitize_user_message_for_history(text: str) -> tuple[str, list[dict[str, str]]]:
    """히스토리/메모리에는 개인정보 원문 대신 일반화 문구만 남긴다."""
    detections = detect_pii(text)
    if not detections:
        return text, []
    return HISTORY_REDACTED_USER_MESSAGE, detections


def _get_request_context(state: GraphState) -> tuple[str, str | None, str, str]:
    """로그에 필요한 공통 요청 식별자를 정규화한다."""
    return (
        str(state.get("user_id", "unknown")),
        state.get("department_id"),
        str(state.get("run_id", "unknown")),
        str(state.get("thread_id", "unknown")),
    )


def _find_latest_human_message(messages: list[BaseMessage]) -> BaseMessage | None:
    """현재 턴 검사 대상이 되는 마지막 human message를 찾는다."""
    for message in reversed(messages):
        # 마지막 human message 하나만 검사해야 현재 사용자 입력에만 가드레일을 적용할 수 있다.
        if getattr(message, "type", "") == "human" and isinstance(getattr(message, "content", None), str):
            return message
    return None


def _build_guardrail_result(
    *,
    latest_human: BaseMessage | None,
    detections: list[dict[str, str]] | None = None,
    sanitized_content: str | None = None,
) -> dict[str, Any]:
    """PII 탐지 결과에 따라 proceed/interrupt 상태를 공통 스키마로 조립한다."""
    detections = detections or []
    interrupted = bool(detections)

    sanitized_message = latest_human
    if interrupted and latest_human is not None and sanitized_content is not None:
        # history 저장/LLM 입력용 current 메시지는 원문 대신 placeholder로 치환한다.
        sanitized_message = latest_human.model_copy(update={"content": sanitized_content})

    result = {
        "sanitized_messages": [sanitized_message] if sanitized_message is not None else [],
        "guardrail_action": "interrupt" if interrupted else "proceed",
    }

    if interrupted:
        blocked_message = _build_block_message(detections)
        # 현재 턴 런타임 메시지에는 차단 응답만 추가한다.
        result["messages"] = [blocked_message]
        result["final_response"] = str(blocked_message.content)

    return result


def preflight_guardrail_node():
    """현재 사용자 입력의 PII를 검사하고, 이후 그래프가 사용할 안전한 상태를 만든다.

    흐름은 아래 4단계로 유지한다.
    1. 요청 식별자와 시작 로그를 남긴다.
    2. 마지막 human message 하나만 검사 대상으로 찾는다.
    3. PII 존재 여부에 따라 proceed/interrupt 결과를 조립한다.
    4. 종료 로그를 남기고 결과를 반환한다.
    """

    async def node(state: GraphState) -> dict[str, Any]:
        user_id, department_id, run_id, thread_id = _get_request_context(state)
        started_at = time.perf_counter()

        log_agent_event(
            level="INFO",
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
            # 1) 현재 턴 메시지만 검사해 guardrail 결과를 current scope에만 반영한다.
            messages = list(state["messages"])
            latest_human = _find_latest_human_message(messages)

            status = "ok"
            if latest_human is None:
                # 2-a) 검사할 최신 사용자 입력이 없으면 원래 흐름을 그대로 통과시킨다.
                result = _build_guardrail_result(latest_human=latest_human)
            else:
                # 2-b) 최신 사용자 입력 하나만 sanitize 대상으로 삼는다.
                sanitized_content, detections = sanitize_user_message_for_history(str(latest_human.content))
                if detections:
                    # 3-a) PII가 있으면 사용자에게는 차단 메시지를 보여주고,
                    # 이후 그래프에는 redacted state만 넘긴다.
                    result = _build_guardrail_result(
                        latest_human=latest_human,
                        detections=detections,
                        sanitized_content=sanitized_content,
                    )
                    status = "interrupt"
                else:
                    # 3-b) 탐지 결과가 없으면 원래 메시지 흐름을 그대로 다음 노드로 넘긴다.
                    result = _build_guardrail_result(latest_human=latest_human)

            duration_ms = int((time.perf_counter() - started_at) * 1000)
            log_agent_event(
                level="INFO",
                event="node_end",
                user_id=user_id,
                department_id=department_id,
                run_id=run_id,
                thread_id=thread_id,
                node=NODE_NAME,
                status=status,
                duration_ms=duration_ms,
                **build_agent_response_log_kwargs(result),
            )
            return result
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
