# 파일 위치: packages/worker/src/analytics_agent_worker/agent/settings.py
# 목적: worker 패키지 설정, 프롬프트 경로, LLMConfig 로딩을 관리한다.

import tomllib
from pathlib import Path
from typing import Any

from analytics_agent_core.state import AgentLLMConfigs, LLMConfig
from pydantic import BaseModel, ConfigDict, ValidationError

ROOT_DIR = Path(__file__).resolve().parents[5]
WORKER_PYPROJECT_PATH = ROOT_DIR / "packages" / "worker" / "pyproject.toml"


def _read_toml_mapping(path: Path) -> dict[str, Any]:
    """TOML 파일을 읽어 최상위 dict로 반환한다."""
    if not path.exists():
        return {}
    with path.open("rb") as file:
        data = tomllib.load(file)
    return data if isinstance(data, dict) else {}


def get_worker_tool_settings() -> dict[str, Any]:
    """Worker `pyproject.toml`의 `tool.analytics_agent` 전체 설정을 읽는다."""
    data = _read_toml_mapping(WORKER_PYPROJECT_PATH)
    tool_data = data.get("tool", {})
    if not isinstance(tool_data, dict):
        return {}

    settings = tool_data.get("analytics_agent", {})
    return settings if isinstance(settings, dict) else {}


def get_worker_setting_section(name: str) -> dict[str, Any]:
    """Worker 설정에서 요청한 섹션 하나만 안전하게 반환한다."""
    section = get_worker_tool_settings().get(name, {})
    return section if isinstance(section, dict) else {}


def get_prompt_path(key: str, default_rel_path: str | None = None) -> Path | None:
    """Worker 프롬프트 설정에서 키에 대응하는 파일 경로를 반환한다.

    키 예시: "welcome", "nodes.report_agent".
    """
    current: Any = get_worker_setting_section("prompts")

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

    return raw_path if raw_path.is_absolute() else ROOT_DIR / raw_path


def read_prompt_text(key: str, *, default_rel_path: str | None = None) -> str:
    """프롬프트 파일을 읽어 공백을 정리한 텍스트로 반환한다."""
    path = get_prompt_path(key, default_rel_path=default_rel_path)
    if path is None or not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


class _LLMSettingsDoc(BaseModel):
    model_config = ConfigDict(extra="ignore")

    lm: LLMConfig


class LoggingSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    log_node_responses: bool = False


def _extract_named_section(data: dict[str, Any], *keys: str) -> dict[str, Any]:
    """여러 후보 키 중 첫 번째 dict 섹션을 반환한다."""
    for key in keys:
        section = data.get(key)
        if isinstance(section, dict):
            return section
    return {}


def _validate_llm_section(section: dict[str, Any], *, section_name: str) -> LLMConfig:
    """주어진 dict 섹션을 LLMConfig로 검증해 반환한다."""
    try:
        settings = _LLMSettingsDoc.model_validate({"lm": section})
    except ValidationError as e:
        first_error = e.errors()[0]
        location = ".".join(str(part) for part in first_error.get("loc", ()))
        message = first_error.get("msg", "validation error")
        raise ValueError(f"Invalid LLM config in worker pyproject at '{section_name}.{location}': {message}") from e

    return settings.lm


def load_llm_config() -> LLMConfig:
    """Worker 기본 LLM 설정(default_chat)을 읽어 LLMConfig로 반환한다."""
    worker_settings = get_worker_tool_settings()
    llm_section = _extract_named_section(worker_settings, "lm", "llm")
    default_section = _extract_named_section(llm_section, "default_chat")
    base_section = default_section or llm_section
    return _validate_llm_section(base_section, section_name="lm.default_chat")


def load_agent_llm_configs() -> AgentLLMConfigs:
    """Worker 역할별 LLM 설정을 읽어 AgentLLMConfigs로 반환한다."""
    worker_settings = get_worker_tool_settings()
    llm_section = _extract_named_section(worker_settings, "lm", "llm")

    if any(isinstance(llm_section.get(name), dict) for name in AgentLLMConfigs.model_fields):
        default_chat = _validate_llm_section(
            _extract_named_section(llm_section, "default_chat"),
            section_name="lm.default_chat",
        )
        light_chat = _validate_llm_section(
            _extract_named_section(llm_section, "light_chat"),
            section_name="lm.light_chat",
        )
        fallback_chat = _validate_llm_section(
            _extract_named_section(llm_section, "fallback_chat"),
            section_name="lm.fallback_chat",
        )
        optional_chat = _validate_llm_section(
            _extract_named_section(llm_section, "optional_chat"),
            section_name="lm.optional_chat",
        )
        return AgentLLMConfigs(
            default_chat=default_chat,
            light_chat=light_chat,
            fallback_chat=fallback_chat,
            optional_chat=optional_chat,
        )

    llm_config = _validate_llm_section(llm_section, section_name="lm")
    return AgentLLMConfigs(
        default_chat=llm_config,
        light_chat=llm_config.model_copy(),
        fallback_chat=llm_config.model_copy(),
        optional_chat=llm_config.model_copy(),
    )


def load_logging_settings() -> LoggingSettings:
    """Worker 로깅 설정을 읽어 LoggingSettings로 반환한다."""
    logging_section = get_worker_setting_section("logging")
    return LoggingSettings.model_validate(logging_section)


def should_log_node_responses() -> bool:
    """노드별 응답 본문을 로그에 남길지 여부를 반환한다."""
    return load_logging_settings().log_node_responses
