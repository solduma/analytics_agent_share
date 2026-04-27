# 파일 위치: packages/worker/src/analytics_agent_worker/agent/skill_policy.py
# 목적: 부서별 skill/planner route 허용 정책과 planner용 route 설명을 관리한다.

from analytics_agent_worker.agent.graph_state import PlannerBranch, SkillRoute

SQL_AGENT_ROUTE: SkillRoute = "sql_agent"
VIZ_AGENT_ROUTE: SkillRoute = "viz_agent"
QUERY_AGENT_ROUTE: SkillRoute = "query_agent"
IN_HOUSE_MODEL_AGENT_ROUTE: SkillRoute = "in_house_model_agent"
FILES_AGENT_ROUTE: SkillRoute = "files_agent"

DEFAULT_ALLOWED_SKILL_ROUTES: tuple[SkillRoute, ...] = (
    VIZ_AGENT_ROUTE,
    QUERY_AGENT_ROUTE,
    SQL_AGENT_ROUTE,
)

DEPARTMENT_EXTRA_SKILL_ROUTES: dict[str, tuple[SkillRoute, ...]] = {
    "agentic_ai": (IN_HOUSE_MODEL_AGENT_ROUTE, FILES_AGENT_ROUTE),
}

REPORT_AGENT_BRANCH: PlannerBranch = "report_agent"
FILES_AGENT_BRANCH: PlannerBranch = "files_agent"
EXPORT_AGENT_BRANCH: PlannerBranch = "export_agent"
VIZ_AGENT_BRANCH: PlannerBranch = "viz_agent"
QUERY_AGENT_BRANCH: PlannerBranch = "query_agent"
SQLDB_AGENT_BRANCH: PlannerBranch = "sqldb_agent"
IN_HOUSE_MODEL_AGENT_BRANCH: PlannerBranch = "in_house_model_agent"

PLANNER_ROUTE_DEFINITIONS: dict[PlannerBranch, str] = {
    REPORT_AGENT_BRANCH: (
        "Use when summarization, explanation, comparison, and reporting are required. "
        "Focus on human-readable structured output."
    ),
    FILES_AGENT_BRANCH: (
        "Use when handling source data files (CSV, Excel, txt). Responsible for reading, parsing, and structuring data."
    ),
    EXPORT_AGENT_BRANCH: ("Use when exporting final results into files (CSV/Excel only). Does not perform analysis."),
    VIZ_AGENT_BRANCH: ("Use when charts, graphs, or dashboards are required. Requires prepared data beforehand."),
    QUERY_AGENT_BRANCH: ("Use when retrieving/generating/modifying/debugging SQL queries. This route is SQL-only."),
    SQLDB_AGENT_BRANCH: (
        "Use when direct database execution or schema/connection inspection is required. "
        "Do not use for SQL drafting/retrieval tasks."
    ),
    IN_HOUSE_MODEL_AGENT_BRANCH: ("Use when an internal model or specialized in-house inference flow is required."),
}

DEFAULT_ALLOWED_PLANNER_BRANCHES: tuple[PlannerBranch, ...] = (
    REPORT_AGENT_BRANCH,
    FILES_AGENT_BRANCH,
    EXPORT_AGENT_BRANCH,
    VIZ_AGENT_BRANCH,
    QUERY_AGENT_BRANCH,
    SQLDB_AGENT_BRANCH,
)

DEPARTMENT_EXTRA_PLANNER_BRANCHES: dict[str, tuple[PlannerBranch, ...]] = {
    "agentic_ai": (IN_HOUSE_MODEL_AGENT_BRANCH,),
}


def _merge_unique_routes(base_routes: tuple[str, ...], extra_routes: tuple[str, ...]) -> list[str]:
    merged = list(base_routes)
    for route in extra_routes:
        if route not in merged:
            merged.append(route)
    return merged


def get_allowed_skill_routes(department_id: str | None) -> list[SkillRoute]:
    """부서별로 사용 가능한 skill route 목록을 반환한다."""
    normalized_department_id = str(department_id or "").strip().lower()
    return list(
        _merge_unique_routes(
            DEFAULT_ALLOWED_SKILL_ROUTES,
            DEPARTMENT_EXTRA_SKILL_ROUTES.get(normalized_department_id, ()),
        )
    )


def get_allowed_planner_branches(department_id: str | None) -> list[PlannerBranch]:
    """부서별로 planner가 선택할 수 있는 branch 목록을 반환한다."""
    normalized_department_id = str(department_id or "").strip().lower()
    return list(
        _merge_unique_routes(
            DEFAULT_ALLOWED_PLANNER_BRANCHES,
            DEPARTMENT_EXTRA_PLANNER_BRANCHES.get(normalized_department_id, ()),
        )
    )


def build_planner_available_options_text(allowed_branches: list[PlannerBranch]) -> str:
    """Planner 프롬프트에 주입할 AVAILABLE OPTIONS 블록을 만든다."""
    lines: list[str] = []
    for branch in allowed_branches:
        description = PLANNER_ROUTE_DEFINITIONS.get(branch)
        if not description:
            continue
        lines.append(f"- {branch}:")
        lines.append(f"  {description}")
    return "\n".join(lines)
