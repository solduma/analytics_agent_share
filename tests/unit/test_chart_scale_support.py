"""Tests for full Chart.js scale type support across chart_generator and ChartCanvas."""

from pathlib import Path

import pytest
from analytics_agent_core.state import LLMConfig
from analytics_agent_worker.tools.chart_generator import generate_chart_config
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput
from langchain_core.messages import HumanMessage

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"

REQUIRED_SCALE_TYPES = {"linear", "logarithmic", "category", "time", "timeseries", "radialLinear"}


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini", streaming=True)


def _chart_with_scale(scale_type: str) -> ChartOutput:
    return ChartOutput(
        should_render=True,
        charts=[
            ChartItem(
                title=f"Chart with {scale_type} scale",
                config={
                    "type": "bar",
                    "data": {"labels": ["A", "B"], "datasets": [{"data": [1, 2]}]},
                    "options": {"scales": {"y": {"type": scale_type}}},
                },
            )
        ],
    )


# ---------------------------------------------------------------------------
# Scale configs pass through generate_chart_config unmodified (no scale validation)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("scale_type", sorted(REQUIRED_SCALE_TYPES))
async def test_scale_type_config_passes_through_unmodified(scale_type, monkeypatch):
    """Each required scale type must survive generate_chart_config with exactly one LLM call."""
    call_count = 0
    expected = _chart_with_scale(scale_type)

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.read_prompt_text",
        lambda _key: "You are a chart generator.",
    )

    class _MockLLM:
        def with_structured_output(self, schema, *, method):
            return self

        async def ainvoke(self, messages):
            nonlocal call_count
            call_count += 1
            return expected

    monkeypatch.setattr(
        "analytics_agent_worker.tools.chart_generator.create_chat_llm",
        lambda _config: _MockLLM(),
    )

    result = await generate_chart_config(
        conversation_messages=[HumanMessage(content=f"show chart with {scale_type} scale")],
        llm_config=_make_llm_config(),
    )

    assert call_count == 1, f"Scale type '{scale_type}' must not trigger a retry"
    assert result is not None
    assert result.charts[0].config["options"]["scales"]["y"]["type"] == scale_type


# ---------------------------------------------------------------------------
# ChartCanvas: no scale-type-specific branches
# ---------------------------------------------------------------------------


def _canvas_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index("function ChartCanvas(")
    end = src.index("function DragHandle(", start)
    return src[start:end]


def test_chart_canvas_has_no_scale_type_conditionals():
    """ChartCanvas must not branch on scale types — all scales are handled identically."""
    body = _canvas_body()
    for scale_type in REQUIRED_SCALE_TYPES:
        assert f'"{scale_type}"' not in body, f"Found unexpected scale type branch for '{scale_type}' in ChartCanvas"


def test_chart_canvas_does_not_inspect_options_scales():
    """ChartCanvas must not read options.scales — scales are Chart.js internals."""
    body = _canvas_body()
    assert "options.scales" not in body
    assert "scales" not in body
