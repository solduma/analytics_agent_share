"""Tests for full Chart.js type support across chart_generator and ChartCanvas."""

from pathlib import Path

import pytest
from analytics_agent_core.state import LLMConfig
from analytics_agent_worker.tools.chart_generator import VALID_CHART_TYPES, generate_chart_config
from analytics_agent_worker.tools.chart_schemas import ChartItem, ChartOutput
from langchain_core.messages import HumanMessage

JSX_PATH = Path(__file__).parents[2] / "packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx"

REQUIRED_TYPES = {"bar", "line", "scatter", "bubble", "pie", "doughnut", "polarArea", "radar"}


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini", streaming=True)


# ---------------------------------------------------------------------------
# VALID_CHART_TYPES completeness
# ---------------------------------------------------------------------------


def test_valid_chart_types_contains_all_required_types():
    assert REQUIRED_TYPES <= VALID_CHART_TYPES


def test_valid_chart_types_bar():
    assert "bar" in VALID_CHART_TYPES


def test_valid_chart_types_line():
    assert "line" in VALID_CHART_TYPES


def test_valid_chart_types_scatter():
    assert "scatter" in VALID_CHART_TYPES


def test_valid_chart_types_bubble():
    assert "bubble" in VALID_CHART_TYPES


def test_valid_chart_types_pie():
    assert "pie" in VALID_CHART_TYPES


def test_valid_chart_types_doughnut():
    assert "doughnut" in VALID_CHART_TYPES


def test_valid_chart_types_polar_area():
    assert "polarArea" in VALID_CHART_TYPES


def test_valid_chart_types_radar():
    assert "radar" in VALID_CHART_TYPES


# ---------------------------------------------------------------------------
# Mixed chart: top-level type is valid; dataset-level type overrides allowed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mixed_chart_passes_without_retry(monkeypatch):
    """Mixed chart config (top-level type=bar, dataset-level type=line) must not trigger a retry."""
    call_count = 0
    mixed_config = {
        "type": "bar",
        "data": {
            "labels": ["Jan", "Feb"],
            "datasets": [
                {"type": "line", "label": "Trend", "data": [10, 20]},
                {"label": "Volume", "data": [5, 15]},
            ],
        },
    }
    expected = ChartOutput(
        should_render=True,
        charts=[ChartItem(title="Mixed", config=mixed_config)],
    )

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
        conversation_messages=[HumanMessage(content="show a mixed bar/line chart")],
        llm_config=_make_llm_config(),
    )

    assert call_count == 1, "Mixed chart with valid top-level type must not trigger a retry"
    assert result is not None
    assert result.charts[0].config["type"] == "bar"
    assert result.charts[0].config["data"]["datasets"][0]["type"] == "line"


# ---------------------------------------------------------------------------
# ChartCanvas: no type-specific branches (all types pass verbatim)
# ---------------------------------------------------------------------------


def _canvas_body() -> str:
    src = JSX_PATH.read_text()
    start = src.index("function ChartCanvas(")
    end = src.index("function DragHandle(", start)
    return src[start:end]


def test_chart_canvas_overrides_title_plugin_display_before_chart_construction():
    body = _canvas_body()
    assert "const renderOptions = {" in body
    assert "display: false" in body
    assert "new window.Chart(canvasRef.current, {" in body
    assert "...config," in body
    assert "options: renderOptions" in body
    assert "new window.Chart(canvasRef.current, config)" not in body
    assert "maintainAspectRatio: false" in body
    assert "chartRef.current.resize()" in body


def test_chart_canvas_has_no_type_switch():
    body = _canvas_body()
    assert "switch" not in body


def test_chart_canvas_has_no_per_type_if_branches():
    """ChartCanvas must not branch on config.type — all types are handled identically."""
    body = _canvas_body()
    # None of the specific type names should appear as a conditional target
    for chart_type in REQUIRED_TYPES:
        assert f'=== "{chart_type}"' not in body
        assert f'"{chart_type}" ===' not in body


def test_chart_canvas_guard_only_checks_type_presence():
    """The only type-related guard is a truthiness check, not a type comparison."""
    body = _canvas_body()
    assert "!config.type" in body
    # No comparison against specific type strings
    assert '"bar"' not in body
    assert '"line"' not in body
    assert '"pie"' not in body
