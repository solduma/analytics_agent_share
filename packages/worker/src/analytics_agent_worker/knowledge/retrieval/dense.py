# 파일 위치: packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py
# 목적: Chroma 기반 dense retriever 생성 로직을 제공한다.

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import chromadb
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings


@dataclass(frozen=True)
class DenseSettings:
    """Dense retrieval에서 사용하는 Chroma/OpenAI 설정 묶음."""

    app_env: str
    chroma_collection_name: str
    chroma_outputs_collection_name: str
    chroma_persist_dir: str
    chroma_host: str
    chroma_port: int
    chroma_ssl: bool
    openai_embedding_model: str

    @classmethod
    def from_env(cls) -> DenseSettings:
        """Read retrieval settings from TOML config. APP_ENV is still read from env for dev/prod switching."""
        from analytics_agent_worker.agent.settings import get_worker_setting_section

        chroma_cfg = get_worker_setting_section("chroma")
        lm_cfg = get_worker_setting_section("lm")
        return cls(
            app_env=os.getenv("APP_ENV", "dev"),
            chroma_collection_name=chroma_cfg.get("collection_name", "analytics_agent_dev_rag"),
            chroma_outputs_collection_name=chroma_cfg.get("outputs_collection_name", "analytics_agent_outputs_rag"),
            chroma_persist_dir=chroma_cfg.get("data_dir", "db/chromadb/dev/.chroma_dev"),
            chroma_host=chroma_cfg.get("host", "127.0.0.1"),
            chroma_port=int(chroma_cfg.get("port", 8011)),
            chroma_ssl=bool(chroma_cfg.get("ssl", False)),
            openai_embedding_model=lm_cfg.get("embedding_model", "text-embedding-3-small"),
        )


def _get_chroma_client(settings: DenseSettings) -> chromadb.ClientAPI:
    """실행 모드에 맞춰 HttpClient 또는 PersistentClient를 반환한다."""
    if settings.app_env == "dev":
        return chromadb.PersistentClient(path=settings.chroma_persist_dir)
    return chromadb.HttpClient(
        host=settings.chroma_host,
        port=settings.chroma_port,
        ssl=settings.chroma_ssl,
    )


@lru_cache(maxsize=1)
def _get_sql_reference_vectorstore() -> Chroma:
    """Build and cache a vectorstore for the legacy SQL reference collection."""
    settings = DenseSettings.from_env()
    client = _get_chroma_client(settings)
    embeddings = OpenAIEmbeddings(model=settings.openai_embedding_model)
    return Chroma(
        client=client,
        collection_name=settings.chroma_collection_name,
        embedding_function=embeddings,
    )


@lru_cache(maxsize=1)
def get_sql_reference_dense_retriever():
    """Load and cache the Chroma-backed dense retriever for SQL references."""
    vectorstore = _get_sql_reference_vectorstore()

    # Chroma에는 registry 공통 metadata와 chunk metadata가 합쳐져 들어간다.
    # 현재 SQL reference 검색은 컬렉션 안에서 해당 지식 문서로 안정적으로 좁히기 위해
    # scalar metadata만 filter에 사용한다.
    metadata_filter = {
        "doc_id": "auto-sales-sql-rag-001",
        "domain": "automotive_sales",
        "subdomain": "sql_rag_knowledge",
        "knowledge_type": "sql_reference",
        "language": "ko",
    }

    return vectorstore.as_retriever(
        search_type="similarity",
        search_kwargs={
            "k": 4,
            "filter": metadata_filter,
        },
    )


@lru_cache(maxsize=1)
def _get_outputs_vectorstore() -> Chroma:
    """Build and cache a Chroma vectorstore for outputs collection retrieval."""
    settings = DenseSettings.from_env()
    client = _get_chroma_client(settings)
    embeddings = OpenAIEmbeddings(model=settings.openai_embedding_model)
    return Chroma(
        client=client,
        collection_name=settings.chroma_outputs_collection_name,
        embedding_function=embeddings,
    )


def get_outputs_dense_retriever(k: int = 4, metadata_filter: dict[str, Any] | None = None):
    """Return an outputs retriever that searches encrypted raw SQL records by description embeddings."""
    normalized_k = max(1, int(k))
    vectorstore = _get_outputs_vectorstore()
    search_kwargs: dict[str, Any] = {"k": normalized_k}
    if metadata_filter:
        search_kwargs["filter"] = metadata_filter
    return vectorstore.as_retriever(
        search_type="similarity",
        search_kwargs=search_kwargs,
    )


def retrieve_outputs_encrypted_documents(
    query_text: str,
    k: int = 4,
    metadata_filter: dict[str, Any] | None = None,
) -> list[Document]:
    """Retrieve encrypted output documents for a user query from the outputs collection."""
    normalized_query = str(query_text or "").strip()
    if not normalized_query:
        return []

    retriever = get_outputs_dense_retriever(k=k, metadata_filter=metadata_filter)
    documents = retriever.invoke(normalized_query)
    return list(documents or [])


def retrieve_outputs_encrypted_documents_with_scores(
    query_text: str,
    k: int = 4,
    metadata_filter: dict[str, Any] | None = None,
) -> list[tuple[Document, float]]:
    """Retrieve encrypted output documents with normalized relevance scores."""
    normalized_query = str(query_text or "").strip()
    if not normalized_query:
        return []

    vectorstore = _get_outputs_vectorstore()
    query_kwargs: dict[str, Any] = {
        "query": normalized_query,
        "k": max(1, int(k)),
    }
    if metadata_filter:
        query_kwargs["filter"] = metadata_filter

    results = vectorstore.similarity_search_with_relevance_scores(**query_kwargs)
    return [
        (
            document,
            float(score),
        )
        for document, score in list(results or [])
        if isinstance(document, Document)
    ]
