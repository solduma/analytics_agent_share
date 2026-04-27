"""API package settings — reads [tool.analytics_agent.*] from api/pyproject.toml."""

import tomllib
from pathlib import Path
from typing import Any

_API_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _read_api_tool_settings() -> dict[str, Any]:
    if not _API_PYPROJECT.exists():
        return {}
    with _API_PYPROJECT.open("rb") as fh:
        data = tomllib.load(fh)
    section = data.get("tool", {}).get("analytics_agent", {})
    return section if isinstance(section, dict) else {}


def get_api_setting_section(name: str) -> dict[str, Any]:
    """Return a named section from [tool.analytics_agent.<name>] in api/pyproject.toml."""
    section = _read_api_tool_settings().get(name, {})
    return section if isinstance(section, dict) else {}
