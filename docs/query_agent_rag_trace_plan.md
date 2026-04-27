# Query-Agent RAG-First Trace Plan

## 목적
- `query_agent`가 SQL 응답 시 RAG를 먼저 1회 조회하고, hit면 LLM 생성을 생략한다.
- SQL 원문은 `text_output`이 아니라 `artifacts.sql_query`에 저장한다.
- 각 SQL 항목에 `similarity_score`(0~1 relevance)를 포함한다.

## 현재 플로우 (변경 전)
1. `query_agent`가 `llm.bind_tools([retrieve_related_raw_sql_tool])`로 tool 스키마를 바인딩한다.
2. LLM이 tool-call을 만들면 runtime 루프가 tool을 실행하고 `ToolMessage`로 재주입한다.
3. 최종 LLM 텍스트가 `text_output`으로 저장된다.
4. SQL 추출은 markdown code fence 기반(`artifacts.query`)으로만 처리된다.

## 변경 플로우 (RAG-first)
1. `semantic_extraction`에서 `query_text`, `from_tables`, `select_columns`, `top_k`를 읽는다.
2. `query_agent`가 RAG를 직접 1회 호출한다.
  - 1차: metadata filter(`from_tables`, `select_columns`) 적용 검색
  - 2차: 1차 0건이면 무필터 fallback 검색
3. 검색 결과는 복호화 + `raw_sql_hash` 무결성 검증 후만 채택한다.

### Hit 경로 (결과 1건 이상)
- LLM 호출 생략
- `text_output`은 설명 텍스트만 작성
  - 검색 질의
  - hit 개수
  - fallback 사용 여부
  - SQL은 artifact에 저장됐다는 안내
- `artifacts.sql_query`에 Top-N 저장

### Miss 경로 (결과 0건)
- 기존처럼 `input_messages` 기반으로 LLM 생성 경로 실행
- 생성된 텍스트는 `text_output`에 저장
- 기존 artifact 추출(`artifacts.query`)은 유지

## `artifacts.sql_query` 스키마
- `type`: `"reference_sql"`
- `content`: raw SQL 원문
- `similarity_score`: 0~1 relevance score
- `rank`: 1..N
- `query_text`: 검색 질의
- `from_tables`: 적용된 table 필터 목록
- `select_columns`: 적용된 column 필터 목록
- `k`: 검색 top-k
- `fallback_used`: 필터 miss 후 무필터 fallback 사용 여부

## 점수 정의
- retrieval 계층은 `similarity_search_with_relevance_scores`를 사용한다.
- score는 node에서 `0.0~1.0` 범위로 clamp하여 저장한다.

## 하위호환
- 기존 `retrieve_related_raw_sql_tool` 반환 타입은 유지(`list[str]`).
- 내부적으로는 score 포함 경로를 추가하고, tool wrapper는 `content`만 반환한다.

## 후속 확장 아이디어
- SSE로 RAG trace(필터 조건, 후보 수, 상위 점수)를 실시간 공개하는 디버그 패널 추가.
- score threshold 기반 자동 컷오프/재랭킹 전략 추가.
