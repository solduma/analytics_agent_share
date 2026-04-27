"""Chart configuration generator for Chart.js v4."""

import logging
from typing import cast

from analytics_agent_core.state import LLMConfig
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage, SystemMessage

from analytics_agent_worker.agent.settings import read_prompt_text
from analytics_agent_worker.tools.chart_schemas import ChartOutput
from analytics_agent_worker.tools.llm_factory import create_chat_llm

logger = logging.getLogger(__name__)

__all__ = ["VALID_CHART_TYPES", "ChartOutput", "generate_chart_config"]

VALID_CHART_TYPES = {
    "bar",
    "line",
    "scatter",
    "bubble",
    "pie",
    "doughnut",
    "polarArea",
    "radar",
}


async def generate_chart_config(
    conversation_messages: list[BaseMessage],
    llm_config: LLMConfig,
) -> ChartOutput | None:
    """Generate Chart.js configs (and optional filter definitions) from the conversation context.

    Validates that every chart config contains a recognised ``type`` field and
    retries once if not.  Returns ``None`` when no chart system prompt is
    configured.
    """
    chart_system_prompt = read_prompt_text("nodes.viz_agent_chart_config")
    if not chart_system_prompt:
        logger.warning("chart_generator: missing nodes.viz_agent_chart_config prompt; skipping chart generation")
        return None

    chart_llm_config = llm_config.model_copy(update={"streaming": False})
    chart_llm = create_chat_llm(chart_llm_config).with_structured_output(ChartOutput, method="json_mode")

    chart_input: list[BaseMessage] = [SystemMessage(content=chart_system_prompt), *conversation_messages]
    try:
        result = cast(ChartOutput, await chart_llm.ainvoke(chart_input))
    except OutputParserException as exc:
        logger.warning("chart_generator: OutputParserException on first attempt, retrying — %s", exc)
        try:
            result = cast(ChartOutput, await chart_llm.ainvoke(chart_input))
        except OutputParserException as exc2:
            logger.error("chart_generator: OutputParserException on retry, giving up — %s", exc2)
            return None

    # Post-generation validation: if any chart has a missing/unrecognised type, retry once.
    if result.should_render and (
        not result.charts or any(c.config.get("type") not in VALID_CHART_TYPES for c in result.charts)
    ):
        try:
            result = cast(ChartOutput, await chart_llm.ainvoke(chart_input))
        except OutputParserException as exc:
            logger.error("chart_generator: OutputParserException on type-validation retry — %s", exc)
            return None

    return result
