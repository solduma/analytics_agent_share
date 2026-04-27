# Security Check 가이드: RAG/Memory 보안 설계 상세

## 1. 개요

이 문서는 [`packages/core/src/analytics_agent_core/security_check.py`](packages/core/src/analytics_agent_core/security_check.py) 기반으로,

1. 현재 RAG에서의 보안 처리(문서 저장시/검색시)
2. Memory에서 적용할 보안 처리(히스토리 세션 저장시/검색시)
3. SHA-256, 암호화/복호화, 무결성 검증 리포트

를 한 번에 정리한다.

이 모듈의 역할은 크게 두 가지다.

- 기밀성: 평문 노출 방지 (`encrypt_text`, `decrypt_text`)
- 무결성: 저장/조회 데이터 변조 탐지 (`hash_text`, `verify_integrity`)

## 2. 파일 구성

### 2.1 Core 보안 모듈

- [`packages/core/src/analytics_agent_core/security_check.py`](packages/core/src/analytics_agent_core/security_check.py)
  - SHA-256 해시
  - Fernet 암복호화
  - 키 로딩(인자 -> 환경변수 -> 키 파일) 및 자동 생성

### 2.2 RAG 적재/조회/리포트

- [`db/chromadb/dev/database_service.py`](db/chromadb/dev/database_service.py)
  - outputs JSON 적재
  - raw SQL 암호화 저장
  - raw SQL 해시 저장
  - 무결성 리포트 생성
- [`packages/worker/src/analytics_agent_worker/tools/rag_tool.py`](packages/worker/src/analytics_agent_worker/tools/rag_tool.py)
  - 검색 결과 복호화 + 해시 검증 후 통과 데이터만 반환
- [`packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py`](packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py)
  - outputs collection dense retrieval
- [`db/chromadb/security_report.py`](db/chromadb/security_report.py)
  - 무결성 리포트 스키마/렌더링

### 2.3 Memory(히스토리) 관련 현재 경로

- [`packages/worker/src/analytics_agent_worker/tools/chainlit_store.py`](packages/worker/src/analytics_agent_worker/tools/chainlit_store.py)
  - 히스토리 저장/조회(SQLite)
- [`packages/worker/src/analytics_agent_worker/agent/nodes/history_loader.py`](packages/worker/src/analytics_agent_worker/agent/nodes/history_loader.py)
  - 조회된 히스토리를 그래프 state로 적재

## 3. 보안 기능 상세

### 3.1 SHA-256이란?

`SHA-256`은 "해시 함수"다. 암호화와 다르다.

- 해시: 원문 -> 고정 길이 fingerprint(단방향)
- 암호화: 원문 -> 암호문(복호화 가능)

즉, `SHA-256` 자체는 복호화가 불가능하므로 "무결성 확인용"으로 사용한다.

### 3.2 저장 시 암호화 + 해시를 같이 쓰는 이유

저장 단계에서 둘을 함께 쓰는 이유:

1. 암호화(`encrypt_text`)는 평문 유출 방지
2. 해시(`hash_text`)는 조회 후 원문 일치성 검증

둘 중 하나만 쓰면 생기는 한계:

- 암호화만 사용: 데이터가 손상/변조돼도 탐지가 어려울 수 있음
- 해시만 사용: 평문 유출 위험이 남음

### 3.3 `security_check.py` 함수별 로직

#### `hash_text(text)`

1. 문자열 타입 검증
2. UTF-8 인코딩
3. SHA-256 hex 반환

#### `verify_integrity(text, hash_value)`

1. `hash_text(text)` 재계산
2. `hmac.compare_digest`로 안전 비교

#### `encrypt_text(text, key=None)`

1. 키 확보 (`key` 인자 -> env -> key file)
2. Fernet 인스턴스 생성
3. 평문 암호화 후 문자열 반환

#### `decrypt_text(encrypted_text, key=None)`

1. 동일 방식으로 키 확보
2. 암호문 복호화
3. 실패 시 `ValueError` 발생

### 3.4 키 관리 로직

키 우선순위:

1. 함수 인자로 전달된 키
2. `ANALYTICS_AGENT_ENCRYPTION_KEY` 환경변수
3. 키 파일(`fernet.key`)

보안 디렉터리:

- 기본: `packages/core/.analytics_agent_security/`
- 오버라이드: `ANALYTICS_AGENT_SECURITY_DIR`

키 파일이 없으면 자동 생성되며 가능한 환경에서 `chmod 600` 적용한다.

## 4. 구현 방식: RAG

## 4.1 RAG (문서 저장시)

기준 파일: [`db/chromadb/dev/database_service.py`](db/chromadb/dev/database_service.py)

`build_chroma_record` 중심 저장 흐름:

1. `raw_sql` 존재 확인
2. `raw_sql_hash = hash_text(raw_sql)`
3. `encrypted_raw_sql = encrypt_text(raw_sql)`
4. deterministic `document_id` 생성
5. metadata 작성

저장 정책(중요):

- 임베딩 입력: `metadata_description` 평문
- Chroma `documents`: `raw_sql` 암호문만 저장
- Chroma `metadatas`: `raw_sql_hash` 포함 보안 메타데이터 저장
- 저장 금지: `raw_sql` 평문

## 4.2 RAG (문서 검색시)

기준 파일:

- [`packages/worker/src/analytics_agent_worker/tools/rag_tool.py`](packages/worker/src/analytics_agent_worker/tools/rag_tool.py)
- [`packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py`](packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py)

