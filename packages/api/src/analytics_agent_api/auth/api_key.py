# 파일 위치: packages/api/src/analytics_agent_api/auth/api_key.py
# 목적: AUTH_USERS_JSON 기반 사용자 조회, 검증, 사용자 정보 upsert를 담당한다.

from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv

try:
    from passlib.context import CryptContext
except ModuleNotFoundError:  # pragma: no cover - optional fallback for local minimal env
    CryptContext = None


# passlib 사용 가능 시 pbkdf2_sha256 해시 검증 컨텍스트 생성
PWD_CONTEXT = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto") if CryptContext else None


def _default_config() -> dict[str, Any]:
    """AUTH_USERS_JSON이 없을 때 사용할 기본 인증 스키마."""
    return {"credentials": {"usernames": {}}}


def _load_auth_config_from_env() -> dict[str, Any] | None:
    """AUTH_USERS_JSON을 읽어 인증 설정 dict로 변환.

    허용 형태:
    1) {"credentials": {"usernames": {...}}}
    2) {"alice": {...}, "bob": {...}}  # bare usernames mapping
    """
    raw = os.getenv("AUTH_USERS_JSON", "").strip()
    if not raw:
        return None

    try:
        # 환경 변수가 JSON 형식이 아니면 무시
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if not isinstance(data, dict):
        return None

    # full config shape 그대로 사용
    if isinstance(data.get("credentials"), dict):
        return data

    # bare mapping이면 내부 표준 스키마로 감싸서 반환
    return {"credentials": {"usernames": data}}


def load_auth_config() -> dict[str, Any]:
    """환경(.env 포함)에서 인증 설정을 읽고, 없으면 기본값 반환."""
    # .env 내용을 현재 프로세스 환경 변수로 로드
    load_dotenv()

    env_config = _load_auth_config_from_env()
    return env_config if env_config is not None else _default_config()


def get_user_map(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """인증 설정에서 usernames 맵을 안전하게 추출.

    스키마가 깨져 있으면 빈 dict로 복구한다.
    """
    credentials = data.setdefault("credentials", {})
    usernames = credentials.setdefault("usernames", {})
    if not isinstance(usernames, dict):
        credentials["usernames"] = {}
        usernames = credentials["usernames"]
    return usernames


def get_user(username: str) -> dict[str, Any] | None:
    """username으로 사용자 레코드를 조회."""
    data = load_auth_config()
    user = get_user_map(data).get(username)
    return user if isinstance(user, dict) else None


def verify_user(username: str, password: str) -> dict[str, Any] | None:
    """사용자 인증.

    - 1차: username 키 조회
    - 2차: username을 userid로 간주한 조회(하위 호환)
    - 비밀번호: 해시(passlib) 또는 plain-text 비교
    """
    # username 키 기준 조회
    user = get_user(username)
    if not user:
        # 하위호환: username 입력값이 userid인 경우도 허용
        data = load_auth_config()
        users = get_user_map(data)
        for candidate in users.values():
            if isinstance(candidate, dict) and str(candidate.get("userid", "")) == username:
                user = candidate
                break

    if not user:
        return None

    stored_password = user.get("password")
    # 하위호환: 과거 오타 키 허용
    if stored_password is None:
        stored_password = user.get("passowrd")

    if stored_password is None:
        return None

    stored_password_str = str(stored_password)
    # 저장 비밀번호가 해시 형식이면 안전 검증, 아니면 평문 비교
    if PWD_CONTEXT and PWD_CONTEXT.identify(stored_password_str):
        if not PWD_CONTEXT.verify(password, stored_password_str):
            return None
    elif stored_password_str != password:
        return None

    return user


def upsert_user(
    *,
    username: str,
    userid: str,
    email: str,
    name: str,
    password: str,
    role: str = "user",
) -> None:
    """사용자 정보를 AUTH_USERS_JSON에 추가/갱신.

    - passlib 사용 가능 시 비밀번호는 해시로 저장
    - 결과는 환경 변수 AUTH_USERS_JSON에 즉시 반영
    """
    data = load_auth_config()
    users = get_user_map(data)
    hashed_password = password
    # 이미 해시 문자열이 아니면 새로 해시
    if PWD_CONTEXT and not PWD_CONTEXT.identify(password):
        hashed_password = PWD_CONTEXT.hash(password)

    # username 키 기준으로 upsert
    users[username] = {
        "userid": str(userid),
        "email": email,
        "name": name,
        "password": hashed_password,
        "role": role,
    }
    # 프로세스 환경 변수에 재직렬화 저장
    os.environ["AUTH_USERS_JSON"] = json.dumps(users, ensure_ascii=False)
