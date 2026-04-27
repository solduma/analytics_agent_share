"""Tests that chart artifacts are buffered and only the final viz_agent run is emitted.

Scenario: viz_agent runs, reviewer denies, viz_agent retries — charts from the first
(stale) run must not appear in the stream.  Only the final run's charts are flushed
at suggested_questions end.
"""

import pytest
from analytics_agent_worker.agent.worker import ChartJSArtifact, DashboardFilterArtifact, LLMService

_BAR_CONFIG = {"type": "bar", "data": {"labels": ["Jan"], "datasets": [{"data": [100]}]}}
_LINE_CONFIG = {"type": "line", "data": {"labels": ["Feb"], "datasets": [{"data": [200]}]}}


def _viz_start_event() -> dict:
    return {"event": "on_chain_start", "name": "viz_agent", "metadata": {"langgraph_node": "viz_agent"}, "data": {}}


def _viz_end_event(charts: list[dict]) -> dict:
    return {
        "event": "on_chain_end",
        "name": "viz_agent",
        "metadata": {"langgraph_node": "viz_agent"},
        "data": {"output": {"chartjs_artifacts": charts}},
    }


def _chart_custom_event(config: dict, title: str = "Chart") -> dict:
    return {
        "event": "on_custom_event",
        "name": "chartjs_artifact",
        "metadata": {"langgraph_node": "viz_agent"},
        "data": {"title": title, "config": config, "filtered_by": []},
    }


def _filter_custom_event(filter_id: str) -> dict:
    return {
        "event": "on_custom_event",
        "name": "dashboard_filter_artifact",
        "metadata": {"langgraph_node": "viz_agent"},
        "data": {"id": filter_id, "type": "dropdown", "label": filter_id},
    }


def _history_saver_end_event(final_response: str = "done") -> dict:
    return {
        "event": "on_chain_end",
        "name": "history_saver",
        "metadata": {"langgraph_node": "history_saver"},
        "data": {"output": {"final_response": final_response}},
    }


def _suggested_questions_end_event(display_response: str = "done") -> dict:
    return {
        "event": "on_chain_end",
        "name": "suggested_questions",
        "metadata": {"langgraph_node": "suggested_questions"},
        "data": {"output": {"display_response": display_response, "final_response": display_response}},
    }


async def _collect_artifacts(events: list[dict]) -> tuple[list[ChartJSArtifact], list[DashboardFilterArtifact]]:
    """Run _astream_v2_events with a fake event stream and collect yielded artifacts."""

    async def _fake_astream_events(_input, *, config, version):
        for e in events:
            yield e

    service = object.__new__(LLMService)

    class _FakeApp:
        def astream_events(self, inp, *, config, version):
            return _fake_astream_events(inp, config=config, version=version)

    service.app = _FakeApp()

    charts: list[ChartJSArtifact] = []
    filters: list[DashboardFilterArtifact] = []
    async for item in service._astream_v2_events({}, {}):
        if isinstance(item, ChartJSArtifact):
            charts.append(item)
        elif isinstance(item, DashboardFilterArtifact):
            filters.append(item)
    return charts, filters


@pytest.mark.asyncio
async def test_single_viz_agent_run_emits_one_chart():
    events = [
        _viz_start_event(),
        _chart_custom_event(_BAR_CONFIG, "Revenue"),
        _viz_end_event([_BAR_CONFIG]),
        _history_saver_end_event(),
    ]
    charts, _ = await _collect_artifacts(events)
    assert len(charts) == 1
    assert charts[0].title == "Revenue"


@pytest.mark.asyncio
async def test_retry_discards_stale_charts_from_first_run():
    """First viz_agent run produces one chart; reviewer retries; second run produces a different chart.

    Only the second chart must appear in the final stream.
    """
    events = [
        # First viz_agent attempt (reviewer will deny this)
        _viz_start_event(),
        _chart_custom_event(_BAR_CONFIG, "Stale Chart"),
        _viz_end_event([_BAR_CONFIG]),
        # Reviewer denies → viz_agent retries
        _viz_start_event(),
        _chart_custom_event(_LINE_CONFIG, "Final Chart"),
        _viz_end_event([_LINE_CONFIG]),
        _history_saver_end_event(),
    ]
    charts, _ = await _collect_artifacts(events)
    assert len(charts) == 1
    assert charts[0].title == "Final Chart"
    assert charts[0].config == _LINE_CONFIG


@pytest.mark.asyncio
async def test_three_retries_only_last_run_emitted():
    """Simulate reviewer denying twice (MAX_REVIEW_RETRY=3 attempts total)."""
    events = [
        _viz_start_event(),
        _chart_custom_event(_BAR_CONFIG, "Attempt 1"),
        _viz_end_event([_BAR_CONFIG]),
        _viz_start_event(),
        _chart_custom_event(_BAR_CONFIG, "Attempt 2"),
        _viz_end_event([_BAR_CONFIG]),
        _viz_start_event(),
        _chart_custom_event(_LINE_CONFIG, "Attempt 3"),
        _viz_end_event([_LINE_CONFIG]),
        _history_saver_end_event(),
    ]
    charts, _ = await _collect_artifacts(events)
    assert len(charts) == 1
    assert charts[0].title == "Attempt 3"


@pytest.mark.asyncio
async def test_filters_reset_on_retry():
    events = [
        _viz_start_event(),
        _filter_custom_event("filter-stale"),
        _viz_end_event([]),
        _viz_start_event(),
        _filter_custom_event("filter-final"),
        _viz_end_event([]),
        _history_saver_end_event(),
    ]
    _, filters = await _collect_artifacts(events)
    assert len(filters) == 1
    assert filters[0].filter["id"] == "filter-final"


@pytest.mark.asyncio
async def test_no_charts_when_viz_agent_never_runs():
    events = [_history_saver_end_event("text only")]
    charts, filters = await _collect_artifacts(events)
    assert charts == []
    assert filters == []


@pytest.mark.asyncio
async def test_artifacts_flush_on_suggested_questions_end_before_history_saver():
    events = [
        _viz_start_event(),
        _chart_custom_event(_BAR_CONFIG, "Revenue"),
        _viz_end_event([_BAR_CONFIG]),
        _suggested_questions_end_event("ready"),
        _history_saver_end_event("ready"),
    ]
    charts, _ = await _collect_artifacts(events)
    assert len(charts) == 1
    assert charts[0].title == "Revenue"
