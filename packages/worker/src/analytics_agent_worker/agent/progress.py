"""LangGraph node progress helpers for streaming UI updates."""

from dataclasses import dataclass
from typing import Any


@dataclass
class NodeLifecycleEvent:
    """Sentinel type that carries a LangGraph node lifecycle event to the UI layer."""

    event_id: str
    node: str
    phase: str
    label: str = ""
    output: str = ""
    error: str = ""


def _get_langgraph_node_name(event: dict[str, Any]) -> str:
    """LangGraph 이벤트 metadata에서 노드 이름을 추출한다."""
    metadata = event.get("metadata")
    if not isinstance(metadata, dict):
        return ""
    node = metadata.get("langgraph_node")
    return str(node).strip() if node else ""


def _get_langgraph_event_id(event: dict[str, Any], node: str) -> str:
    """노드별 Step 추적을 위한 안정적인 이벤트 식별자를 만든다."""
    run_id = str(event.get("run_id") or "").strip()
    if run_id:
        return run_id
    return f"{node}:{event.get('event', '')}"


def _is_top_level_langgraph_node_event(event: dict[str, Any], node: str) -> bool:
    """현재 이벤트가 graph node 자체의 루트 lifecycle 이벤트인지 판별한다."""
    event_name = str(event.get("name") or "").strip()
    if event_name:
        return event_name == node
    return True


def _extract_node_output_summary(event: dict[str, Any]) -> str:
    """노드 종료 이벤트에서 UI에 표시할 짧은 요약을 추출한다."""
    data = event.get("data")
    if not isinstance(data, dict):
        return ""
    output = data.get("output")
    if isinstance(output, dict):
        if isinstance(output.get("final_response"), str) and output.get("final_response", "").strip():
            return "final response saved"
        output_keys = [str(key) for key in output if not str(key).startswith("_")]
        if output_keys:
            return f"updated keys: {', '.join(output_keys[:4])}"
    if isinstance(output, str) and output.strip():
        return output.strip()
    return ""


def _extract_node_error(event: dict[str, Any]) -> str:
    """노드 오류 이벤트에서 오류 메시지를 추출한다."""
    data = event.get("data")
    if not isinstance(data, dict):
        return ""
    error = data.get("error")
    if isinstance(error, BaseException):
        return str(error)
    if isinstance(error, str):
        return error
    return ""


def _extract_event_output(event: dict[str, Any]) -> dict[str, Any] | str | None:
    """노드 종료 이벤트의 output payload를 반환한다."""
    data = event.get("data")
    if not isinstance(data, dict):
        return None
    output = data.get("output")
    if isinstance(output, (dict, str)):
        return output
    return None


def _count_message_items(output: dict[str, Any]) -> int | None:
    """노드 output의 messages 길이를 반환한다."""
    messages = output.get("messages")
    if isinstance(messages, list):
        return len(messages)
    return None


def _latest_viz_chart_count_from_output(output: dict[str, Any]) -> int | None:
    """execution.step_outputs에서 최신 viz step의 chart 개수를 반환한다."""
    execution = output.get("execution")
    if not isinstance(execution, dict):
        return None
    step_outputs = execution.get("step_outputs")
    if not isinstance(step_outputs, list):
        return None

    latest_viz_step: dict[str, Any] | None = None
    for step_output in step_outputs:
        if not isinstance(step_output, dict):
            continue
        if str(step_output.get("route") or "").strip() != "viz_agent":
            continue
        if latest_viz_step is None or int(step_output.get("step_index", -1)) > int(
            latest_viz_step.get("step_index", -1)
        ):
            latest_viz_step = step_output

    if latest_viz_step is None:
        return 0

    artifacts = latest_viz_step.get("artifacts")
    if isinstance(artifacts, dict):
        chartjs = artifacts.get("chartjs")
        if isinstance(chartjs, list):
            return len(chartjs)

    legacy_chartjs = latest_viz_step.get("chartjs_artifacts")
    if isinstance(legacy_chartjs, list):
        return len(legacy_chartjs)

    return 0


