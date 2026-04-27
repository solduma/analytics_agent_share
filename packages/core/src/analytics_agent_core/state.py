# 파일 위치: packages/core/src/analytics_agent_core/state.py
# 목적: API와 worker가 공유하는 채팅 모델과 LLM 설정 스키마를 정의한다.
# Agent-internal graph state (GraphState, PlannerState, etc.) lives in
# analytics_agent_worker.agent.graph_state to keep this package framework-free.

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Role = Literal["system", "user", "assistant"]
FilterType = Literal["dropdown", "range"]
HitlDecision = Literal["approve", "edit", "reject"]


class FilterDefinition(BaseModel):
    """A single filter control definition emitted alongside dashboard charts."""

    id: str = Field(description="Stable identifier used in chart filteredBy arrays.")
    type: FilterType = Field(description="'dropdown' for categorical filters; 'range' for numeric/date ranges.")
    label: str = Field(description="Human-readable label shown above the filter control.")
    dimension: str = Field(description="Dataset key this filter operates on.")
    options: list[str] | None = Field(
        default=None,
        description="Ordered option list for dropdown filters, starting with 'All'. Null for range filters.",
    )
    min: str | int | float | None = Field(
        default=None,
        description="Minimum bound for range filters. Null for dropdown filters.",
    )
    max: str | int | float | None = Field(
        default=None,
        description="Maximum bound for range filters. Null for dropdown filters.",
    )
    default: str | list | None = Field(
        default=None,
        description="Default selected value. String for dropdown ('All'); [min, max] tuple for range.",
    )
    chart_ids: list[str] = Field(
        default_factory=list,
        alias="chartIds",
        description=(
            "Chart IDs this filter should be linked to. "
            "Populated in POST /chart/action filter responses to wire per-filter filteredBy on the frontend. "
            "Empty in all other contexts (SSE events, chart-output)."
        ),
    )

    model_config = {"populate_by_name": True}


class ChartConfigEntry(BaseModel):
    """A single chart's id + current Chart.js config, sent as context in chart action requests."""

    id: str
    config: dict[str, Any]


class ChatMessage(BaseModel):
    role: Role
    content: str


class HitlDecisionPayload(BaseModel):
    decision: HitlDecision
    request_id: str | None = None
    edit_instruction: str | None = None


class ChatRequest(BaseModel):
    user_id: str
    thread_id: str
    department_id: str | None = None
    messages: list[ChatMessage]
    hitl: HitlDecisionPayload | None = None

    @field_validator("department_id", mode="before")
    @classmethod
    def normalize_department_id(cls, value: str | None) -> str | None:
        """department_id를 정규화한다: None 유지, 공백 제거, 빈 문자열은 None으로 변환."""
        if value is None:
            return None
        normalized = str(value).strip()
        return normalized or None


class ChatResponse(BaseModel):
    content: str


class LLMConfig(BaseModel):
    model: str = Field(default="gpt-5.4-mini")
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1)
    top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    frequency_penalty: float = Field(default=0.0, ge=-2.0, le=2.0)
    presence_penalty: float = Field(default=0.0, ge=-2.0, le=2.0)
    request_timeout: int = Field(default=60, gt=0)
    streaming: bool = Field(default=False)


class AgentLLMConfigs(BaseModel):
    default_chat: LLMConfig
    light_chat: LLMConfig
    fallback_chat: LLMConfig
    optional_chat: LLMConfig
