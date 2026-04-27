"""API-specific request/response schemas for chart action endpoints."""

from typing import Annotated, Any, Literal

from analytics_agent_core.state import ChartConfigEntry, FilterDefinition
from pydantic import BaseModel, Field


class ChartActionRequest(BaseModel):
    """Request body for POST /chart/action.

    user_id and thread_id are intentionally absent — they are extracted from the validated JWT claims only.
    """

    dashboard_id: str
    instruction: str
    chart_ids: list[str] | None = None
    current_configs: list[ChartConfigEntry]
    filters: list[FilterDefinition] = Field(default_factory=list)
    force_action: Literal["edit", "add", "filter"] | None = None


class ChartEditResult(BaseModel):
    """One updated chart entry returned inside an edit response."""

    id: str
    config: dict[str, Any]
    title: str


class ChartActionEditResponse(BaseModel):
    """Response when the backend classifies the instruction as an edit."""

    action: Literal["edit"]
    results: list[ChartEditResult]
    reanalysis_triggered: bool


class ChartActionAddResponse(BaseModel):
    """Response when the backend classifies the instruction as add-chart."""

    action: Literal["add"]
    id: str
    title: str
    config: dict[str, Any]
    filtered_by: list[str] = Field(default_factory=list, alias="filteredBy")
    new_filters: list[FilterDefinition] = Field(default_factory=list, alias="newFilters")
    reanalysis_triggered: bool

    model_config = {"populate_by_name": True}


class ChartActionFilterResponse(BaseModel):
    """Response when the backend classifies the instruction as add-filter."""

    action: Literal["filter"]
    id: None = None
    new_filters: list[FilterDefinition] = Field(default_factory=list, alias="newFilters")
    chart_ids: list[str] = Field(default_factory=list, alias="chartIds")
    reanalysis_triggered: bool = False

    model_config = {"populate_by_name": True}


ChartActionResponse = Annotated[
    ChartActionEditResponse | ChartActionAddResponse | ChartActionFilterResponse,
    Field(discriminator="action"),
]
