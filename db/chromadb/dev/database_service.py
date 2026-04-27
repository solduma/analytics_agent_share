"""Outputs JSON -> Chroma 적재 및 무결성 리포트 생성 도구.

이 파일은 적재/리포트의 단일 진입점이다.

핵심 정책:
1. 임베딩은 `metadata_description` 평문으로만 생성한다.
2. Chroma `documents`에는 `raw_sql`의 암호문만 저장한다.
3. Chroma `metadatas`에는 `raw_sql_hash` 중심 보안 메타데이터와
   검색 보조용 구조 메타데이터(`from_tables`, `select_columns`)를 저장한다.
4. description 평문/해시/암호문은 Chroma에 저장하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from analytics_agent_core import security_check
from dotenv import load_dotenv
from openai import OpenAI

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    # 스크립트 직접 실행(`python db/chromadb/dev/database_service.py`) 시
    # `db.chromadb.*` import가 안정적으로 동작하도록 루트 경로를 주입한다.
    sys.path.insert(0, str(ROOT_DIR))


from db.chromadb.security_report import (  # noqa: E402
    IntegrityReport,
    SecurityDocumentDetail,
    build_integrity_report,
    render_integrity_report_markdown,
)

load_dotenv(dotenv_path=ROOT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """database_service 실행 설정.

    주의:
    - `CHROMA_USE_HTTP=true`면 HttpClient로 접속한다.
    - `CHROMA_USE_HTTP=false`면 PersistentClient로 로컬 경로를 직접 연다.
    """

    chroma_host: str
    chroma_port: int
    chroma_ssl: bool
    chroma_data_dir: str
    chroma_outputs_collection_name: str
    openai_embedding_model: str
    outputs_dir: str
    project_name: str
    report_json_path: str
    report_markdown_path: str
    batch_size: int
    max_tokens_per_batch: int

    @classmethod
    def from_env(cls) -> Settings:
        """환경변수에서 설정을 읽고 기본값을 적용한다."""
        return cls(
            chroma_host=os.getenv("CHROMA_HOST", "127.0.0.1"),
            chroma_port=int(os.getenv("CHROMA_PORT", "8011")),
            chroma_ssl=os.getenv("CHROMA_SSL", "false").lower() == "true",
            chroma_data_dir=os.getenv("CHROMA_DATA_DIR", str(ROOT_DIR / "db" / "chromadb" / "dev" / ".chroma_dev")),
            chroma_outputs_collection_name=os.getenv("CHROMA_OUTPUTS_COLLECTION_NAME", "analytics_agent_outputs_rag"),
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
            batch_size=int(os.getenv("CHROMA_BATCH_SIZE", "32")),
            max_tokens_per_batch=int(os.getenv("CHROMA_MAX_TOKENS_PER_BATCH", "16000")),
        )


class EmbeddingService(Protocol):
    """임베딩 제공자 공통 프로토콜."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """입력 순서와 동일한 순서로 임베딩 벡터를 반환한다."""


class OpenAIEmbeddingService:
    """OpenAI Embeddings API 기반 임베딩 서비스."""

    def __init__(self, model: str) -> None:
        self.model = model
        self.client = OpenAI()

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """텍스트 목록을 임베딩한다."""
        if not texts:
            return []
        response = self.client.embeddings.create(model=self.model, input=texts)
        ordered = sorted(response.data, key=lambda item: item.index)
        return [list(item.embedding) for item in ordered]


@dataclass(frozen=True)
class OutputDocument:
    """outputs JSON 1건을 적재 가능한 형태로 표현한다."""

    source_file: str
    dialect: str
    document_title: str
    session: str | None
    description: str | None
    raw_sql: str | None
    raw_sql_source: str | None
    from_tables: list[str] = field(default_factory=list)
    select_columns: list[str] = field(default_factory=list)

    @property
    def description_text(self) -> str:
        """임베딩 입력으로 사용할 description 평문."""
        return self.description or ""


def _enable_pysqlite3() -> None:
    """가능하면 pysqlite3를 sqlite3로 패치한다.

    목적:
    - 일부 환경에서 sqlite 버전/빌드 이슈를 우회하기 위해 pysqlite3를 우선 사용한다.
    - pysqlite3가 없으면 기본 sqlite3를 그대로 사용한다.
    """
    try:
        import pysqlite3  # type: ignore
    except ModuleNotFoundError:
        return
    sys.modules["sqlite3"] = pysqlite3  # type: ignore


def _build_document_id(raw_sql_hash: str, source_file: str) -> str:
    """raw_sql + source_file 조합 기반 deterministic document id를 만든다."""
    source_hash = security_check.hash_text(source_file)
    return f"outputs:{raw_sql_hash[:16]}:{source_hash[:16]}"


def _normalize_string_list(values: Any) -> list[str]:
    """문자열 리스트를 정규화하고 중복을 제거한다."""
    if not isinstance(values, list):
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        normalized.append(text)
        seen.add(text)
    return normalized


def build_chroma_record(
    document: OutputDocument,
    *,
    collection_name: str,
    ingested_at: str | None = None,
) -> tuple[str, dict[str, Any], str]:
    """Chroma 저장용 레코드를 생성한다.

    반환값:
    - `document_id`: Chroma id
    - `metadata`: 운영/보안 메타데이터 (raw_sql_hash 중심)
    - `encrypted_document`: documents 칼럼에 들어갈 암호문(raw_sql)
    """
    if not document.raw_sql:
        raise ValueError("raw_sql 이 비어 있어 Chroma record를 만들 수 없습니다.")

    normalized_ingested_at = ingested_at or datetime.now(UTC).isoformat()
    raw_sql_hash = security_check.hash_text(document.raw_sql)
    encrypted_raw_sql = security_check.encrypt_text(document.raw_sql)
    document_id = _build_document_id(raw_sql_hash, document.source_file)

    metadata = {
        "source_file": document.source_file,
        "dialect": document.dialect,
        "document_title": document.document_title,
        "session": document.session or "",
        "raw_sql_source": document.raw_sql_source or "",
        "raw_sql_hash": raw_sql_hash,
        "is_encrypted": True,
        "hash_function": "SHA-256",
        "encryption_method": "cryptography.fernet",
        "collection_name": collection_name,
        "ingested_at": normalized_ingested_at,
        "document_id": document_id,
    }
    if document.from_tables:
        metadata["from_tables"] = list(document.from_tables)
    if document.select_columns:
        metadata["select_columns"] = list(document.select_columns)
    return document_id, metadata, encrypted_raw_sql


class ChromaService:
    """Chroma 연결/적재/조회 서비스.

    초기화 파라미터는 요청하신 형태를 그대로 유지한다.
    """

    def __init__(
        self,
        *,
        db_path: str,
        collection_name: str,
        embedding_service: EmbeddingService,
        batch_size: int = 32,
        max_tokens_per_batch: int = 16000,
        host: str | None = None,
        port: int | None = None,
        ssl: bool = False,
    ) -> None:
        self.db_path = db_path
        self.collection_name = collection_name
        self.embedding_service = embedding_service
        self.batch_size = batch_size
        self.max_tokens_per_batch = max_tokens_per_batch
        self.host = host
        self.port = port
        self.ssl = ssl

        _enable_pysqlite3()
        import chromadb

        if self.host and self.port:
            self.client = chromadb.HttpClient(host=self.host, port=self.port, ssl=self.ssl)
        else:
            self.client = chromadb.PersistentClient(path=self.db_path)

        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"description": "Outputs RAG collection (encrypted raw_sql only)"},
        )

    def _create_smart_batches(self, documents: list[OutputDocument]) -> list[list[OutputDocument]]:
        """문서 목록을 `batch_size` 단위로 나눈다.

        현재는 요청하신 대로 단순 배치 분할만 수행한다.
        토큰 기반 분할(`_estimate_tokens`, `_split_large_document`)은 사용하지 않는다.
        """
        return [documents[idx : idx + self.batch_size] for idx in range(0, len(documents), self.batch_size)]

    def add_documents(self, documents: list[OutputDocument]) -> int:
        """문서를 Chroma에 안전하게 적재한다.

        처리 순서:
        1. description/raw_sql 둘 다 있는 문서만 적재 대상으로 선택
        2. description 평문으로 임베딩 생성
        3. raw_sql 해시/암호문 생성
        4. source_file 기준 기존 레코드 삭제 후 재적재(중복 방지)
        """
        valid_documents = [doc for doc in documents if doc.description_text and doc.raw_sql]
        total_added = 0

        for batch_docs in self._create_smart_batches(valid_documents):
            descriptions = [doc.description_text for doc in batch_docs]
            embeddings = self.embedding_service.embed_texts(descriptions)
            if len(embeddings) != len(batch_docs):
                raise RuntimeError("임베딩 개수와 문서 개수가 일치하지 않습니다.")

            ids: list[str] = []
            metadatas: list[dict[str, Any]] = []
            encrypted_documents: list[str] = []

            for doc in batch_docs:
                document_id, metadata, encrypted_document = build_chroma_record(
                    doc,
                    collection_name=self.collection_name,
                )
                # 재적재 정책: source_file 당 1개 레코드만 유지
                self.collection.delete(where={"source_file": doc.source_file})
                ids.append(document_id)
                metadatas.append(metadata)
                encrypted_documents.append(encrypted_document)

            self.collection.add(
                ids=ids,
                embeddings=embeddings,
                metadatas=metadatas,
                documents=encrypted_documents,
            )
            total_added += len(ids)

        return total_added

    def fetch_collection_records(self) -> list[dict[str, Any]]:
        """컬렉션의 metadata+documents를 함께 읽어 리포트 검증에 사용한다."""
        count = self.collection.count()
        if count == 0:
            return []

        payload = self.collection.get(limit=count, include=["metadatas", "documents"])
        metadatas = payload.get("metadatas") or []
        documents = payload.get("documents") or []

        records: list[dict[str, Any]] = []
        for index, metadata in enumerate(metadatas):
            records.append(
                {
                    "metadata": dict(metadata or {}),
                    "document": str(documents[index] or "") if index < len(documents) else "",
                }
            )
        return records


def iter_output_paths(outputs_dir: Path) -> list[Path]:
    """Return sorted JSON files under the outputs directory."""
    return sorted(path for path in outputs_dir.rglob("*.json") if path.is_file())


def load_raw_sql_for_output(output_path: Path, *, repo_root: Path) -> tuple[str | None, str | None]:
    """Resolve the matching raw SQL file from outputs naming rules."""
    dialect = output_path.parent.name
    base_name = output_path.stem.removesuffix("_output")
    sql_path = repo_root / "db" / "chromadb" / "data" / "examples" / dialect / f"{base_name}.sql"
    if not sql_path.exists():
        return None, None
    raw_sql = sql_path.read_text(encoding="utf-8").strip()
    if not raw_sql:
        return None, str(sql_path.relative_to(repo_root))
    return raw_sql, str(sql_path.relative_to(repo_root))


def load_output_document(path: Path, *, repo_root: Path) -> OutputDocument:
    """Load one outputs JSON file into an `OutputDocument`."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    description = str(payload.get("metadata_description", "")).strip() or None
    from_tables = _normalize_string_list(payload.get("extracted_tables"))
    select_columns = _normalize_string_list(payload.get("extracted_columns"))
    raw_sql, raw_sql_source = load_raw_sql_for_output(path, repo_root=repo_root)
    document_title = path.stem.removesuffix("_output")
    source_file = str(path.relative_to(repo_root))

    return OutputDocument(
        source_file=source_file,
        dialect=path.parent.name,
        document_title=document_title,
        session=None,
        description=description,
        raw_sql=raw_sql,
        raw_sql_source=raw_sql_source,
        from_tables=from_tables,
        select_columns=select_columns,
    )


