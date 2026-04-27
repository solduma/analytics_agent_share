"""Chroma 개발 공통 도구.

이 파일의 목적은 2가지다.
1. 환경변수에서 Chroma/OpenAI 관련 설정을 일관되게 읽는다.
2. 실행 모드(dev/prod)에 맞는 Chroma 연결 객체를 만들어 준다.

`db/chromadb/dev/database_service.py`와 worker retrieval 코드에서
같은 기준으로 접속하도록 연결 책임을 여기로 모은다.

주의:
- 이 파일은 Chroma "설치 도구"가 아니다.
- Chroma 서버 실행은 `db/chromadb/run_chroma_api.sh`가 담당한다.
- 이 파일은 연결 설정/클라이언트 생성 유틸이다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# 이 파일 기준 프로젝트 루트와 기본 .env 경로.
ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT_DIR / ".env"

# 로컬 실행 편의를 위해 .env를 미리 로드한다.
load_dotenv(dotenv_path=ENV_FILE)


@dataclass(frozen=True)
class Settings:
    """Chroma 연결/적재/리포트 기본 설정 묶음.

    필드 의도:
    - `chroma_collection_name`: worker retrieval 기본 컬렉션
    - `chroma_outputs_collection_name`: outputs 적재용 컬렉션
    - `chroma_persist_dir`: dev 모드에서 쓰는 로컬 저장소 경로
    - `outputs_dir`: 원문 JSON 저장소 경로
    """

    app_env: str
    chroma_collection_name: str
    chroma_outputs_collection_name: str
    chroma_persist_dir: str
    chroma_host: str
    chroma_port: int
    chroma_ssl: bool
    openai_embedding_model: str
    outputs_dir: str
    project_name: str
    report_json_path: str
    report_markdown_path: str

    @classmethod
    def from_env(cls) -> Settings:
        """환경 변수에서 설정을 읽고 비어 있으면 안전한 기본값을 사용한다."""
        return cls(
            app_env=os.getenv("APP_ENV", "dev"),
            chroma_collection_name=os.getenv("CHROMA_COLLECTION_NAME", "analytics_agent_dev_rag"),
            chroma_outputs_collection_name=os.getenv("CHROMA_OUTPUTS_COLLECTION_NAME", "analytics_agent_outputs_rag"),
            chroma_persist_dir=os.getenv("CHROMA_DATA_DIR", str(ROOT_DIR / "db" / "chromadb" / "dev" / ".chroma_dev")),
            chroma_host=os.getenv("CHROMA_HOST", "127.0.0.1"),
            chroma_port=int(os.getenv("CHROMA_PORT", "8011")),
            chroma_ssl=os.getenv("CHROMA_SSL", "false").lower() == "true",
            openai_embedding_model=os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            outputs_dir=os.getenv("CHROMA_OUTPUTS_DIR", str(ROOT_DIR / "db" / "chromadb" / "data" / "outputs")),
            project_name=os.getenv("CHROMA_PROJECT_NAME", "analytics-agent"),
            report_json_path=os.getenv(
                "CHROMA_SECURITY_REPORT_JSON",
                str(ROOT_DIR / "db" / "chromadb" / "dev" / "integrity_report.latest.json"),
            ),
            report_markdown_path=os.getenv(
                "CHROMA_SECURITY_REPORT_MD",
                str(ROOT_DIR / "db" / "chromadb" / "dev" / "integrity_report.latest.md"),
            ),
        )


def get_chroma_client(settings: Settings, *, force_http: bool = False) -> Any:
    """실행 모드에 맞는 Chroma client를 반환한다.

    동작 규칙:
    - `force_http=True` 또는 `APP_ENV!=dev`면 HTTP 클라이언트를 사용한다.
    - 그 외에는 `PersistentClient`로 로컬 저장소를 직접 연다.
    """
    import chromadb

    if force_http or settings.app_env != "dev":
        return chromadb.HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
            ssl=settings.chroma_ssl,
        )

    return chromadb.PersistentClient(path=settings.chroma_persist_dir)


def get_chroma_collection(
    settings: Settings,
    *,
    collection_name: str | None = None,
    force_http: bool = False,
) -> Any:
    """설정에 맞는 Chroma collection을 가져오거나 생성한다.

    `collection_name`을 생략하면 outputs 적재용 기본 컬렉션을 사용한다.
    """
    client = get_chroma_client(settings, force_http=force_http)
    return client.get_or_create_collection(name=collection_name or settings.chroma_outputs_collection_name)


def get_vectorstore(settings: Settings) -> Any:
    """Worker retrieval에서 재사용할 LangChain Chroma vectorstore를 만든다.

    주의:
    - 이 함수는 worker의 기존 import 경로 호환을 위해 남겨둔다.
    - outputs 적재 도구는 low-level Chroma client 경로를 직접 사용한다.
    """
    import chromadb
    from langchain_chroma import Chroma
    from langchain_openai import OpenAIEmbeddings

    embeddings = OpenAIEmbeddings(model=settings.openai_embedding_model)

    if settings.app_env == "dev":
        return Chroma(
            collection_name=settings.chroma_collection_name,
            embedding_function=embeddings,
            persist_directory=settings.chroma_persist_dir,
        )

    client = chromadb.HttpClient(
        host=settings.chroma_host,
        port=settings.chroma_port,
        ssl=settings.chroma_ssl,
    )
    return Chroma(
        client=client,
        collection_name=settings.chroma_collection_name,
        embedding_function=embeddings,
    )
