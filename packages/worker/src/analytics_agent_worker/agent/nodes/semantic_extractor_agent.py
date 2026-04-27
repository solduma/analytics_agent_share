# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/semantic_extractor_agent.py
# 목적: semantic extractor agent 노드를 독립 모듈로 제공한다.

import json
import time
from typing import Any, Literal

from analytics_agent_core.agent_logger import log_agent_event
from analytics_agent_core.state import LLMConfig
from pydantic import BaseModel

from analytics_agent_worker.agent.graph_state import GraphState
from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.context_builders import (
    build_input_messages,
    build_planner_step_context_messages,
    build_requirement_segment_context_messages,
)
from analytics_agent_worker.tools.llm_factory import create_chat_llm, extract_usage
from analytics_agent_worker.tools.log_helpers import build_agent_response_log_kwargs
from analytics_agent_worker.tools.state_accessors import get_request_context, get_routing_state

NODE_NAME = "analysis.semantic_extractor_agent"


class SqldbSemanticExtractionOutput(BaseModel):
    branch: Literal["sqldb_agent"]
    datasource_type: Literal["jdbc", "bdp", "unknown"]
    target_entities: list[str]
    metrics: list[str]
    filters: list[str]
    time_range: str | None
    sql_input_summary: str


class QuerySemanticExtractionOutput(BaseModel):
    branch: Literal["query_agent"]
    backend_type: Literal["chromadb"]
    task_type: str
    query_text: str
    collection_hint: str | None
    from_tables: list[str]
    select_columns: list[str]
    filters: list[str]
    top_k: int | None


class InHouseSemanticExtractionOutput(BaseModel):
    branch: Literal["in_house_model_agent"]
    model_type: str
    task_type: str
    input_text: str
    target_label: str | None
    feature_hints: list[str]
    time_range: str | None


def _get_selected_branch(state: GraphState) -> str:
    """현재 planner step이 선택한 branch를 반환한다."""
    return str(get_routing_state(state).get("selected_branch", "")).strip()


def _should_run_semantic_extraction(branch: str) -> bool:
    """branch별 semantic extraction 필요 여부를 반환한다."""
    if branch == "sqldb_agent":
        return True
    if branch == "in_house_model_agent":
        return True
    return branch == "query_agent"


def _get_semantic_output_model(branch: str) -> type[BaseModel] | None:
    """branch별 최소 semantic extraction structured output 모델을 반환한다."""
    if branch == "sqldb_agent":
        return SqldbSemanticExtractionOutput
    if branch == "query_agent":
        return QuerySemanticExtractionOutput
    if branch == "in_house_model_agent":
        return InHouseSemanticExtractionOutput
    return None


def _get_output_schema_text(branch: str) -> str:
    """프롬프트에 주입할 branch별 최소 output schema 설명을 만든다."""
    if branch == "sqldb_agent":
        return (
            "- branch: 반드시 `sqldb_agent`\n"
            "- datasource_type: `jdbc` | `bdp` | `unknown`\n"
            "- target_entities: 테이블/뷰/도메인 후보 목록. 없으면 []\n"
            "- metrics: 조회/집계 지표 목록. 없으면 []\n"
            "- filters: 명시된 조건 목록. 없으면 []\n"
            "- time_range: 기간 조건. 없으면 null\n"
            "- sql_input_summary: 실제 SQL API 호출 전 넘길 자연어 요약"
        )
    if branch == "query_agent":
        return (
            "- branch: 반드시 `query_agent`\n"
            "- backend_type: `chromadb`\n"
            "- task_type: 수행하려는 코드/벡터 작업 유형\n"
            "- query_text: 실제 코드/벡터 API 호출에 넣을 핵심 질의문\n"
            "- collection_hint: 컬렉션/인덱스 이름 힌트. 없으면 null\n"
            "- from_tables: 질의에 드러난 FROM 대상 테이블 목록. 없으면 []\n"
            "- select_columns: 질의에 드러난 SELECT 대상 컬럼 목록. 없으면 []\n"
            "- filters: 메타데이터 필터 후보 목록. 없으면 []\n"
            "- top_k: 검색 개수 힌트. 없으면 null"
        )
    if branch == "in_house_model_agent":
        return (
            "- branch: 반드시 `in_house_model_agent`\n"
            "- model_type: 사용할 내부 모델 계열명 또는 `unknown`\n"
            "- task_type: 분류/예측/점수화/요약 등 작업 유형\n"
            "- input_text: 실제 모델 API 호출에 넣을 핵심 입력 요약\n"
            "- target_label: 예측/판단 대상 라벨. 없으면 null\n"
            "- feature_hints: 특징 후보 목록. 없으면 []\n"
            "- time_range: 기간 조건. 없으면 null"
        )
    return "-"


def semantic_extractor_agent_node(llm_config: LLMConfig):
    """분석 요청에서 구조화된 의미 정보를 추출하는 노드를 만든다."""
    llm = create_chat_llm(llm_config)
    node_system_prompt_template = read_prompt_text("nodes.semantic_extractor_agent")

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
            selected_branch = _get_selected_branch(state)
            if not _should_run_semantic_extraction(selected_branch):
                response_payload = {
                    "semantic_extraction": str(state.get("semantic_extraction") or ""),
                    "run_total_tokens": run_total_tokens,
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
                    duration_ms=int((time.perf_counter() - started_at) * 1000),
                    **build_agent_response_log_kwargs(response_payload),
                )
                return response_payload

            output_model = _get_semantic_output_model(selected_branch)
            if output_model is None:
                raise ValueError(f"semantic_extractor does not support branch: {selected_branch or '-'}")

            structured_llm = llm.with_structured_output(
                output_model,
                include_raw=True,
            )
            node_system_prompt = node_system_prompt_template.format(
                selected_branch=selected_branch,
                output_schema=_get_output_schema_text(selected_branch),
            )
            input_messages = build_input_messages(state, node_system_prompt)
            input_messages.extend(build_planner_step_context_messages(state))
            input_messages.extend(build_requirement_segment_context_messages(state))
            result = await structured_llm.ainvoke(input_messages)
            parsing_error = result.get("parsing_error")
            if parsing_error is not None:
                raise parsing_error
            parsed_result = result["parsed"]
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
                **build_agent_response_log_kwargs(parsed_result),
            )

            return {
                "semantic_extraction": json.dumps(
                    parsed_result.model_dump(),
                    ensure_ascii=False,
                ),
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
