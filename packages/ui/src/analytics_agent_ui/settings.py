# 파일 위치: packages/ui/src/analytics_agent_ui/settings.py
# 목적: UI 패키지의 pyproject.toml 설정을 읽고, tool.analytics_agent_ui 아래 값과
# 프롬프트 파일 경로를 안전하게 해석하는 공용 설정 로더다.
import tomllib
from pathlib import Path
from typing import Any

# UI 패키지의 설정은 pyproject.toml의 tool.analytics_agent_ui 아래에서 읽는다.
ROOT_DIR = Path(__file__).resolve().parents[4]
# UI 전용 설정 소스 파일 위치를 고정해 둔다.
UI_PYPROJECT_PATH = ROOT_DIR / "packages" / "ui" / "pyproject.toml"


def _read_toml_mapping(path: Path) -> dict[str, Any]:
    """TOML 파일을 읽어 최상위 dict로 반환한다."""
    if not path.exists():
        return {}
    with path.open("rb") as file:
        data = tomllib.load(file)
    return data if isinstance(data, dict) else {}


def get_ui_tool_settings() -> dict[str, Any]:
    """Ui `pyproject.toml`의 `tool.analytics_agent_ui` 전체 설정을 읽는다."""
    data = _read_toml_mapping(UI_PYPROJECT_PATH)
    tool_data = data.get("tool", {})
    if not isinstance(tool_data, dict):
        return {}

    settings = tool_data.get("analytics_agent_ui", {})
    return settings if isinstance(settings, dict) else {}


def get_ui_setting_section(name: str) -> dict[str, Any]:
    """Ui 설정에서 요청한 섹션 하나만 안전하게 반환한다."""
    section = get_ui_tool_settings().get(name, {})
    return section if isinstance(section, dict) else {}


def get_prompt_path(key: str, default_rel_path: str | None = None) -> Path | None:
    """Ui 설정의 프롬프트 섹션에서 키에 대응하는 파일 경로를 찾아 반환한다.

    키 예시: "welcome"
    """
    # prompts.welcome 같은 점 표기 키를 순서대로 따라가며 값을 찾는다.
    current: Any = get_ui_setting_section("prompts")

    for part in key.split("."):
        if not isinstance(current, dict):
            current = None
            break
        current = current.get(part)

    if isinstance(current, str) and current.strip():
        raw_path = Path(current.strip())
    elif default_rel_path:
        raw_path = Path(default_rel_path)
    else:
        return None

    # 상대경로로 적힌 설정은 항상 프로젝트 루트 기준 절대경로로 해석한다.
    return raw_path if raw_path.is_absolute() else ROOT_DIR / raw_path
