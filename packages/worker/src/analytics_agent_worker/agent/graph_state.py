"""Agent-internal LangGraph state types.

These TypedDicts and Literals are only used within the worker package.
Shared API contracts (ChatRequest, LLMConfig, etc.) remain in analytics_agent_core.state.
"""

from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langgraph.graph.message import add_messages


def _merge_dict(current: dict | None, update: dict | None) -> dict:
    """LangGraph reducer: shallow-merge a partial sub-state update into the current value."""
    if current is None:
        return update if update is not None else {}
    if update is None:
        return current
    return {**current, **update}


SkillRoute = Literal[
    "sql_agent",
    "viz_agent",
    "query_agent",
    "in_house_model_agent",
    "files_agent",
]
PlannerBranch = Literal[
    "report_agent",
    "files_agent",
    "export_agent",
    "viz_agent",
    "sqldb_agent",
    "query_agent",
    "in_house_model_agent",
]
EntryRoute = Literal["chat", "analysis", "fallback"]
AuthStatus = Literal["authorized", "denied"]
PostHistoryDestination = Literal[
    "guardrail_block",
    "planner_followup",
    "hitl_rejected",
    "hitl_edit_requested",
    "access_deny",
    "governance_pass",
    "governance_fail",
]
RequirementReferenceTarget = Literal["assistant_response", "user_request", "none"]


class RequirementSegment(TypedDict):
    text: str
    negatives: list[str]
    resolved_from_history: bool
    reference_target: RequirementReferenceTarget
    reference_summary: str
    reference_message_indexes: list[int]


class PlannerPlanStep(TypedDict):
    route: PlannerBranch
    source_segment_indexes: list[int]
    exclusion_filters: list[str]
    rationale: str
    objective: str
    required_data: list[str]
    expected_output: str


class PlannerState(TypedDict):
    analysis_plan: str
    plan: list[PlannerPlanStep]
    sufficient_info: bool
    data_readiness: str
    followup_message: str
    current_step_index: int


class ReviewState(TypedDict):
    feedback: str
    passed: bool
    retry_count: int
    retry_step_index: int
    escalation_reason: str
    transition_reason: str


class ExecutionStepArtifacts(TypedDict):
    sqldb: list[dict[str, Any]]
    chartjs: list[dict[str, Any]]
    query: list[dict[str, Any]]
    sql_query: list[dict[str, Any]]
    file: list[dict[str, Any]]
    export: list[dict[str, Any]]
    in_house: list[dict[str, Any]]


class ExecutionStepOutput(TypedDict):
    step_index: int
    route: str
    objective: str
    expected_output: str
    text_output: str
    artifacts: ExecutionStepArtifacts
    status: Literal["draft", "passed"]


class ExecutionState(TypedDict):
    context_summary: str
    latest_step_index: int
    step_outputs: list[ExecutionStepOutput]
    review: ReviewState


class RoutingState(TypedDict):
    entry_route: EntryRoute | str
    selected_branch: PlannerBranch
    skill_route: SkillRoute | str
    rationale: str
    auth_status: AuthStatus | str
    post_history_destination: PostHistoryDestination | str


class AuthProbeState(TypedDict):
    branch: PlannerBranch | str
    check: bool
    deny_reason: str


class GovernanceState(TypedDict):
    passed: bool
    feedback: str


class HitlState(TypedDict):
    stage: str
    status: str
    request_id: str
    allowed_decisions: list[str]
    decision: str
    edit_instruction: str
    question: str
    plan_preview: str
    plan_note: dict[str, Any]


class GraphState(TypedDict):
    messages: Annotated[list, add_messages]
    history_messages: NotRequired[list]
    sanitized_messages: NotRequired[list]
    final_response: NotRequired[str]
    display_response: NotRequired[str]
    requirement_segments: NotRequired[list[RequirementSegment]]
    semantic_extraction: NotRequired[str]
    planner: Annotated[PlannerState, _merge_dict]
    routing: Annotated[RoutingState, _merge_dict]
    auth_probe: Annotated[AuthProbeState, _merge_dict]
    sql_reference_context: NotRequired[str]
    execution: Annotated[ExecutionState, _merge_dict]
    governance: Annotated[GovernanceState, _merge_dict]
    hitl: Annotated[HitlState, _merge_dict]
    skip_history_save: NotRequired[bool]
    allow_hitl: NotRequired[bool]
    guardrail_action: NotRequired[str]
    user_id: NotRequired[str]
    department_id: NotRequired[str | None]
    run_id: NotRequired[str]
    thread_id: NotRequired[str]
    run_total_tokens: NotRequired[int]
    suggested_questions: NotRequired[list[str]]
