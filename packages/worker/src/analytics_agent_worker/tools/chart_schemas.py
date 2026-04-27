"""Shared chart schema models."""

from typing import Any

from analytics_agent_core.state import FilterDefinition
from pydantic import BaseModel, Field


class ChartItem(BaseModel):
    """A single chart within a dashboard output."""

    title: str = Field(description="Chart title shown above the canvas.")
    filtered_by: list[str] = Field(
        default_factory=list,
        description="Filter IDs that link this chart to filter controls. Empty list means unfiltered.",
    )
    config: dict[str, Any] = Field(description="Complete Chart.js v4 config object (type, data, options).")


class ChartOutput(BaseModel):
    """Structured output for the chart-generation pass.

    Supports zero or more charts and zero or more filter definitions in a single
    LLM call. When ``should_render`` is False both ``charts`` and ``filters``
    will be empty.
    """

    should_render: bool = Field(
        default=False,
        description="True if at least one Chart.js chart should be rendered.",
    )
    needs_reanalysis: bool = Field(
        default=False,
        description="True when the existing data context is insufficient and a full re-analysis is required.",
    )
    reason: str | None = Field(
        default=None,
        description="Human-readable reason when needs_reanalysis is true. Null otherwise.",
    )
    charts: list[ChartItem] = Field(
        default_factory=list,
        description="Ordered list of charts to render. Empty when should_render is false.",
    )
    filters: list[FilterDefinition] = Field(
        default_factory=list,
        description=(
            "Filter definitions for dimensions shared across multiple charts. "
            "Empty when there are no cross-chart filters or should_render is false."
        ),
    )
