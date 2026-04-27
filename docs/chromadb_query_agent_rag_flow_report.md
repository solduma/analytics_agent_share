# ChromaDB 적재/임베딩/Query Agent RAG 흐름 보고서

## 요약
- 이 기능은 “예전에 검증된 SQL 예시를 찾아서, 지금 질문 답변에 참고하는 시스템”이다.
- 저장 단계에서는
  - 설명문(무엇을 하는 SQL인지)으로 검색용 색인(임베딩)을 만들고,
  - 실제 SQL 원문은 그대로 두지 않고 암호화해서 저장한다.
- 검색 단계에서는
  - 사용자가 요청한 내용에서 핵심 키워드(질문 문구, 테이블명, 컬럼명)를 뽑아
  - 가장 유사한 SQL 예시를 찾아온다.
  - 테이블/컬럼 조건으로 먼저 좁혀 검색하고, 결과가 없으면 조건을 풀어서 한 번 더 찾는다.
- 안전성은
  - 꺼낸 SQL을 복호화한 뒤,
  - 저장 당시 해시값과 일치하는지 다시 검사해서
  - 검증된 SQL만 사용한다.
- 화면(UI)에서는
  - 답변 본문이 먼저 스트리밍으로 보이고,
  - 이어서 “어떤 조건으로 어떤 참고 SQL을 찾았는지”가 참고 섹션으로 추가 표시된다.
- 즉, 이 구조의 목적은 “모델이 아무 SQL이나 만드는 것”을 줄이고, “기존 검증 SQL을 근거로 더 안정적인 답변”을 하게 하는 것이다.

## 1) 문서 목적
- 현재 코드 기준(이 저장소 `HEAD`)으로 Query RAG의 기준 흐름을 정리한다.
- 특히 아래 3가지를 명확히 설명한다.
  - ChromaDB 적재(무엇을 임베딩하고 무엇을 저장하는지)
  - metadata filter가 어디서 만들어지고 어떻게 적용되는지
  - query 결과가 API/UI에서 어떻게 표시되는지
- `auth_check` 상세 로직은 범위에서 제외한다.

## 2) 핵심 결론
- Query RAG는 `analytics_agent_outputs_rag` 컬렉션을 사용한다.
- 오프라인 적재 임베딩 입력은 `metadata_description` 평문이다.
- Chroma `documents`에는 평문 SQL이 아니라 **암호화된 raw SQL**만 저장한다.
- 런타임에서 `query_agent`는 LLM tool-calling 루프를 돌리지 않고, 노드 코드에서 `retrieve_related_raw_sql_with_scores()`를 **직접 호출**한다.
- metadata filter는 현재 `from_tables`, `select_columns`만 사용한다. (`filters` 필드는 현재 미사용)

## 3) 전체 구조(요약)

```mermaid
flowchart LR
    A[outputs JSON + examples SQL] --> B[database_service ingest]
    B --> C[OpenAI Embedding: metadata_description]
    C --> D[Chroma outputs collection]
    D --> E[query_agent direct call -> rag_tool]
    E --> F[dense retrieval similarity search]
    F --> G[encrypted raw_sql docs + metadata]
    G --> H[decrypt + hash verify + dedupe]
    H --> I[query_artifact + LLM summary]
    I --> J[SSE token/query event -> UI]
```

## 4) 오프라인 적재 흐름 (DB 적재)

### 4.1 입력 소스
- 출력 JSON: `db/chromadb/data/outputs/<dialect>/*_output.json`
- 원문 SQL: `db/chromadb/data/examples/<dialect>/<same_base_name>.sql`
- 매핑 함수: `load_raw_sql_for_output()`
  - `*_output.json` -> `*.sql`
  - SQL 누락/빈 파일이면 해당 문서는 ingest 제외

관련 코드:
- `db/chromadb/dev/database_service.py`
  - `iter_output_paths`
  - `load_raw_sql_for_output`
  - `load_output_document`

### 4.2 OutputDocument 정규화
`load_output_document()`가 아래를 채운다.
- `description` <- `metadata_description`
- `from_tables` <- `extracted_tables` (중복 제거)
- `select_columns` <- `extracted_columns` (중복 제거)
- `raw_sql` <- examples SQL 파일

ingest 대상 조건:
- `description_text` 존재
- `raw_sql` 존재

### 4.3 임베딩 생성
- `ChromaService.add_documents()`에서 배치 처리
- `descriptions = [doc.description_text]`
- `OpenAIEmbeddingService.embed_texts(descriptions)` 호출
- 기본 모델: `text-embedding-3-small`

