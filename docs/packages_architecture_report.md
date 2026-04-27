# Packages 아키텍처 보고서

기준 다이어그램:
- [packages_architecture.mmd](/Users/a453866/Python/analytics_agent/docs/packages_architecture.mmd)
- [packages_architecture.svg](/Users/a453866/Python/analytics_agent/docs/packages_architecture.svg)

## 1. 설계 목적

본 구조의 1차 목적은 사용자 대화 처리 파이프라인을 `UI`, `API`, `Worker`, `Core`, `DB`로 분리해 역할을 명확히 하고, 확장 시 변경 영향을 국소화하는 것이다.

주요 설계 의도는 다음과 같다.
- 인터페이스 분리: 사용자 상호작용(UI)과 서비스 인터페이스(API)를 분리해 화면 변경이 분석 실행 로직에 영향을 주지 않도록 한다.
- 실행 분리: 시간이 걸리는 분석/에이전트 실행은 Worker(Celery + LangGraph)로 비동기 처리해 API 응답성을 유지한다.
- 계약 통합: 공통 상태/타입/유틸은 Core에 모아 패키지 간 계약 불일치와 중복 구현을 줄인다.
- 저장소 분리: 벡터 검색(ChromaDB)과 대화 이력(SQLite)을 용도별로 분리해 운영과 장애 대응을 단순화한다.

## 2. 전체 시스템 구조

시스템은 6개 주요 박스로 구성된다.

1. UI 패키지 (`packages/ui`)
- 책임: 사용자 입력 수집, 응답 스트리밍 표시, 커스텀 렌더링 처리
- 핵심 구성: `app.py` 기반 Chainlit 런타임, 프론트 렌더링 계층

2. API 패키지 (`packages/api`)
- 책임: 채팅 엔드포인트 제공, SSE 스트리밍, Worker 작업 위임/결과 수신
- 핵심 구성: `main.py` 기반 FastAPI 서비스, REST + SSE 채널

3. Worker 패키지 (`packages/worker`)
- 책임: 비동기 분석 실행, LangGraph 오케스트레이션, 노드/도구 실행
- 핵심 구성:
  - `worker.py`: Celery 워커 진입점
  - `graph.py`: LangGraph 오케스트레이터
  - `history_loader/history_saver`: 이력 처리 노드
  - 업무 노드 계층: planner/reviewer/skill_router 등
  - 도구 계층: sql/query/viz/rag/files 등

4. Core 패키지 (`packages/core`)
- 책임: 전 패키지가 공통으로 사용하는 계약과 유틸 제공
- 핵심 구성: `state.py`(ChatRequest/ChatResponse/GraphState), `agent_logger`, 스키마/보안 유틸

5. ChromaDB (외부 저장소)
- 책임: 임베딩/문서 저장, 검색 컨텍스트 제공
- 연결 주체: Worker의 도구 계층

6. SQLite (외부 저장소)
- 책임: Chainlit 스레드 이력 저장/조회
- 연결 주체: UI, Worker의 히스토리 노드

## 3. 통신 방식

핵심 통신은 세 가지 채널로 나뉜다.

1. UI ↔ API (동기 요청 + 서버 스트리밍 응답)
- UI는 채팅 요청을 API로 전송한다.
- API는 SSE를 통해 토큰/이벤트를 UI 렌더링 계층으로 반환한다.
- 목적: 사용자에게 지연 없이 점진적 응답을 표시

2. API ↔ Worker (비동기 작업 큐)
- API는 분석 작업을 Celery 큐로 전달한다.
- Worker는 작업 실행 후 결과 페이로드를 API로 반환한다.
- 목적: 긴 실행 구간을 API 요청 스레드에서 분리

3. Worker ↔ DB (저장소 I/O)
- 도구 계층은 ChromaDB에 임베딩/문서를 저장·갱신하고 검색 결과를 조회한다.
- 히스토리 노드는 SQLite에서 대화 이력을 읽고 기록한다.
- 목적: 검색 메모리와 대화 히스토리의 책임 분리

추가로, UI/API/Worker는 Core를 직접 참조하는 정적 의존 관계를 갖는다.
- UI/API/Worker는 공통 계약(`state.py`)을 참조한다.
- Worker 노드/도구는 공통 유틸(`agent_logger`, schema/security helpers)을 참조한다.

## 4. 대화 이력 관리

대화 이력 관리는 `SQLite + history node` 조합으로 동작한다.

1. 저장소
- SQLite가 스레드 단위 대화 이력의 기준 저장소 역할을 수행한다.

2. 로드 시점
- Worker 그래프 진입 시 `history_loader`가 기존 스레드 이력을 읽어 현재 실행 컨텍스트에 주입한다.

3. 저장 시점
- 실행 결과가 확정되면 `history_saver`가 현재 턴의 결과를 SQLite에 기록한다.
- UI도 필요 시 스레드 이력을 조회/저장하며, 사용자 화면과 백엔드 이력 상태를 맞춘다.

4. 기대 효과
- 멀티턴 문맥 유지: 이전 대화가 후속 질의 해석에 반영된다.
- 장애 내구성: 프로세스 재시작 이후에도 스레드 문맥이 보존된다.
- 계층 분리: 대화 이력은 SQLite, 분석 검색 메모리는 ChromaDB로 분리되어 운영 복잡도가 낮아진다.
