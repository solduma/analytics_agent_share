from analytics_agent_core import security_check
from analytics_agent_worker.tools.rag_tool import (
    retrieve_related_raw_sql,
    retrieve_related_raw_sql_tool,
    retrieve_related_raw_sql_with_scores,
)
from langchain_core.documents import Document


def _build_encrypted_document(raw_sql: str) -> Document:
    encrypted = security_check.encrypt_text(raw_sql)
    hashed = security_check.hash_text(raw_sql)
    return Document(page_content=encrypted, metadata={"raw_sql_hash": hashed})


def test_retrieve_related_raw_sql_returns_decrypted_sql_on_valid_hash(monkeypatch) -> None:
    raw_sql = "SELECT * FROM orders;"
    docs_with_scores = [(_build_encrypted_document(raw_sql), 0.94)]
    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        lambda query_text, k=4, metadata_filter=None: docs_with_scores,
    )

    assert retrieve_related_raw_sql(query_text="주문 조회 SQL 찾아줘", k=3) == [raw_sql]


def test_retrieve_related_raw_sql_with_scores_returns_rank_and_similarity(monkeypatch) -> None:
    raw_sql = "SELECT user_id FROM users;"
    docs_with_scores = [(_build_encrypted_document(raw_sql), 0.87)]
    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        lambda query_text, k=4, metadata_filter=None: docs_with_scores,
    )

    items, fallback_used = retrieve_related_raw_sql_with_scores(query_text="유저 관련 SQL", k=2)

    assert fallback_used is False
    assert items == [
        {
            "content": raw_sql,
            "similarity_score": 0.87,
            "rank": 1,
        }
    ]


def test_retrieve_related_raw_sql_with_scores_skips_invalid_encrypted_document(monkeypatch) -> None:
    raw_sql = "SELECT total_amount FROM sales_data;"
    docs_with_scores = [
        (Document(page_content="invalid-token", metadata={"raw_sql_hash": "x"}), 0.99),
        (_build_encrypted_document(raw_sql), 0.75),
    ]
    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        lambda query_text, k=4, metadata_filter=None: docs_with_scores,
    )

    items, _fallback_used = retrieve_related_raw_sql_with_scores(query_text="매출 조회")

    assert [item["content"] for item in items] == [raw_sql]


def test_retrieve_related_raw_sql_with_scores_skips_hash_mismatch(monkeypatch) -> None:
    raw_sql = "SELECT * FROM products;"
    encrypted = security_check.encrypt_text(raw_sql)
    wrong_hash = security_check.hash_text("SELECT * FROM products LIMIT 1;")

    docs_with_scores = [(Document(page_content=encrypted, metadata={"raw_sql_hash": wrong_hash}), 0.88)]
    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        lambda query_text, k=4, metadata_filter=None: docs_with_scores,
    )

    items, _fallback_used = retrieve_related_raw_sql_with_scores(query_text="상품 조회 SQL", k=5)

    assert items == []


def test_retrieve_related_raw_sql_returns_empty_for_blank_query(monkeypatch) -> None:
    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        lambda query_text, k=4, metadata_filter=None: [(_build_encrypted_document("SELECT 1"), 0.9)],
    )

    assert retrieve_related_raw_sql(query_text="   ") == []
    assert retrieve_related_raw_sql_with_scores(query_text="   ") == ([], False)


def test_retrieve_related_raw_sql_defaults_k_to_three(monkeypatch) -> None:
    captured: dict[str, int] = {}

    def _retrieve(query_text, k=4, metadata_filter=None):
        captured["k"] = int(k)
        return []

    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        _retrieve,
    )

    retrieve_related_raw_sql(query_text="기본값 확인")
    assert captured["k"] == 3


def test_retrieve_related_raw_sql_returns_empty_when_retrieval_raises(monkeypatch) -> None:
    def _raise(*_args, **_kwargs):
        raise ValueError("Could not connect to a Chroma server. Are you sure it is running?")

    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        _raise,
    )

    assert retrieve_related_raw_sql(query_text="매출액 집계 SQL 템플릿") == []
    assert retrieve_related_raw_sql_with_scores(query_text="매출액 집계 SQL 템플릿") == ([], False)


def test_retrieve_related_raw_sql_tool_wrapper_returns_sql_list(monkeypatch) -> None:
    raw_sql = "SELECT 1;"
    docs_with_scores = [(_build_encrypted_document(raw_sql), 0.91)]
    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        lambda query_text, k=4, metadata_filter=None: docs_with_scores,
    )

    assert retrieve_related_raw_sql_tool.invoke({"query_text": "간단 SQL", "k": 1}) == [raw_sql]


def test_retrieve_related_raw_sql_falls_back_to_unfiltered_search_when_filtered_results_empty(monkeypatch) -> None:
    raw_sql = "SELECT customer_id FROM sales_data;"
    docs_with_scores = [(_build_encrypted_document(raw_sql), 0.83)]
    calls: list[dict | None] = []

    def _retrieve(query_text, k=4, metadata_filter=None):
        calls.append(metadata_filter)
        if metadata_filter is not None:
            return []
        return docs_with_scores

    monkeypatch.setattr(
        "analytics_agent_worker.tools.rag_tool.retrieve_outputs_encrypted_documents_with_scores",
        _retrieve,
    )

    items, fallback_used = retrieve_related_raw_sql_with_scores(
        query_text="고객 매출 SQL",
        k=2,
        from_tables=["sales_data"],
        select_columns=["customer_id"],
    )

    assert fallback_used is True
    assert [item["content"] for item in items] == [raw_sql]
    assert len(calls) == 2
    assert calls[0] == {
        "$and": [
            {"from_tables": {"$contains": "sales_data"}},
            {"select_columns": {"$contains": "customer_id"}},
        ]
    }
    assert calls[1] is None
