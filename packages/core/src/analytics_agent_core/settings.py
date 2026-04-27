"""Core package settings — reads [tool.analytics_agent_core.*] from core/pyproject.toml."""

import tomllib
from pathlib import Path
from typing import Any

_CORE_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _read_core_tool_settings() -> dict[str, Any]:
    if not _CORE_PYPROJECT.exists():
        return {}
    with _CORE_PYPROJECT.open("rb") as fh:
        data = tomllib.load(fh)
    section = data.get("tool", {}).get("analytics_agent_core", {})
    return section if isinstance(section, dict) else {}


def get_core_setting_section(name: str) -> dict[str, Any]:
    """Return a named section from [tool.analytics_agent_core.<name>] in core/pyproject.toml."""
    section = _read_core_tool_settings().get(name, {})
    return section if isinstance(section, dict) else {}
