"""Unit tests for server-side timeout enforcement in the chart action endpoint."""

import asyncio

import pytest
from analytics_agent_api.main import (
    _CONFIG_ONLY_TIMEOUT_S,
    _REANALYSIS_TIMEOUT_S,
    _run_add_filter,
    _run_config_only_edit,
)
from analytics_agent_core.state import ChartConfigEntry, LLMConfig


def _make_llm_config() -> LLMConfig:
    return LLMConfig(model="gpt-5.4-mini")


def _entry(chart_id: str) -> ChartConfigEntry:
    return ChartConfigEntry(id=chart_id, config={"type": "bar"})


@pytest.mark.asyncio
async def test_config_only_timeout_constant_is_30s():
    assert _CONFIG_ONLY_TIMEOUT_S == 30


@pytest.mark.asyncio
async def test_reanalysis_timeout_constant_is_120s():
    assert _REANALYSIS_TIMEOUT_S == 120


@pytest.mark.asyncio
async def test_config_only_edit_raises_timeout_on_slow_generate(monkeypatch):
    async def _slow_generate(msgs, llm_config):
        await asyncio.sleep(999)

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _slow_generate)
    monkeypatch.setattr("analytics_agent_api.main._CONFIG_ONLY_TIMEOUT_S", 0.01)

    configs_by_id = {"chart-0": _entry("chart-0")}
    with pytest.raises(asyncio.TimeoutError):
        await _run_config_only_edit(["chart-0"], configs_by_id, "make it red", _make_llm_config())


@pytest.mark.asyncio
async def test_add_filter_raises_timeout_on_slow_generate(monkeypatch):
    async def _slow_generate(msgs, llm_config):
        await asyncio.sleep(999)

    monkeypatch.setattr("analytics_agent_api.main.generate_chart_config", _slow_generate)
    monkeypatch.setattr("analytics_agent_api.main._CONFIG_ONLY_TIMEOUT_S", 0.01)

    with pytest.raises(asyncio.TimeoutError):
        await _run_add_filter("add a filter", [], [], _make_llm_config())


@pytest.mark.asyncio
async def test_chart_action_endpoint_returns_504_on_timeout(monkeypatch):
    """TimeoutError propagated from sub-functions maps to HTTP 504."""
    from analytics_agent_api.main import app
    from fastapi.testclient import TestClient

    async def _timeout_classify(**_kwargs):
        raise TimeoutError

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", _timeout_classify)
    monkeypatch.setattr("analytics_agent_api.main._extract_thread_id", lambda _: "thread-id")

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post(
        "/chart/action",
        json={
            "dashboard_id": "550e8400-e29b-41d4-a716-446655440000-7dc53df5-703e-49b3-8670-b1c468f47f1d",
            "instruction": "change to pie",
            "current_configs": [{"id": "chart-0", "config": {"type": "bar"}}],
            "filters": [],
        },
    )
    assert resp.status_code == 504
    assert resp.json()["detail"] == "Request timed out"


@pytest.mark.asyncio
async def test_chart_action_endpoint_returns_504_on_celery_timeout(monkeypatch):
    """celery.exceptions.TimeoutError from task.get() must also map to HTTP 504, not 500."""
    from analytics_agent_api.main import app
    from celery.exceptions import TimeoutError as CeleryTimeoutError
    from fastapi.testclient import TestClient

    async def _celery_timeout_classify(**_kwargs):
        raise CeleryTimeoutError("The operation timed out.")

    monkeypatch.setattr("analytics_agent_api.main.classify_chart_action_intent", _celery_timeout_classify)
    monkeypatch.setattr("analytics_agent_api.main._extract_thread_id", lambda _: "thread-id")

    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post(
        "/chart/action",
        json={
            "dashboard_id": "550e8400-e29b-41d4-a716-446655440000-7dc53df5-703e-49b3-8670-b1c468f47f1d",
            "instruction": "add a scatter plot",
            "current_configs": [{"id": "chart-0", "config": {"type": "bar"}}],
            "filters": [],
        },
    )
    assert resp.status_code == 504
    assert resp.json()["detail"] == "Request timed out"