def _build_missing_description_detail(
    index: int, document: OutputDocument, collection_name: str
) -> SecurityDocumentDetail:
    return SecurityDocumentDetail(
        document_number=index,
        document_title=document.document_title,
        session=document.session,
        dialect=document.dialect,
        source_file=document.source_file,
        encrypted=False,
        integrity_hash_exists=False,
        decrypt_success=None,
        integrity_verified=False,
        document_id=None,
        collection_name=collection_name,
        notes=f"metadata_description 누락: {document.source_file}",
    )


def _build_missing_raw_sql_detail(index: int, document: OutputDocument, collection_name: str) -> SecurityDocumentDetail:
    return SecurityDocumentDetail(
        document_number=index,
        document_title=document.document_title,
        session=document.session,
        dialect=document.dialect,
        source_file=document.source_file,
        encrypted=False,
        integrity_hash_exists=False,
        decrypt_success=None,
        integrity_verified=False,
        document_id=None,
        collection_name=collection_name,
        notes=f"raw_sql 누락(스킵): {document.source_file}",
    )


def _build_missing_record_detail(index: int, document: OutputDocument, collection_name: str) -> SecurityDocumentDetail:
    return SecurityDocumentDetail(
        document_number=index,
        document_title=document.document_title,
        session=document.session,
        dialect=document.dialect,
        source_file=document.source_file,
        encrypted=False,
        integrity_hash_exists=False,
        decrypt_success=None,
        integrity_verified=False,
        document_id=None,
        collection_name=collection_name,
        notes=f"Chroma 레코드 없음: {document.source_file}",
    )


