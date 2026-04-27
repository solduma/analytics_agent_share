"""Intent classifier for POST /chart/action requests."""

from typing import Literal

from analytics_agent_core.state import ChartConfigEntry, FilterDefinition, LLMConfig
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from analytics_agent_worker.tools.llm_factory import create_chat_llm

ChartActionIntent = Literal["edit", "add", "filter"]

_CLASSIFIER_SYSTEM_PROMPT = """\
You are classifying a user instruction for a dashboard editing interface.
The dashboard currently has the charts and filters described in the user message.

Classify the instruction into exactly one of three actions:

- "edit"   — The user wants to modify one or more EXISTING charts (change type, colour,
              labels, axis, title, style, data display, etc.).
- "add"    — The user wants to ADD a NEW chart canvas to the dashboard.
- "filter" — The user wants to ADD a NEW filter control to the filter bar
              (dropdown or range slider).  No new chart is created.

Return your classification as JSON with an "action" field.
"""


class _IntentClassification(BaseModel):
    action: ChartActionIntent = Field(description="Classified intent: 'edit', 'add', or 'filter'.")


def _build_user_message(
    instruction: str, current_configs: list[ChartConfigEntry], filters: list[FilterDefinition]
) -> str:
    chart_summary = ", ".join(f"{c.id} ({c.config.get('type', '?')})" for c in current_configs) or "none"
    filter_summary = ", ".join(f.id for f in filters) or "none"
    return f"Existing charts: {chart_summary}\nExisting filters: {filter_summary}\nInstruction: {instruction}"


async def classify_chart_action_intent(
    instruction: str,
    current_configs: list[ChartConfigEntry],
    filters: list[FilterDefinition],
    llm_config: LLMConfig,
) -> ChartActionIntent:
    """Classify a chart action instruction as 'edit', 'add', or 'filter'."""
    cfg = llm_config.model_copy(update={"streaming": False})
    llm = create_chat_llm(cfg).with_structured_output(_IntentClassification, method="json_mode")
    messages = [
        SystemMessage(content=_CLASSIFIER_SYSTEM_PROMPT),
        HumanMessage(content=_build_user_message(instruction, current_configs, filters)),
    ]
    result: _IntentClassification = await llm.ainvoke(messages)
    return result.action
