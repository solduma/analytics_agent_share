# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/sqldb_agent.py
# 목적: DB 조회/SQL 생성 전용 sqldb agent 노드를 제공한다.

import re
import time
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import (
    build_branch_execution_context_messages,
    build_planner_step_input_messages,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import (
    build_route_artifacts_for_step,
    get_request_context,
    upsert_current_execution_step_output,
)

NODE_NAME = "analysis.sqldb_agent"


def sqldb_agent_node(llm_config: LLMConfig):
    """DB 조회/SQL 관련 결과를 생성하고 상태에 누적하는 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    system_prompt = read_prompt_text("nodes.sqldb_agent")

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
            input_messages = build_planner_step_input_messages(state, system_prompt)
            input_messages.extend(build_branch_execution_context_messages(state))
            result = await llm.ainvoke(input_messages)
            prompt_tokens, completion_tokens, total_tokens = extract_usage(result)
            run_total_tokens += total_tokens
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            content = str(getattr(result, "content", ""))
            sqldb_artifacts: list[dict[str, Any]] = []

            for match in re.finditer(r"```(?P<lang>[^\n`]*)\n(?P<code>[\s\S]*?)```", content):
                sql_content = str(match.group("code") or "").strip()
                if not sql_content:
                    continue
                language = str(match.group("lang") or "").strip().lower() or "sql"
                sqldb_artifacts.append(
                    {
                        "type": "sql",
                        "language": language,
                        "content": sql_content,
                    }
                )

            table_lines: list[str] = []

            def _flush_table_lines() -> None:
                if len(table_lines) >= 2:
                    sqldb_artifacts.append({"type": "table", "markdown": "\n".join(table_lines).strip()})
                table_lines.clear()

            for line in content.splitlines():
                if "|" not in line.strip():
                    _flush_table_lines()
                    continue
                table_lines.append(line)
            _flush_table_lines()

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
                **build_agent_response_log_kwargs(result),
            )

            return {
                "execution": {
                    "latest_step_index": int((state.get("planner") or {}).get("current_step_index", -1)),
                    "step_outputs": upsert_current_execution_step_output(
                        state,
                        text_output=content,
                        artifacts=build_route_artifacts_for_step(
                            route="sqldb_agent",
                            sqldb_artifacts=sqldb_artifacts,
                        ),
                    ),
                },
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