`retrieve_related_raw_sql` 흐름:

1. query로 outputs collection dense 검색
2. 검색 결과 `document.page_content`(암호문) 추출
3. `decrypt_text`로 복호화
4. metadata의 `raw_sql_hash`와 `verify_integrity` 수행
5. 통과한 SQL만 dedup 후 반환

스킵 기준:

- 빈 query
- 검색 결과 없음
- 암호문 없음
- `raw_sql_hash` 없음
- 복호화 실패
- 해시 불일치

## 5. 구현 방식: 메모리

현재 상태:

- [`chainlit_store.py`](packages/worker/src/analytics_agent_worker/tools/chainlit_store.py) 경로는 평문 저장/조회
- 아래는 "적용 권장 설계"다.

## 5.1 메모리 (히스토리 세션 저장시)

적용 권장 지점:

- `_insert_step`에 들어가기 직전 또는 내부

권장 저장 흐름:

1. 저장 대상 텍스트 정규화
2. `ciphertext = encrypt_text(plain_text)`
3. `content_hash = hash_text(plain_text)`
4. DB 본문 컬럼에는 `ciphertext` 저장
5. DB metadata 컬럼에는 `content_hash`, `is_encrypted`, `cipher_version` 저장

권장 metadata 예시:

```json
{
  "is_encrypted": true,
  "cipher_version": "fernet-v1",
  "content_hash": "2f54...sha256...",
  "hash_function": "SHA-256"
}
```

## 5.2 메모리 (히스토리 세션 검색시)

적용 권장 지점:

- `_load_history_rows`에서 row -> message 변환 직전

권장 조회 흐름:

1. 암호문 읽기
2. `plain_text = decrypt_text(ciphertext)`
3. `verify_integrity(plain_text, content_hash)` 검증
4. 성공 데이터만 `history_messages`로 전달
5. 실패 데이터는 스킵 + 경고 로그 기록

실패 처리 원칙:

- fail-safe: 실패 시 "사용하지 않음"이 기본
- 오류 유형을 분리해 로그화
  - `decrypt_error`
  - `integrity_mismatch`

## 6. 무결성 검증 체크 리포트 생성

기준 파일:

- [`db/chromadb/dev/database_service.py`](db/chromadb/dev/database_service.py)
- [`db/chromadb/security_report.py`](db/chromadb/security_report.py)
- [`db/chromadb/README.md`](db/chromadb/README.md)

실행:

```bash
python3 db/chromadb/dev/database_service.py ingest
python3 db/chromadb/dev/database_service.py report
```

생성 파일:

- `db/chromadb/dev/integrity_report.latest.json`
- `db/chromadb/dev/integrity_report.latest.md`

리포트에서 확인하는 핵심 결과:

- `encrypted_documents`: 암호화 적용 문서 수
- `unencrypted_documents`: 비암호화 문서 수
- `integrity_verification_success`: 해시/복호화 검증 성공 수
- `integrity_verification_failure`: 실패 수
- `integrity_success_rate`: 성공률

해석 기준:

1. `unencrypted_documents > 0`이면 저장 정책 위반 가능성 점검
2. `integrity_verification_failure > 0`이면 키/데이터 변조/적재 불일치 점검
3. 실패 항목별 `notes`, `source_file`, `document_id`로 재처리 대상 확정

## 7. 암호화/복호화 코드 예시

## 7.1 최소 단위 사용 예시

```python
from analytics_agent_core import security_check

plain_text = "SELECT * FROM orders;"

# 저장 시
ciphertext = security_check.encrypt_text(plain_text)
content_hash = security_check.hash_text(plain_text)

# 조회 시
decrypted = security_check.decrypt_text(ciphertext)
is_valid = security_check.verify_integrity(decrypted, content_hash)

if not is_valid:
    raise ValueError("무결성 검증 실패")
```

## 7.2 저장/조회 래퍼 예시 (RAG/Memory 공통 패턴)

```python
from analytics_agent_core import security_check


def secure_store_payload(plain_text: str) -> dict[str, str]:
    return {
        "ciphertext": security_check.encrypt_text(plain_text),
        "content_hash": security_check.hash_text(plain_text),
        "hash_function": "SHA-256",
        "cipher_version": "fernet-v1",
    }


def secure_load_payload(ciphertext: str, content_hash: str) -> str | None:
    try:
        plain_text = security_check.decrypt_text(ciphertext)
    except ValueError:
        return None

    if not security_check.verify_integrity(plain_text, content_hash):
        return None
    return plain_text
```

## 8. 테스트 기준

현재 테스트:

- [`tests/unit/test_security_check.py`](tests/unit/test_security_check.py)
- [`tests/unit/test_rag_tool.py`](tests/unit/test_rag_tool.py)

메모리 적용 시 추가 권장 테스트:

1. 히스토리 저장 시 평문 미저장 검증
2. 조회 시 복호화 실패 항목 스킵 검증
3. 조회 시 해시 mismatch 항목 스킵 검증
4. 키 불일치 환경에서 안전 실패 검증

## 9. 요약

- `security_check`는 "암호화 + 해시 검증" 공통 보안 계층이다.
- RAG(outputs SQL) 경로는 이미 저장/검색/리포트까지 보안 처리가 연결되어 있다.
- Memory(히스토리)도 같은 패턴으로 맞추면, 평문 유출 방지와 무결성 검증을 동일 기준으로 운영할 수 있다.