관련 코드:
- `db/chromadb/dev/database_service.py`
  - `OpenAIEmbeddingService`
  - `ChromaService.add_documents`
- `packages/worker/pyproject.toml`
  - `[tool.analytics_agent.lm].embedding_model`

### 4.4 Chroma 저장 스키마
`build_chroma_record()` 기준:
- `id`: `outputs:<raw_sql_hash_prefix>:<source_hash_prefix>`
- `documents`: `encrypt_text(raw_sql)` 결과 (Fernet 암호문)
- `metadatas`:
  - 보안/운영: `raw_sql_hash`, `is_encrypted`, `encryption_method`, `source_file`, `document_id`, `ingested_at` 등
  - 검색 보조: `from_tables`, `select_columns` (존재 시)

정책:
- 저장됨: 암호문 `raw_sql`, `raw_sql_hash`
- 저장 안 됨: `metadata_description` 평문/해시/암호문, raw SQL 평문

검증 테스트:
- `tests/unit/test_database_service.py`

### 4.5 재적재 정책
- 컬렉션: `analytics_agent_outputs_rag`
- 문서 추가 전 `collection.delete(where={"source_file": ...})` 실행
- 결과적으로 `source_file` 단위 최신 1건 유지

### 4.6 실행 커맨드
- 적재: `python db/chromadb/dev/database_service.py ingest`
- 리포트: `python db/chromadb/dev/database_service.py report`

참고:
- Chroma 서버: `uv run chroma`
- 엔트리포인트: `packages/worker/src/analytics_agent_worker/chroma_server.py`

## 5) 런타임 조회 흐름 (query_agent 기준)

### 5.1 그래프 경로
- `skill_router` -> `semantic_extractor` -> `auth_check` -> `query_agent`

관련 코드:
- `packages/worker/src/analytics_agent_worker/agent/graph.py`

### 5.2 semantic_extractor 출력 (query branch)
`QuerySemanticExtractionOutput`:
- `branch="query_agent"`
- `backend_type="chromadb"`
- `query_text`
- `from_tables`
- `select_columns`
- `filters`
- `top_k`

주의:
- 현재 query RAG filter에는 `from_tables`, `select_columns`만 사용된다.
- `filters` 필드는 현재 `query_agent/rag_tool` 경로에서 사용하지 않는다.

관련 코드:
- `packages/worker/src/analytics_agent_worker/agent/nodes/semantic_extractor_agent.py`
- `prompts/nodes/semantic_extractor_agent_system.md`

### 5.3 query_agent의 RAG 호출 방식 (현재 구현)
- `_build_query_tool_defaults()`가 `semantic_extraction` JSON에서
  - `query_text`
  - `from_tables`
  - `select_columns`
  - `top_k -> k`
  를 추출한다.
- 이후 `retrieve_related_raw_sql_with_scores(...)`를 **직접 호출**한다.
- 즉, 예전 방식의 “LLM tool binding + tool round”는 현재 코드에 없다.

관련 코드:
- `packages/worker/src/analytics_agent_worker/agent/nodes/query_agent.py`

### 5.4 RAG hit/miss 처리
- hit:
  - 각 SQL을 `query_artifact`로 dispatch
  - LLM 입력에는 hit 요약(JSON)만 넣고, SQL 원문은 artifacts에 유지
  - 프롬프트 규칙상 본문 첫 줄: `응답 근거: RAG reference SQL`
- miss:
  - LLM이 SQL 초안 생성
  - 본문 첫 줄: `응답 근거: 모델 생성 SQL`

관련 파일:
- `prompts/nodes/query_agent_system.md`
- `tests/unit/test_query_agent.py`

## 6) Filter 유입/적용 상세

### 6.1 Filter 입력이 들어오는 위치
- source: `semantic_extraction` 결과
- 실제 사용 파라미터:
  - `from_tables`
  - `select_columns`
  - `k` (`top_k`에서 매핑)

### 6.2 rag_tool 필터 생성 규칙
함수: `_build_outputs_metadata_filter(from_tables, select_columns)`

규칙:
- `from_tables` 다건: `{"$or": [{"from_tables": {"$contains": ...}}, ...]}`
- `select_columns` 다건: `{"$or": [{"select_columns": {"$contains": ...}}, ...]}`
- 둘 다 있으면: `{"$and": [table_group, column_group]}`
- 둘 다 없으면: `None`

