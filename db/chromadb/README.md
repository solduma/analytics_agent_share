# Chroma 운영 가이드 (통합본)

이 문서는 `db/chromadb` 관련 실행/적재/리포트 정책을 한 곳에서 설명한다.
`db/chromadb/dev/README.md`는 제거되었고, 본 문서만 기준으로 사용한다.

## 1. 역할 정리

- `db/chromadb/run_chroma_api.sh`
  - Chroma HTTP 서버 실행 스크립트
- `db/chromadb/dev/chroma_dev_tool.py`
  - worker/retrieval 용 Chroma 연결 설정 유틸(설치 도구 아님)
- `db/chromadb/dev/database_service.py`
  - outputs JSON 적재 + 무결성 리포트 생성 단일 CLI
- `db/chromadb/security_report.py`
  - 리포트 모델/렌더링 공용 모듈

## 2. 기본 실행 값

- `CHROMA_HOST=127.0.0.1`
- `CHROMA_PORT=8011`
- `CHROMA_DATA_DIR=db/chromadb/dev/.chroma_dev`
- `CHROMA_OUTPUTS_COLLECTION_NAME=analytics_agent_outputs_rag`
- `OPENAI_EMBEDDING_MODEL=text-embedding-3-small`

`run_chroma_api.sh` 기본 실행은 아래와 동일하다.

```bash
chroma run --host 127.0.0.1 --port 8011 --path ./db/chromadb/dev/.chroma_dev
```

## 3. 서버 실행

```bash
./db/chromadb/run_chroma_api.sh
```

다른 값으로 실행하려면:

```bash
CHROMA_HOST=0.0.0.0 CHROMA_PORT=8011 CHROMA_DATA_DIR=./db/chromadb/dev/.chroma_dev ./db/chromadb/run_chroma_api.sh
```

## 4. Outputs 적재/리포트 CLI

공식 CLI는 `database_service.py`만 사용한다.

```bash
python3 db/chromadb/dev/database_service.py ingest
python3 db/chromadb/dev/database_service.py report
```

생성 파일:

- `db/chromadb/dev/integrity_report.latest.json`
- `db/chromadb/dev/integrity_report.latest.md`

## 5. 저장 정책(중요)

- 임베딩 입력: `metadata_description` 평문
- Chroma `documents`: `raw_sql` 암호문(Fernet)
- Chroma `metadatas`: `raw_sql_hash` 중심 보안/운영 메타데이터
- Chroma 저장 금지:
  - `metadata_description` 평문/해시/암호문
  - `raw_sql` 평문

즉, 검색 품질은 description 임베딩으로 확보하고,
실제 document 저장은 raw_sql 암호문으로만 유지한다.

## 6. 무결성 검증 기준

리포트 검증은 description이 아니라 raw_sql 기준이다.

1. 원문 SQL(`db/chromadb/data/examples/.../*.sql`) 읽기
2. `raw_sql_hash`와 재해시 비교
3. Chroma `documents` 암호문 복호화 후 원문 SQL과 비교
4. 성공/실패를 리포트에 집계

raw SQL 파일이 누락된 항목은 ingest에서 스킵되고 리포트 실패 항목으로 기록된다.

## 7. 데이터 경로

- outputs 원문 JSON:
  - `db/chromadb/data/outputs/**/*.json`
- raw SQL 원문:
  - `db/chromadb/data/examples/<dialect>/*.sql`
- Chroma 영속 저장소:
  - `db/chromadb/dev/.chroma_dev`

주의: `.chroma_dev`는 SQL 테이블 디렉터리가 아니라 Chroma 내부 영속 저장소다.
