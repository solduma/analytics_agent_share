import json

from analytics_agent_core import security_check

from db.chromadb.dev.database_service import (
    OutputDocument,
    build_chroma_record,
    load_output_document,
)


def test_load_output_document_reads_expected_fields(tmp_path) -> None:
    output_file = tmp_path / "impala" / "sample_output.json"
    sql_file = tmp_path / "db" / "chromadb" / "data" / "examples" / "impala" / "sample.sql"
    output_file.parent.mkdir(parents=True, exist_ok=True)
    sql_file.parent.mkdir(parents=True, exist_ok=True)
    sql_file.write_text("SELECT 1;", encoding="utf-8")
    output_file.write_text(
        json.dumps(
            {
                "metadata_description": "샘플 설명",
                "extracted_tables": ["orders"],
                "extracted_columns": ["order_id"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    document = load_output_document(output_file, repo_root=tmp_path)

    assert document.source_file == "impala/sample_output.json"
    assert document.dialect == "impala"
    assert document.document_title == "sample"
    assert document.description == "샘플 설명"
    assert document.raw_sql == "SELECT 1;"
    assert document.raw_sql_source == "db/chromadb/data/examples/impala/sample.sql"
    assert document.from_tables == ["orders"]
    assert document.select_columns == ["order_id"]


def test_build_chroma_record_stores_encrypted_raw_sql_and_hash_only() -> None:
    document = OutputDocument(
        source_file="db/chromadb/data/outputs/impala/sample_output.json",
        dialect="impala",
        document_title="sample",
        session=None,
        description="설명 텍스트",
        raw_sql="SELECT * FROM orders;",
        raw_sql_source="db/chromadb/data/examples/impala/sample.sql",
        from_tables=["orders", "customers"],
        select_columns=["order_id", "order_total"],
    )

    document_id, metadata, encrypted_document = build_chroma_record(
        document,
        collection_name="analytics_agent_outputs_rag",
        ingested_at="2026-04-13T10:30:00+00:00",
    )

    assert document_id.startswith("outputs:")
    assert metadata["document_id"] == document_id
    assert metadata["raw_sql_hash"] == security_check.hash_text("SELECT * FROM orders;")
    assert metadata["is_encrypted"] is True
    assert metadata["collection_name"] == "analytics_agent_outputs_rag"
    assert metadata["ingested_at"] == "2026-04-13T10:30:00+00:00"
    assert metadata["from_tables"] == ["orders", "customers"]
    assert metadata["select_columns"] == ["order_id", "order_total"]

    # 정책 확인: description 관련 값은 저장하지 않는다.
    assert "description_hash" not in metadata
    assert "description_encrypted" not in metadata
    assert "raw_sql_encrypted" not in metadata
    assert "SELECT * FROM orders;" not in json.dumps(metadata, ensure_ascii=False)
    assert "설명 텍스트" not in json.dumps(metadata, ensure_ascii=False)

    assert encrypted_document != "SELECT * FROM orders;"
    assert security_check.decrypt_text(encrypted_document) == "SELECT * FROM orders;"
