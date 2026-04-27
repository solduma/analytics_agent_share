# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/query_agent.py
# 목적: query_agent 노드에서 RAG 우선 조회 후 필요 시 LLM으로 SQL 초안을 생성한다.

from __future__ import annotations

import json
import time
from contextlib import suppress
from typing import Any

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from langchain_core.callbacks import adispatch_custom_event
from langchain_core.messages import HumanMessage

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import (
    build_branch_execution_context_messages,
    build_planner_step_input_messages,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.rag_tool import retrieve_related_raw_sql_with_scores
from analytics_agent_worker.tools.state_accessors import (
    build_route_artifacts_for_step,
    get_request_context,
    upsert_current_execution_step_output,
)

NODE_NAME = "analysis.query_agent"


def _normalize_string_list(values: Any) -> list[str]:
    """문자열 목록 입력을 정규화하고 중복을 제거한다."""
    if not isinstance(values, list):
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        normalized.append(text)
        seen.add(text)
    return normalized


def _build_query_tool_defaults(state: GraphState) -> dict[str, Any]:
    """semantic_extraction에서 query RAG 기본 인자를 추출한다."""
    raw = str(state.get("semantic_extraction") or "").strip()
    if not raw:
        return {}

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}

    if not isinstance(parsed, dict):
        return {}
    if str(parsed.get("branch") or "").strip() != "query_agent":
        return {}

    defaults: dict[str, Any] = {}
    query_text = str(parsed.get("query_text") or "").strip()
    if query_text:
        defaults["query_text"] = query_text

    from_tables = _normalize_string_list(parsed.get("from_tables"))
    if from_tables:
        defaults["from_tables"] = from_tables

    select_columns = _normalize_string_list(parsed.get("select_columns"))
    if select_columns:
        defaults["select_columns"] = select_columns

    top_k_value = parsed.get("top_k")
    if isinstance(top_k_value, int | float):
        defaults["k"] = max(1, int(top_k_value))

    return defaults


def _build_query_summary_line(
    *,
    query_text: str,
    from_tables: list[str],
    select_columns: list[str],
    filter_applied: bool,
    fallback_used: bool,
) -> str:
    """UI/저장소에서 공통으로 쓸 query summary_line 문자열을 만든다."""
    meta_parts: list[str] = []
    if filter_applied and not fallback_used:
        if from_tables:
            meta_parts.append(f"테이블 필터: {', '.join(from_tables)}")
        if select_columns:
            meta_parts.append(f"컬럼 필터: {', '.join(select_columns)}")

    summary_line = f"> 검색한 문구: {query_text or '(없음)'}"
    if meta_parts:
        summary_line = f"{summary_line} ({', '.join(meta_parts)})"
    return summary_line


def _build_query_section_markdown(query_items: list[dict[str, Any]]) -> str:
    """UI가 그대로 붙일 query 섹션 마크다운 문자열을 만든다."""
    if not query_items:
        return ""

    summary_line = str(query_items[0].get("query_summary_line") or "").strip()
    lines: list[str] = [summary_line] if summary_line else []
    lines.extend(["", "참고 SQL 쿼리:"])

    for index, item in enumerate(query_items, start=1):
        query_header = str(item.get("query_header") or f"source=rag | index={index}").strip()
        query_sql_markdown = str(item.get("query_sql_markdown") or "").strip()
        if not query_sql_markdown:
            continue
        lines.append(f"{index}. {query_header}")
        lines.append(query_sql_markdown)

    return "\n".join(lines).strip()