def write_report_files(report: IntegrityReport, *, settings: Settings) -> None:
    """리포트 JSON/Markdown 파일을 저장한다."""
    report_json_path = Path(settings.report_json_path)
    report_markdown_path = Path(settings.report_markdown_path)
    report_json_path.parent.mkdir(parents=True, exist_ok=True)
    report_markdown_path.parent.mkdir(parents=True, exist_ok=True)
    report_json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    report_markdown_path.write_text(render_integrity_report_markdown(report), encoding="utf-8")


def build_chroma_service(settings: Settings) -> ChromaService:
    """Create a ChromaService from runtime settings."""
    embedding_service = OpenAIEmbeddingService(model=settings.openai_embedding_model)
    use_http = os.getenv("CHROMA_USE_HTTP", "true").lower() == "true"
    host = settings.chroma_host if use_http else None
    port = settings.chroma_port if use_http else None
    return ChromaService(
        db_path=settings.chroma_data_dir,
        collection_name=settings.chroma_outputs_collection_name,
        embedding_service=embedding_service,
        batch_size=settings.batch_size,
        max_tokens_per_batch=settings.max_tokens_per_batch,
        host=host,
        port=port,
        ssl=settings.chroma_ssl,
    )


def generate_integrity_report(settings: Settings, service: ChromaService | None = None) -> IntegrityReport:
    """원문(raw_sql) 기준 무결성 리포트를 재생성한다."""
    service = service or build_chroma_service(settings)
    records = service.fetch_collection_records()
    records_by_source = {
        str(record["metadata"].get("source_file")): record
        for record in records
        if record.get("metadata") and record["metadata"].get("source_file")
    }

    details: list[SecurityDocumentDetail] = []
    outputs_dir = Path(settings.outputs_dir)
    for index, path in enumerate(iter_output_paths(outputs_dir), start=1):
        document = load_output_document(path, repo_root=ROOT_DIR)
        if not document.description_text:
            details.append(_build_missing_description_detail(index, document, settings.chroma_outputs_collection_name))
            continue
        if not document.raw_sql:
            details.append(_build_missing_raw_sql_detail(index, document, settings.chroma_outputs_collection_name))
            continue

        record = records_by_source.get(document.source_file)
        if not record:
            details.append(_build_missing_record_detail(index, document, settings.chroma_outputs_collection_name))
            continue

        metadata = dict(record.get("metadata") or {})
        encrypted_document = str(record.get("document") or "")
        stored_hash = str(metadata.get("raw_sql_hash", "")).strip()

        hash_exists = bool(stored_hash)
        hash_matches = security_check.verify_integrity(document.raw_sql, stored_hash) if hash_exists else False
        encrypted = bool(encrypted_document)

        decrypt_success: bool | None = None
        if encrypted:
            try:
                decrypt_success = security_check.decrypt_text(encrypted_document) == document.raw_sql
            except ValueError:
                decrypt_success = False

        integrity_verified = hash_matches and (decrypt_success is True)
        details.append(
            SecurityDocumentDetail(
                document_number=index,
                document_title=document.document_title,
                session=document.session,
                dialect=document.dialect,
                source_file=document.source_file,
                encrypted=encrypted,
                integrity_hash_exists=hash_exists,
                decrypt_success=decrypt_success,
                integrity_verified=integrity_verified,
                document_id=str(metadata.get("document_id") or ""),
                collection_name=str(metadata.get("collection_name") or settings.chroma_outputs_collection_name),
                notes=f"dialect={document.dialect}, source={document.source_file}",
            )
        )

    report = build_integrity_report(
        project_name=settings.project_name,
        db_path=settings.chroma_data_dir,
        collection_name=settings.chroma_outputs_collection_name,
        connection_status="connected",
        document_details=details,
    )
    write_report_files(report, settings=settings)
    return report