def _get_node_start_label(node: str) -> str:
    """노드 시작 시 UI에 보여줄 고정 진행 문구를 반환한다."""
    labels = {
        "history_loader": "이전 대화 기록을 보고 있습니다.",
        "preflight_guardrail": "입력 내용을 점검하고 있습니다.",
        "entry_router_agent": "요청 성격을 분류하고 있습니다.",
        "chat_agent": "안내 응답을 준비하고 있습니다.",
        "analysis_scope_fallback": "요청 가능 범위를 안내하고 있습니다.",
        "requirements_segmenter_agent": "요청 사항을 정리하고 있습니다.",
        "planner_agent": "분석 계획을 세우고 있습니다.",
        "plan_approval_gate": "분석 계획 승인을 기다리고 있습니다.",
        "skill_router": "처리 경로를 고르고 있습니다.",
        "semantic_extractor": "질문의 핵심 의미를 파악하고 있습니다.",
        "auth_check": "권한 상태를 확인하고 있습니다.",
        "report_agent": "리포트 구성을 준비하고 있습니다.",
        "files_agent": "파일 처리 방향을 검토하고 있습니다.",
        "export_agent": "내보내기 경로를 준비하고 있습니다.",
        "viz_agent": "시각화 구성을 만들고 있습니다.",
        "query_agent": "쿼리 실행 경로를 검토하고 있습니다.",
        "sqldb_agent": "데이터를 조회하고 있습니다.",
        "in_house_model_agent": "내부 모델로 분석하고 있습니다.",
        "synthesize_reviewer": "중간 결과를 검토하고 있습니다.",
        "fallback_agent": "막힌 지점을 정리하고 대안을 준비하고 있습니다.",
        "governance_pii_checker_agent": "민감정보 포함 여부를 확인하고 있습니다.",
        "suggested_questions": "후속 질문을 준비하고 있습니다.",
        "history_saver": "결과를 정리하고 저장하고 있습니다.",
    }
    return labels.get(node, f"{node}를 보고 있습니다.")