예시:
- `from_tables=["sales_data"], select_columns=["customer_id"]`
- 결과:
  - `{"$and": [{"from_tables": {"$contains": "sales_data"}}, {"select_columns": {"$contains": "customer_id"}}]}`

검증 테스트:
- `tests/unit/test_rag_tool.py::test_retrieve_related_raw_sql_falls_back_to_unfiltered_search_when_filtered_results_empty`

### 6.3 Filter 적용 지점
- `dense.retrieve_outputs_encrypted_documents_with_scores()`에서
  - `vectorstore.similarity_search_with_relevance_scores(query=..., k=..., filter=metadata_filter)`

관련 코드:
- `packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py`

### 6.4 Filter fallback 동작
함수: `_retrieve_encrypted_docs_with_scores()`
- 1차: metadata filter 포함 검색
- 2차: 1차 결과가 비었고 filter가 있었을 때만 `metadata_filter=None`으로 재검색
- retrieval 예외는 warning 로그 후 `[]` 반환 (query_agent 전체 crash 방지)

## 7) 보안 검증 파이프라인
`retrieve_related_raw_sql_with_scores()`에서 각 문서를 아래 순서로 검증:
1. `page_content`(암호문) 존재
2. `metadata.raw_sql_hash` 존재
3. `decrypt_text()` 성공
4. `verify_integrity(decrypted_raw_sql, raw_sql_hash)` 통과
5. 중복 SQL 제거

반환:
- `[ {content, similarity_score, rank}, ... ]`
- 검증 실패 항목은 모두 제외

관련 코드:
- `packages/worker/src/analytics_agent_worker/tools/rag_tool.py`
- `packages/core/src/analytics_agent_core/security_check.py`

## 8) "쿼리를 찾았을 때" API/UI 표시 흐름

### 8.1 Worker
- `query_agent`가 `adispatch_custom_event("query_artifact", artifact)` 발행
- `LLMService._astream_v2_events()`의 `ArtifactBuffer`가 이를 버퍼링
- `suggested_questions` 노드 종료 후 텍스트 토큰 emit 뒤 artifact flush

관련 코드:
- `packages/worker/src/analytics_agent_worker/agent/nodes/query_agent.py`
- `packages/worker/src/analytics_agent_worker/agent/worker.py`

### 8.2 API
- Worker `QueryArtifact`를 SSE로 변환:
  - `{"type":"query","query":{...}}`
- 텍스트는 별도 `{"token":"..."}`로 계속 스트리밍

관련 코드:
- `packages/api/src/analytics_agent_api/main.py` (`/chat/stream`)

### 8.3 UI
- SSE에서 `type == "query"` 이벤트를 수집
- 응답 본문 뒤에 아래 섹션을 추가 렌더링:
  - 검색 문구(`query_text`)
  - 적용된 테이블/컬럼 필터
  - 참고 SQL 목록(`query_sql_markdown`)

관련 코드:
- `packages/ui/src/analytics_agent_ui/app.py` (`_relay_user_query`)

요약:
- 현재는 query 결과가 "토큰 텍스트만" 나가는 구조가 아니다.
- 텍스트 + 별도 query artifact 이벤트가 함께 UI에 반영된다.

## 9) 운영 체크포인트
- 적재 전
  - `OPENAI_API_KEY` 확인
  - `outputs`/`examples` 매핑 파일 존재 확인
- 적재 후
  - `integrity_report.latest.json/.md` 생성 확인
  - raw SQL 평문이 Chroma `documents`/`metadatas`에 저장되지 않았는지 점검
- 런타임
  - 필터 매칭 실패 시 unfiltered fallback이 동작하는지 확인
  - retrieval 예외 시에도 query_agent 응답이 끊기지 않는지 확인

## 10) 참고 파일 인덱스
- 적재 엔트리: `db/chromadb/dev/database_service.py`
- retrieval(dense): `packages/worker/src/analytics_agent_worker/knowledge/retrieval/dense.py`
- RAG 도구: `packages/worker/src/analytics_agent_worker/tools/rag_tool.py`
- semantic 추출: `packages/worker/src/analytics_agent_worker/agent/nodes/semantic_extractor_agent.py`
- query 실행: `packages/worker/src/analytics_agent_worker/agent/nodes/query_agent.py`
- 스트리밍 브릿지: `packages/worker/src/analytics_agent_worker/agent/worker.py`
- SSE API: `packages/api/src/analytics_agent_api/main.py`
- UI 렌더링: `packages/ui/src/analytics_agent_ui/app.py`