def ingest_outputs(settings: Settings) -> dict[str, Any]:
    """Ingest outputs JSON files and refresh the integrity report."""
    documents = [
        load_output_document(path, repo_root=ROOT_DIR) for path in iter_output_paths(Path(settings.outputs_dir))
    ]
    ingestable_documents = [doc for doc in documents if doc.description_text and doc.raw_sql]

    service = build_chroma_service(settings)
    added = service.add_documents(ingestable_documents)
    report = generate_integrity_report(settings, service=service)
    return {
        "total_files": len(documents),
        "ingested_files": added,
        "skipped_files": len(documents) - len(ingestable_documents),
        "report_path_json": settings.report_json_path,
        "report_path_md": settings.report_markdown_path,
        "report_total_documents": report.security_status.total_documents,
    }


def build_parser() -> argparse.ArgumentParser:
    """CLI 파서를 생성한다."""
    parser = argparse.ArgumentParser(description="outputs JSON을 Chroma에 적재하고 raw_sql 무결성 리포트를 생성한다.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("ingest", help="outputs JSON을 적재하고 리포트를 갱신한다.")
    subparsers.add_parser("report", help="현재 원문(raw_sql)과 Chroma를 비교해 리포트를 다시 생성한다.")
    return parser


def main() -> None:
    """CLI 엔트리포인트."""
    args = build_parser().parse_args()
    settings = Settings.from_env()

    if args.command == "ingest":
        result = ingest_outputs(settings)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    report = generate_integrity_report(settings)
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
