# 파일 위치: packages/core/src/analytics_agent_core/agent_logger.py
# 목적: 에이전트 실행 이벤트를 JSONL 파일로 기록하는 공용 로거다.

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any

from loguru import logger

_SINK_IDS: dict[str, int] = {}
_SINK_LOCK = Lock()
_FILE_ONLY_KEY = "_agent_file_log"


def _utc_now_iso() -> str:
    """현재 UTC 시각을 ISO 8601 문자열로 반환한다."""
    return datetime.now(UTC).isoformat()


def _local_date_str() -> str:
    """로컬 기준 현재 날짜를 로그 파일명용 문자열로 반환한다."""
    return datetime.now().strftime("%Y-%m-%d")


def _default_log_path() -> Path:
    """기본 에이전트 로그 파일 경로를 계산한다."""
    return Path.cwd() / "logs" / f"agent-{_local_date_str()}.jsonl"


def _resolve_log_path() -> Path:
    """Config, env var, and default rules to determine the actual log file path."""
    from analytics_agent_core.settings import get_core_setting_section

    raw = os.getenv("AGENT_LOG_PATH", "").strip()
    if not raw:
        raw = str(get_core_setting_section("logging").get("log_path", "")).strip()
    if not raw:
        return _default_log_path()

    # Directory mode for daily rotation:
    # AGENT_LOG_PATH=/path/to/logs  -> /path/to/logs/agent-YYYY-MM-DD.jsonl
    # AGENT_LOG_PATH=/path/to/logs/ -> /path/to/logs/agent-YYYY-MM-DD.jsonl
    path = Path(raw).expanduser()
    if raw.endswith("/") or path.is_dir():
        return path / f"agent-{_local_date_str()}.jsonl"

    # Optional template mode:
    # AGENT_LOG_PATH=/path/agent-{date}.jsonl
    if "{date}" in raw:
        return Path(raw.replace("{date}", _local_date_str())).expanduser()

    # Fallback: exact file path
    return path


def write_agent_log(event: dict[str, Any]) -> None:
    """단일 에이전트 이벤트를 JSONL 로그 파일에 기록한다."""
    path = _resolve_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path_key = str(path)

    with _SINK_LOCK:
        if path_key not in _SINK_IDS:
            sink_id = logger.add(
                path_key,
                format="{message}",
                encoding="utf-8",
                level="TRACE",
                filter=lambda record: record["extra"].get(_FILE_ONLY_KEY, False),
            )
            _SINK_IDS[path_key] = sink_id

    level = str(event.get("level", "INFO")).upper()
    if level not in {"TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"}:
        level = "INFO"

    logger.bind(**{_FILE_ONLY_KEY: True}).log(level, json.dumps(event, ensure_ascii=False))


def log_agent_event(
    *,
    level: str,
    event: str,
    user_id: str,
    department_id: str | None,
    run_id: str,
    thread_id: str,
    node: str,
    status: str,
    duration_ms: int,
    **extra: Any,
) -> None:
    """공통 메타데이터를 포함한 에이전트 이벤트 payload를 만들고 기록한다."""
    payload = {
        "ts": _utc_now_iso(),
        "level": level,
        "event": event,
        "user_id": user_id,
        "department_id": department_id,
        "run_id": run_id,
        "thread_id": thread_id,
        "node": node,
        "status": status,
        "duration_ms": duration_ms,
    }
    if extra:
        payload.update(extra)
    write_agent_log(payload)