def query_agent_node(llm_config: LLMConfig):
    """query_agent 결과를 생성하고 상태에 누적하는 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    system_prompt = read_prompt_text("nodes.query_agent")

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
            query_tool_defaults = _build_query_tool_defaults(state)
            query_text = str(query_tool_defaults.get("query_text") or "").strip()
            from_tables = _normalize_string_list(query_tool_defaults.get("from_tables"))
            select_columns = _normalize_string_list(query_tool_defaults.get("select_columns"))
            top_k = max(1, int(query_tool_defaults.get("k") or 3))

            rag_items, fallback_used = retrieve_related_raw_sql_with_scores(
                query_text=query_text,
                k=top_k,
                from_tables=from_tables,
                select_columns=select_columns,
            )

            input_messages = build_planner_step_input_messages(state, system_prompt)
            input_messages.extend(build_branch_execution_context_messages(state))

            query_artifacts: list[dict[str, Any]] = []
            if rag_items:
                filter_applied = bool(from_tables or select_columns)
                query_summary_line = _build_query_summary_line(
                    query_text=query_text,
                    from_tables=from_tables,
                    select_columns=select_columns,
                    filter_applied=filter_applied,
                    fallback_used=bool(fallback_used),
                )
                for item in rag_items:
                    query_sql = str(item.get("content") or "").strip()
                    if not query_sql:
                        continue
                    similarity_score = float(item.get("similarity_score") or 0.0)
                    rank = int(item.get("rank") or (len(query_artifacts) + 1))
                    query_header = f"source=rag | rank={rank} | score={similarity_score:.4f}"

                    artifact = {
                        "source": "rag",
                        "language": "sql",
                        "query_sql": query_sql,
                        "similarity_score": similarity_score,
                        "rank": rank,
                        "query_header": query_header,
                        "query_sql_markdown": f"```sql\n{query_sql}\n```",
                        "query_summary_line": query_summary_line,
                        "query_text": query_text,
                        "from_tables": from_tables,
                        "select_columns": select_columns,
                        "k": top_k,
                        "fallback_used": bool(fallback_used),
                        "filter_applied": filter_applied,
                    }
                    query_artifacts.append(artifact)
                    with suppress(Exception):
                        # 테스트/로컬 단독 실행에서는 callback manager가 없을 수 있다.
                        await adispatch_custom_event("query_artifact", artifact)

                query_section_markdown = _build_query_section_markdown(query_artifacts)
                if query_section_markdown:
                    for artifact in query_artifacts:
                        artifact["query_section_markdown"] = query_section_markdown

                rag_payload = {
                    "query_text": query_text,
                    "from_tables": from_tables,
                    "select_columns": select_columns,
                    "k": top_k,
                    "fallback_used": fallback_used,
                    "query_summary_line": query_summary_line,
                    "query_section_markdown": query_section_markdown,
                    "hit_count": len(query_artifacts),
                    "hits": query_artifacts,
                }
                input_messages.append(
                    HumanMessage(
                        content=(
                            "아래는 query_agent의 RAG 검색 결과입니다.\n"
                            "- SQL 원문은 artifacts.query에 있으니 본문에는 반복 출력하지 마세요.\n"
                            "- 첫 줄은 반드시 '응답 근거: RAG reference SQL'로 시작하세요.\n"
                            "- 검색 기준(from_tables/select_columns), hit 개수, fallback 여부를 간결하게 설명하세요.\n\n"
                            f"{json.dumps(rag_payload, ensure_ascii=False)}"
                        )
                    )
                )
            else:
                input_messages.append(
                    HumanMessage(
                        content=(
                            "RAG reference SQL 검색 결과가 없습니다.\n"
                            "응답 첫 줄에 반드시 '응답 근거: 모델 생성 SQL'을 넣고,\n"
                            "실행 가능한 SQL 코드블록을 작성하세요."
                        )
                    )
                )

            result = await llm.ainvoke(input_messages)
            prompt_tokens, completion_tokens, total_tokens = extract_usage(result)
            run_total_tokens += total_tokens

            content = str(getattr(result, "content", "")).strip()
            if not content and query_artifacts:
                content = f"응답 근거: RAG reference SQL\nRAG에서 SQL 레퍼런스 {len(query_artifacts)}건을 찾았습니다. "
            if not content:
                content = "응답 근거: 모델 생성 SQL\n요청 기준으로 SQL 초안을 생성했습니다."

            artifacts = build_route_artifacts_for_step(route="query_agent", query_artifacts=query_artifacts)
            duration_ms = int((time.perf_counter() - started_at) * 1000)

            log_payload = {
                "mode": "rag_reference" if rag_items else "model_generation",
                "rag_hit_count": len(query_artifacts) if rag_items else 0,
                "fallback_used": bool(fallback_used) if rag_items else False,
                "query_text": query_text,
            }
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
                **build_agent_response_log_kwargs(
                    {
                        "response": content,
                        "log": log_payload,
                    }
                ),
            )

            return {
                "execution": {
                    "latest_step_index": int((state.get("planner") or {}).get("current_step_index", -1)),
                    "step_outputs": upsert_current_execution_step_output(
                        state,
                        text_output=content,
                        artifacts=artifacts,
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
