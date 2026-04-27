# 파일 위치: packages/worker/src/analytics_agent_worker/agent/nodes/in_house_model_agent.py
# 목적: in_house_model_agent 노드를 독립 모듈로 제공한다.

from analytics_agent_core.state import LLMConfig

from analytics_agent_worker.tools.llm_factory import make_llm_state_node
from analytics_agent_worker.tools.state_accessors import (
    build_route_artifacts_for_step,
    upsert_current_execution_step_output,
)


def in_house_model_agent_node(llm_config: LLMConfig):
    """내부 모델 기반 결과를 생성하고 상태에 누적하는 노드를 만든다."""
    return make_llm_state_node(
        node_name="analysis.in_house_model_agent",
        prompt_key="nodes.in_house_model_agent",
        llm_config=llm_config,
        state_builder=lambda state, content, run_total_tokens: {
            "execution": {
                "latest_step_index": int((state.get("planner") or {}).get("current_step_index", -1)),
                "step_outputs": upsert_current_execution_step_output(
                    state,
                    text_output=content,
                    artifacts=build_route_artifacts_for_step(
                        route="in_house_model_agent",
                    ),
                ),
            },
            "run_total_tokens": run_total_tokens,
        },
    )
