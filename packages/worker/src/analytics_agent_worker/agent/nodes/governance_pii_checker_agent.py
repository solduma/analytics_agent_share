# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/governance_pii_checker_agent.py
# 목적: 분석 결과의 거버넌스/PII 적합성을 점검하고 최종 반환 메시지를 결정한다.

import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import build_governance_context_messages
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_final_response_text, get_request_context

NODE_NAME = "analysis.governance_pii_checker_agent"


class GovernanceOutput(BaseModel):
    passed: bool
    feedback: str
    safe_user_message: str | None = None


def _build_governance_pass_message(state: GraphState) -> AIMessage | None:
    """거버넌스 검사 통과 시 직전 분석 결과를 최종 응답 메시지로 반환한다."""
    final_response = get_final_response_text(state)
    if final_response:
        return AIMessage(content=final_response)

    for message in reversed(list(state.get("messages") or [])):
        if getattr(message, "type", "") == "ai":
            content = str(getattr(message, "content", "") or "").strip()
            if content:
                return AIMessage(content=content)

    return None


def governance_pii_checker_agent_node(llm_config: LLMConfig):
    """최종 응답 텍스트의 표현 안전성을 점검하고 사용자 반환 메시지를 결정한다."""
    llm = create_chat_llm(llm_config)
    structured_llm = llm.with_structured_output(GovernanceOutput, include_raw=True)
    system_prompt = read_prompt_text("nodes.governance_pii_checker_agent")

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
            input_messages = build_governance_context_messages(state, system_prompt)
            result = await structured_llm.ainvoke(input_messages)
            parsing_error = result.get("parsing_error")
            if parsing_error is not None:
                raise parsing_error
            parsed = result["parsed"]
            raw_result = result["raw"]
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
                **build_agent_response_log_kwargs(parsed),
            )

            response = {
                "governance": {
                    "passed": parsed.passed,
                    "feedback": parsed.feedback,
                },
                "run_total_tokens": run_total_tokens,
            }
            if parsed.passed:
                pass_message = _build_governance_pass_message(state)
                if pass_message is not None:
                    response["messages"] = [pass_message]
                    response["final_response"] = str(pass_message.content).strip()
            else:
                blocked_message = (parsed.safe_user_message or "").strip() or (
                    "요청 내용을 더 안전하고 정중한 표현으로 다시 정리해 드릴게요."
                )
                response["messages"] = [AIMessage(content=blocked_message)]
                response["final_response"] = blocked_message

            return response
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
