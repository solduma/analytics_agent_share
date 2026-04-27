import pytest
from analytics_agent_worker.agent.nodes.analysis_scope_fallback import (
    FALLBACK_MESSAGE,
    analysis_scope_fallback_node,
)


@pytest.mark.asyncio
async def test_analysis_scope_fallback_returns_fixed_message() -> None:
    node = analysis_scope_fallback_node()
    state = {
        "user_id": "user-1",
        "department_id": "dept-1",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 3,
    }

    result = await node(state)

    assert result["final_response"] == FALLBACK_MESSAGE
    assert result["messages"][0].content == FALLBACK_MESSAGE
    assert result["run_total_tokens"] == 3
