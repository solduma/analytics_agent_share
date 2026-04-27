"""텍스트 보안 처리용 공용 유틸.

이 모듈은 대화 히스토리, 메모리, RAG 원문처럼 텍스트를 다룰 때
바로 가져다 쓸 수 있도록 만든다.

가장 많이 쓰는 형태:
    >>> from analytics_agent_core import security_check
    >>> hash_value = security_check.hash_text("hello")
    >>> is_valid = security_check.verify_integrity("hello", hash_value)

암복호화가 필요하면 `cryptography.fernet` 기반으로 아래처럼 사용한다.
    >>> encrypted = security_check.encrypt_text("secret")
    >>> decrypted = security_check.decrypt_text(encrypted)

주의:
    - 해시(`hash_text`)는 복호화할 수 없다.
    - 암복호화(`encrypt_text`, `decrypt_text`)는 키가 필요하다.
    - 키는 환경변수 또는 보안 디렉터리의 키 파일에서 읽는다.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from analytics_agent_core.settings import get_core_setting_section

ENCRYPTION_KEY_ENV_VAR = "ANALYTICS_AGENT_ENCRYPTION_KEY"
DEFAULT_SECURITY_DIR_NAME = ".analytics_agent_security"
DEFAULT_ENCRYPTION_KEY_FILE = "fernet.key"
DEFAULT_SECURITY_DIR_PATH = Path(__file__).resolve().parents[2] / DEFAULT_SECURITY_DIR_NAME


def hash_text(text: str, *, encoding: str = "utf-8") -> str:
    """텍스트를 SHA-256 hex 문자열로 변환한다.

    언제 쓰면 되나:
    - 대화 히스토리 중복 저장 방지
    - 메모리 원문 fingerprint 생성
    - RAG 문서/청크 변경 감지

    사용 예시:
        >>> hash_value = hash_text("지난달 매출 보여줘")
    """
    return hashlib.sha256(_validate_text(text).encode(encoding)).hexdigest()


def encrypt_text(text: str, *, key: str | bytes | None = None) -> str:
    """텍스트를 Fernet 방식으로 암호화한다.

    언제 쓰면 되나:
    - 원문을 저장해야 하지만 평문으로 두고 싶지 않을 때
    - 나중에 복호화가 필요한 민감 텍스트를 저장할 때

    기본적으로 아래 순서로 키를 찾는다.
    1. `key` 인자
    2. `ANALYTICS_AGENT_ENCRYPTION_KEY` 환경변수
    3. 보안 디렉터리의 `fernet.key` 파일

    키 파일이 없으면 보안 디렉터리를 만들고 새 키를 생성한다.
    """
    fernet = _get_fernet(key)
    encrypted = fernet.encrypt(_validate_text(text).encode("utf-8"))
    return encrypted.decode("utf-8")


def decrypt_text(encrypted_text: str, *, key: str | bytes | None = None) -> str:
    """Fernet 으로 암호화된 텍스트를 복호화한다.

    같은 키를 사용해야만 복호화할 수 있다. 키가 없거나 잘못되면
    `ValueError` 를 발생시킨다.
    """
    fernet = _get_fernet(key)
    try:
        decrypted = fernet.decrypt(_validate_text(encrypted_text).encode("utf-8"))
    except InvalidToken as exc:
        raise ValueError("복호화에 실패했습니다. 암호문 또는 키를 확인하세요.") from exc
    return decrypted.decode("utf-8")


def verify_integrity(text: str, hash_value: str, *, encoding: str = "utf-8") -> bool:
    """원문 텍스트가 기존 해시값과 일치하는지 검증한다."""
    expected_hash = hash_text(text, encoding=encoding)
    return hmac.compare_digest(expected_hash, _validate_text(hash_value))


def generate_encryption_key() -> str:
    """새 Fernet 키를 생성한다."""
    return Fernet.generate_key().decode("utf-8")


def get_security_dir_path() -> Path:
    """보안 디렉터리 경로를 반환하고, 없으면 생성한다."""
    security_cfg = get_core_setting_section("security")
    configured_path = security_cfg.get("security_dir")
    if configured_path:
        security_dir = Path(configured_path).expanduser()
        if not security_dir.is_absolute():
            security_dir = Path(__file__).resolve().parents[4] / security_dir
    else:
        security_dir = DEFAULT_SECURITY_DIR_PATH
    security_dir.mkdir(parents=True, exist_ok=True)
    return security_dir


def get_encryption_key_path() -> Path:
    """Fernet 키 파일 경로를 반환한다."""
    return get_security_dir_path() / DEFAULT_ENCRYPTION_KEY_FILE


def _get_fernet(key: str | bytes | None = None) -> Fernet:
    """직접 전달한 키 또는 저장된 키로 Fernet 인스턴스를 만든다."""
    resolved_key = _get_encryption_key(key)
    key_bytes = resolved_key.encode("utf-8") if isinstance(resolved_key, str) else resolved_key
    return Fernet(key_bytes)


def _get_encryption_key(key: str | bytes | None = None) -> str | bytes:
    """암복호화 키를 가져온다.

    우선순위:
    1. 함수 인자로 전달된 키
    2. 환경변수
    3. 보안 디렉터리의 키 파일
    """
    if key:
        return key

    env_key = os.getenv(ENCRYPTION_KEY_ENV_VAR)
    if env_key:
        return env_key

    key_path = get_encryption_key_path()
    if key_path.exists():
        return key_path.read_text(encoding="utf-8").strip()

    generated_key = generate_encryption_key()
    key_path.write_text(generated_key, encoding="utf-8")
    _set_owner_only_permissions(key_path)
    return generated_key


def _set_owner_only_permissions(path: Path) -> None:
    """가능한 환경에서는 키 파일 권한을 소유자 전용으로 제한한다."""
    with contextlib.suppress(OSError):
        path.chmod(0o600)


def _validate_text(text: str) -> str:
    """문자열인지 확인한다."""
    if not isinstance(text, str):
        raise TypeError("text 는 문자열(str)이어야 합니다.")
    return text
