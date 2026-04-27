"""Tools used by report-oriented agent nodes."""

from langchain_core.tools import tool

from analytics_agent_worker.agent.skill_policy import (
    build_planner_available_options_text,
    get_allowed_planner_branches,
)


def build_department_capability_text(department_id: str | None) -> str:
    """Build a readable capability summary for the current department."""
    allowed_branches = get_allowed_planner_branches(department_id)
    options_text = build_planner_available_options_text(allowed_branches).strip()
    normalized_department_id = str(department_id or "").strip() or "default"

    lines = [
        f"department_id={normalized_department_id}",
        "Allowed planner branches:",
        options_text or "-",
    ]
    return "\n".join(lines)


def make_department_capability_tool(department_id: str | None):
    """Create a tool that returns the current department capability summary."""

    @tool("get_department_capabilities")
    def get_department_capabilities() -> str:
        """Return the current department's allowed planner branches and capability summary."""
        return build_department_capability_text(department_id)

    return get_department_capabilities
