"""Chroma raw_sql 무결성 검증 리포트 유틸."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field


class SecuritySystemInfo(BaseModel):
    """보안 시스템 정보를 표현한다."""

    security_module: str = Field(default="analytics_agent_core.security_check")
    hash_function: str = Field(default="SHA-256")
    encryption_method: str = Field(default="cryptography.fernet")
    implementation_status: str = Field(default="implemented")


class SecurityDocumentDetail(BaseModel):
    """문서(출력 JSON 1건)별 보안 상태를 표현한다."""

    document_number: int
    document_title: str
    session: str | None = None
    dialect: str | None = None
    source_file: str | None = None
    encrypted: bool = False
    integrity_hash_exists: bool = False
    decrypt_success: bool | None = None
    integrity_verified: bool | None = None
    document_id: str | None = None
    collection_name: str | None = None
    notes: str | None = None


class SecurityStatusSummary(BaseModel):
    """전체 보안 현황 요약을 표현한다."""

    total_documents: int = 0
    encrypted_documents: int = 0
    unencrypted_documents: int = 0
    encryption_rate: float = 0.0
    integrity_verification_success: int = 0
    integrity_verification_failure: int = 0
    integrity_success_rate: float = 0.0


class IntegrityReport(BaseModel):
    """무결성 리포트 전체 스키마."""

    report_title: str
    generated_at: datetime
    project_name: str
    db_path: str
    collection_name: str
    connection_status: str
    security_status: SecurityStatusSummary
    system_info: SecuritySystemInfo
    document_details: list[SecurityDocumentDetail]


def build_integrity_report(
    *,
    project_name: str,
    db_path: str | Path,
    collection_name: str,
    connection_status: str,
    document_details: list[SecurityDocumentDetail],
    report_title: str = "RAG 무결성 검증 리포트",
    generated_at: datetime | None = None,
    system_info: SecuritySystemInfo | None = None,
) -> IntegrityReport:
    """문서 상세 목록을 기반으로 무결성 리포트를 생성한다."""
    security_status = _build_security_status(document_details)
    return IntegrityReport(
        report_title=report_title,
        generated_at=generated_at or datetime.now(),
        project_name=project_name,
        db_path=str(db_path),
        collection_name=collection_name,
        connection_status=connection_status,
        security_status=security_status,
        system_info=system_info or SecuritySystemInfo(),
        document_details=document_details,
    )


def render_integrity_report_markdown(report: IntegrityReport) -> str:
    """무결성 리포트를 사람이 읽기 쉬운 Markdown으로 렌더링한다."""
    status = report.security_status
    system = report.system_info
    lines = [
        f"# {report.report_title}",
        "",
        "## 기본 정보",
        f"- 생성일시: {report.generated_at.isoformat()}",
        f"- 프로젝트명: {report.project_name}",
        f"- DB 경로: {report.db_path}",
        f"- Collection 명: {report.collection_name}",
        f"- 연결 상태: {report.connection_status}",
        "",
        "## 보안 현황",
        f"- 총 저장 문서: {status.total_documents}",
        f"- 암호화된 문서: {status.encrypted_documents}",
        f"- 비암호화 문서: {status.unencrypted_documents}",
        f"- 암호화 적용률: {status.encryption_rate:.2f}%",
        f"- 무결성 검증 성공: {status.integrity_verification_success}",
        f"- 무결성 검증 실패: {status.integrity_verification_failure}",
        f"- 검증 성공률: {status.integrity_success_rate:.2f}%",
        "",
        "## 시스템 정보",
        f"- 보안 모듈: {system.security_module}",
        f"- 해시 함수: {system.hash_function}",
        f"- 암호화 방식: {system.encryption_method}",
        f"- 구현 상태: {system.implementation_status}",
        "",
        "## 문서별 상세 분석",
    ]
    for detail in report.document_details:
        lines.extend(
            [
                f"### 문서 {detail.document_number}",
                f"- doc 제목: {detail.document_title}",
                f"- 세션: {detail.session or '-'}",
                f"- dialect: {detail.dialect or '-'}",
                f"- 원문 파일: {detail.source_file or '-'}",
                f"- 문서 ID: {detail.document_id or '-'}",
                f"- Collection 명: {detail.collection_name or report.collection_name}",
                f"- 암호화 여부: {_format_bool(detail.encrypted)}",
                f"- 무결성 해시 존재: {_format_bool(detail.integrity_hash_exists)}",
                f"- 복호화 성공: {_format_optional_bool(detail.decrypt_success)}",
                f"- 무결성 검증: {_format_optional_bool(detail.integrity_verified)}",
                f"- 비고: {detail.notes or '-'}",
                "",
            ]
        )
    return "\n".join(lines).strip()


def _build_security_status(document_details: list[SecurityDocumentDetail]) -> SecurityStatusSummary:
    """문서 상세 목록으로 현황 요약치를 계산한다."""
    total_documents = len(document_details)
    encrypted_documents = sum(1 for item in document_details if item.encrypted)
    unencrypted_documents = total_documents - encrypted_documents
    verification_success = sum(1 for item in document_details if item.integrity_verified is True)
    verification_failure = sum(1 for item in document_details if item.integrity_verified is False)

    return SecurityStatusSummary(
        total_documents=total_documents,
        encrypted_documents=encrypted_documents,
        unencrypted_documents=unencrypted_documents,
        encryption_rate=_calculate_rate(encrypted_documents, total_documents),
        integrity_verification_success=verification_success,
        integrity_verification_failure=verification_failure,
        integrity_success_rate=_calculate_rate(verification_success, verification_success + verification_failure),
    )


def _calculate_rate(numerator: int, denominator: int) -> float:
    """백분율을 계산한다."""
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100, 2)


def _format_bool(value: bool) -> str:
    """bool을 한국어 문자열로 변환한다."""
    return "예" if value else "아니오"


def _format_optional_bool(value: bool | None) -> str:
    """선택적 bool을 한국어 문자열로 변환한다."""
    if value is None:
        return "미확인"
    return _format_bool(value)