def _get_node_end_label(node: str, event: dict[str, Any]) -> str:
    """노드 종료 시 실제 결과를 반영한 짧은 완료 문구를 생성한다."""
    output = _extract_event_output(event)
    if isinstance(output, str) and output.strip():
        return output.strip()
    if not isinstance(output, dict):
        return "완료되었습니다."

    if node == "history_loader":
        count = _count_message_items(output)
        return f"이전 대화 {count}건을 불러왔습니다." if count is not None else "이전 대화 기록을 불러왔습니다."
    if node == "preflight_guardrail":
        action = str(output.get("guardrail_action") or "").strip()
        if action == "interrupt":
            return "입력 점검 결과 추가 확인이 필요합니다."
        return "입력 점검을 마쳤습니다."
    if node == "entry_router_agent":
        entry_route = str(((output.get("routing") or {}).get("entry_route")) or "").strip()
        if entry_route == "chat":
            return "안내형 대화 경로를 선택했습니다."
        if entry_route == "analysis":
            return "분석 실행 경로를 선택했습니다."
        return "요청 범위 안내 경로를 선택했습니다."
    if node == "chat_agent":
        return "안내 응답을 준비했습니다."
    if node == "analysis_scope_fallback":
        return "분석 가능 범위를 안내했습니다."
    if node == "requirements_segmenter_agent":
        segments = output.get("requirement_segments")
        if isinstance(segments, list):
            return f"요청 사항 {len(segments)}개를 정리했습니다."
        return "요청 사항을 정리했습니다."
    if node == "planner_agent":
        planner = output.get("planner")
        enough = planner.get("sufficient_info") if isinstance(planner, dict) else None
        if enough is False:
            return "추가로 필요한 정보를 정리했습니다."
        return "분석 계획을 만들었습니다."
    if node == "plan_approval_gate":
        hitl = output.get("hitl")
        status = str((hitl or {}).get("status") or "").strip()
        if status == "approved":
            return "분석 계획 승인이 완료되었습니다."
        if status == "edit_requested":
            return "분석 계획 수정 요청을 받아 계획을 다시 수립합니다."
        if status == "rejected":
            return "분석 계획 실행이 중단되었습니다."
        return "분석 계획 승인을 대기합니다."
    if node == "skill_router":
        route = str(((output.get("routing") or {}).get("skill_route")) or "").strip()
        return f"{route} 경로를 선택했습니다." if route else "처리 경로를 선택했습니다."
    if node == "semantic_extractor":
        return "분석에 필요한 핵심 의미를 추렸습니다."
    if node == "auth_check":
        status = str(((output.get("routing") or {}).get("auth_status")) or "").strip()
        return f"권한 상태를 확인했습니다: {status}" if status else "권한 상태를 확인했습니다."
    if node == "report_agent":
        return "리포트 초안을 준비했습니다."
    if node in {"files_agent", "export_agent"}:
        return "파일 처리 단계를 준비했습니다."
    if node == "viz_agent":
        chart_count = _latest_viz_chart_count_from_output(output)
        if chart_count is not None:
            return f"시각화 {chart_count}개를 준비했습니다."
        return "시각화 구성을 준비했습니다."
    if node == "query_agent":
        return "쿼리 실행 단계를 준비했습니다."
    if node == "sqldb_agent":
        return "데이터 조회를 마쳤습니다."
    if node == "in_house_model_agent":
        return "내부 모델 분석을 마쳤습니다."
    if node == "synthesize_reviewer":
        review_passed = ((output.get("execution") or {}).get("review") or {}).get("passed")
        if review_passed is False:
            return "중간 결과 검토 후 보완이 필요하다고 판단했습니다."
        return "중간 결과 검토를 마쳤습니다."
    if node == "fallback_agent":
        return "재시도 한도를 초과해 현재 상태와 다음 단계를 정리했습니다."
    if node == "governance_pii_checker_agent":
        passed = (output.get("governance") or {}).get("passed")
        if passed is False:
            return "민감정보 검토 결과 추가 조정이 필요합니다."
        return "민감정보 검토를 마쳤습니다."
    if node == "suggested_questions":
        questions = output.get("suggested_questions")
        if isinstance(questions, list):
            return f"후속 질문 {len(questions)}개를 준비했습니다."
        return "후속 질문을 준비했습니다."
    if node == "history_saver":
        return "최종 결과를 저장했습니다."

    output_keys = [str(key) for key in output if not str(key).startswith("_")]
    if output_keys:
        return f"{node} 처리를 마쳤습니다."
    return "완료되었습니다."


def build_node_lifecycle_event(event: dict[str, Any]) -> NodeLifecycleEvent | None:
    """LangGraph 이벤트를 UI용 node lifecycle 이벤트로 변환한다."""
    event_name = event.get("event")
    node = _get_langgraph_node_name(event)
    if not node or not _is_top_level_langgraph_node_event(event, node):
        return None

    if event_name == "on_chain_start":
        return NodeLifecycleEvent(
            event_id=_get_langgraph_event_id(event, node),
            node=node,
            phase="start",
            label=_get_node_start_label(node),
        )

    if event_name == "on_chain_end":
        return NodeLifecycleEvent(
            event_id=_get_langgraph_event_id(event, node),
            node=node,
            phase="end",
            label=_get_node_end_label(node, event),
            output=_extract_node_output_summary(event),
        )

    if event_name == "on_chain_error":
        return NodeLifecycleEvent(
            event_id=_get_langgraph_event_id(event, node),
            node=node,
            phase="error",
            label=f"{node} 처리 중 오류가 발생했습니다.",
            error=_extract_node_error(event),
        )

    return None
