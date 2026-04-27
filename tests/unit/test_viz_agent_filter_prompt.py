"""Tests for Epic 6.2 — Auto-Generate Filters.

Verifies that viz_agent_system.md contains the filter-generation rules that
instruct the LLM to emit FilterDefinition entries for categorical and numeric
dimensions, even for single-chart responses.
"""

from pathlib import Path

PROMPT_PATH = Path(__file__).parents[2] / "prompts/nodes/viz_agent_chart_config.md"


def _prompt() -> str:
    return PROMPT_PATH.read_text()


# ---------------------------------------------------------------------------
# Filter rules section exists
# ---------------------------------------------------------------------------


def test_filter_generation_rules_section_present():
    assert "FILTER GENERATION RULES" in _prompt()


def test_filter_rules_marked_as_always_applied():
    """The section header must signal that these rules apply in all cases."""
    src = _prompt()
    # The Korean annotation "항상 적용" (always apply) must accompany the section
    assert "항상 적용" in src or "always" in src.lower()


# ---------------------------------------------------------------------------
# Single-chart filter requirements
# ---------------------------------------------------------------------------


def test_prompt_requires_dropdown_filter_for_single_chart_categorical():
    """Prompt must instruct the LLM to add dropdown filters for categorical dimensions.

    Even when only one chart is rendered.
    """
    src = _prompt()
    rules_start = src.index("FILTER GENERATION RULES")
    rules_section = src[rules_start : rules_start + 1200]
    # Must mention single chart + categorical dimension → dropdown filter
    assert "단일 차트" in rules_section or "single" in rules_section.lower()
    assert "드롭다운" in rules_section or "dropdown" in rules_section.lower()


def test_prompt_requires_range_filter_for_single_chart_numeric():
    """Prompt must instruct the LLM to add range filters for numeric dimensions.

    Even for single charts.
    """
    src = _prompt()
    rules_start = src.index("FILTER GENERATION RULES")
    rules_section = src[rules_start : rules_start + 1200]
    assert "범위" in rules_section or "range" in rules_section.lower()


def test_prompt_requires_filtered_by_populated_when_filter_created():
    """When a filter is created, the chart's filtered_by must include that filter ID."""
    src = _prompt()
    rules_start = src.index("FILTER GENERATION RULES")
    rules_section = src[rules_start : rules_start + 1200]
    assert "filtered_by" in rules_section


def test_prompt_allows_empty_filters_only_for_degenerate_cases():
    """Filters may only be empty when filtering has no meaningful effect.

    (e.g. a single data point).
    """
    src = _prompt()
    rules_start = src.index("FILTER GENERATION RULES")
    rules_section = src[rules_start : rules_start + 1200]
    # Must describe the degenerate / no-filter case
    assert "단일 데이터" in rules_section or "single" in rules_section.lower() or "1개" in rules_section


# ---------------------------------------------------------------------------
# Filter format examples present
# ---------------------------------------------------------------------------


def test_prompt_contains_dropdown_filter_format_example():
    src = _prompt()
    assert '"type": "dropdown"' in src


def test_prompt_contains_range_filter_format_example():
    src = _prompt()
    assert '"type": "range"' in src


def test_prompt_filter_example_has_id_field():
    src = _prompt()
    assert '"id": "filter-' in src


def test_prompt_filter_example_has_dimension_field():
    src = _prompt()
    assert '"dimension"' in src


def test_prompt_filter_example_has_default_field():
    src = _prompt()
    assert '"default"' in src
