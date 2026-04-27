"""암호화된 Chroma outputs를 조회해 raw SQL을 복호화/검증 후 반환하는 도구."""

from __future__ import annotations

import logging
import math
from typing import Any, TypedDict

from analytics_agent_core import security_check
from langchain_core.tools import tool

from analytics_agent_worker.knowledge.retrieval.dense import (
    retrieve_outputs_encrypted_documents_with_scores,
)

LOGGER = logging.getLogger(__name__)


class RetrievedRawSqlItem(TypedDict):
    """RAG에서 조회/검증된 SQL 항목."""

    content: str
    similarity_score: float
    rank: int


def _normalize_string_list(values: list[str] | None) -> list[str]:
    """필터 목록을 정규화하고 중복을 제거한다."""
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


def _build_outputs_metadata_filter(
    *,
    from_tables: list[str] | None,
    select_columns: list[str] | None,
) -> dict[str, object] | None:
    """from_tables/select_columns 기준으로 Chroma where 필터를 생성한다."""
    normalized_tables = _normalize_string_list(from_tables)
    normalized_columns = _normalize_string_list(select_columns)

    groups: list[dict[str, Any]] = []
    if normalized_tables:
        table_clauses = [{"from_tables": {"$contains": value}} for value in normalized_tables]
        groups.append({"$or": table_clauses} if len(table_clauses) > 1 else table_clauses[0])

    if normalized_columns:
        column_clauses = [{"select_columns": {"$contains": value}} for value in normalized_columns]
        groups.append({"$or": column_clauses} if len(column_clauses) > 1 else column_clauses[0])

    if not groups:
        return None
    if len(groups) == 1:
        return groups[0]
    return {"$and": groups}


def _normalize_similarity_score(value: Any) -> float:
    """Relevance score를 0~1 범위로 정규화한다."""
    try:
        score = float(value)
    except TypeError, ValueError:
        return 0.0
    if math.isnan(score) or math.isinf(score):
        return 0.0
    return max(0.0, min(1.0, score))


def _retrieve_encrypted_docs_with_scores(
    *,
    query_text: str,
    k: int,
    metadata_filter: dict[str, object] | None,
) -> tuple[list[tuple[Any, float]], bool]:
    """Metadata filter 우선 검색 후 필요 시 무필터 fallback으로 조회한다."""
    fallback_used = False
    try:
        encrypted_docs = retrieve_outputs_encrypted_documents_with_scores(
            query_text,
            k=max(1, int(k)),
            metadata_filter=metadata_filter,
        )
    except Exception:
        LOGGER.warning("retrieve_related_raw_sql skipped due to retrieval backend error", exc_info=True)
        return [], fallback_used

    if encrypted_docs or metadata_filter is None:
        return encrypted_docs, fallback_used

    fallback_used = True
    try:
        fallback_docs = retrieve_outputs_encrypted_documents_with_scores(
            query_text,
            k=max(1, int(k)),
            metadata_filter=None,
        )
    except Exception:
        LOGGER.warning("retrieve_related_raw_sql fallback skipped due to retrieval backend error", exc_info=True)
        return [], fallback_used
    return fallback_docs, fallback_used


def retrieve_related_raw_sql_with_scores(
    *,
    query_text: str,
    k: int = 3,
    from_tables: list[str] | None = None,
    select_columns: list[str] | None = None,
) -> tuple[list[RetrievedRawSqlItem], bool]:
    """질의문 기반으로 관련 raw SQL을 점수와 함께 안전하게 가져온다."""
    normalized_text = str(query_text or "").strip()
    if not normalized_text:
        return [], False

    metadata_filter = _build_outputs_metadata_filter(
        from_tables=from_tables,
        select_columns=select_columns,
    )
    encrypted_docs_with_scores, fallback_used = _retrieve_encrypted_docs_with_scores(
        query_text=normalized_text,
        k=k,
        metadata_filter=metadata_filter,
    )
    if not encrypted_docs_with_scores:
        return [], fallback_used

    raw_sql_list: list[RetrievedRawSqlItem] = []
    seen: set[str] = set()

    for document, score in encrypted_docs_with_scores:
        encrypted_raw_sql = str(getattr(document, "page_content", "") or "").strip()
        if not encrypted_raw_sql:
            continue

        metadata = dict(getattr(document, "metadata", {}) or {})
        raw_sql_hash = str(metadata.get("raw_sql_hash", "")).strip()
        if not raw_sql_hash:
            continue

        try:
            decrypted_raw_sql = security_check.decrypt_text(encrypted_raw_sql)
        except ValueError:
            continue

        if not security_check.verify_integrity(decrypted_raw_sql, raw_sql_hash):
            continue
        if decrypted_raw_sql in seen:
            continue

        seen.add(decrypted_raw_sql)
        raw_sql_list.append(
            {
                "content": decrypted_raw_sql,
                "similarity_score": _normalize_similarity_score(score),
                "rank": len(raw_sql_list) + 1,
            }
        )

    return raw_sql_list, fallback_used


def retrieve_related_raw_sql(
    query_text: str,
    k: int = 3,
    from_tables: list[str] | None = None,
    select_columns: list[str] | None = None,
) -> list[str]:
    """질의문 기반으로 관련 raw SQL을 안전하게 가져온다.

    처리 흐름:
    1. 질의문으로 outputs 컬렉션을 임베딩 검색한다.
    2. 검색 결과의 `documents`(암호문 raw_sql)를 복호화한다.
    3. metadata의 `raw_sql_hash`와 복호화 결과를 비교해 무결성을 검증한다.
    4. 검증에 성공한 raw_sql만 반환한다.

    스킵 기준:
    - 질의문이 비어 있음
    - 검색 결과 없음
    - 암호문이 비어 있음
    - `raw_sql_hash`가 없음
    - 복호화 실패(ValueError)
    - 해시 검증 실패
    """
    items, _fallback_used = retrieve_related_raw_sql_with_scores(
        query_text=query_text,
        k=k,
        from_tables=from_tables,
        select_columns=select_columns,
    )
    return [item["content"] for item in items]


@tool("retrieve_related_raw_sql")
def retrieve_related_raw_sql_tool(
    query_text: str = "",
    k: int = 3,
    from_tables: list[str] | None = None,
    select_columns: list[str] | None = None,
) -> list[str]:
    """Use this tool to retrieve example SQL queries relevant to the user request.

    Call this tool when:
    - you need reference SQL examples
    - you are generating SQL and want similar patterns
    - table/column usage is unclear

    Do NOT call this tool if:
    - the query is not related to SQL generation

    Returns:
    - a list of validated raw SQL queries

    """
    normalized_query_text = str(query_text or "").strip()
    return retrieve_related_raw_sql(
        query_text=normalized_query_text,
        k=k,
        from_tables=from_tables,
        select_columns=select_columns,
    )
