from datetime import datetime

from db.chromadb.security_report import (
    SecurityDocumentDetail,
    build_integrity_report,
    render_integrity_report_markdown,
)


def test_build_integrity_report_aggregates_security_status() -> None:
    report = build_integrity_report(
        project_name="sales-rag",
        db_path="db/chroma.sqlite3",
        collection_name="sales_docs",
        connection_status="connected",
        generated_at=datetime(2026, 4, 13, 10, 30, 0),
        document_details=[
            SecurityDocumentDetail(
                document_number=1,
                document_title="4월 매출 보고서",
                session="session-a",
                dialect="impala",
                source_file="db/chromadb/data/outputs/impala/report.json",
                encrypted=True,
                integrity_hash_exists=True,
                decrypt_success=True,
                integrity_verified=True,
            ),
            SecurityDocumentDetail(
                document_number=2,
                document_title="5월 매출 보고서",
                session="session-b",
                dialect="sybase",
                source_file="db/chromadb/data/outputs/sybase/report.json",
                encrypted=False,
                integrity_hash_exists=True,
                decrypt_success=None,
                integrity_verified=False,
            ),
        ],
    )

    assert report.security_status.total_documents == 2
    assert report.security_status.encrypted_documents == 1
    assert report.security_status.unencrypted_documents == 1
    assert report.security_status.encryption_rate == 50.0
    assert report.security_status.integrity_verification_success == 1
    assert report.security_status.integrity_verification_failure == 1
    assert report.security_status.integrity_success_rate == 50.0


def test_render_integrity_report_markdown_includes_requested_sections() -> None:
    report = build_integrity_report(
        project_name="sales-rag",
        db_path="db/chroma.sqlite3",
        collection_name="sales_docs",
        connection_status="connected",
        generated_at=datetime(2026, 4, 13, 10, 30, 0),
        document_details=[
            SecurityDocumentDetail(
                document_number=1,
                document_title="4월 매출 보고서",
                session="session-a",
                dialect="impala",
                source_file="db/chromadb/data/outputs/impala/report.json",
                encrypted=True,
                integrity_hash_exists=True,
                decrypt_success=True,
                integrity_verified=True,
                document_id="doc-001",
                notes="정상 저장",
            )
        ],
    )

    markdown = render_integrity_report_markdown(report)

    assert "# RAG 무결성 검증 리포트" in markdown
    assert "## 보안 현황" in markdown
    assert "- 총 저장 문서: 1" in markdown
    assert "## 시스템 정보" in markdown
    assert "- 해시 함수: SHA-256" in markdown
    assert "## 문서별 상세 분석" in markdown
    assert "### 문서 1" in markdown
    assert "- doc 제목: 4월 매출 보고서" in markdown
    assert "- dialect: impala" in markdown
    assert "- 원문 파일: db/chromadb/data/outputs/impala/report.json" in markdown
