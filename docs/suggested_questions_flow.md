# 추천 질문 흐름 보고서 (팀장 보고용)

## 1. 보고 목적
- 사용자가 답변을 받은 직후, 다음 행동을 쉽게 이어가도록 `추천 질문` 기능이 어떻게 동작하는지 공유한다.
- 핵심 확인 포인트는 3가지다.
  - 어디서 추천 질문이 생성되는가
  - 어떻게 API를 통해 UI로 전달되는가
  - 최종적으로 `app.py`에서 어떻게 노출되고 재질문으로 연결되는가

## 2. 한 줄 요약
- 응답 완료 시 워커가 추천 질문 3개를 생성하고, API가 이를 SSE로 전달하며, UI는 버튼으로 보여준 뒤 클릭 즉시 다음 질의로 재전송한다.

## 3. End-to-End 흐름
```mermaid
flowchart LR
    A[Worker: 답변 완료] --> B[Worker: 추천 질문 3개 생성]
    B --> C[Worker Stream: SuggestedQuestionsArtifact]
    C --> D[API /chat/stream: SSE type=suggested_questions]
    D --> E[UI app.py: 추천 질문 버튼 렌더링]
    E --> F[사용자 클릭]
    F --> G[UI app.py: 동일 스트림 경로로 재질문 전송]
```

## 4. 단계별 설명 (비기술 요약)
1. 워커(Agent)가 답변을 마무리하면, 마지막 답변 문장을 기준으로 후속 질문 3개를 만든다.
2. 생성 결과는 스트리밍 중간 산출물(`SuggestedQuestionsArtifact`)로 포장된다.
3. API는 해당 산출물을 SSE 이벤트로 변환해 UI로 보낸다.
4. UI는 응답 스트림이 끝난 뒤 `추천 질문` 영역에 버튼 3개를 표시한다.
5. 사용자가 버튼을 누르면, 그 문장을 다시 사용자 질문으로 보내 같은 처리 파이프라인을 재사용한다.

## 5. 사용자 관점 동작
- 최초 진입 시: 기본 추천 질문 3개를 먼저 보여준다.
- 실제 대화 후: 방금 답변에 맞춘 추천 질문으로 갱신된다.
- 클릭 시: 별도 화면 전환 없이 바로 다음 질의가 시작된다.

## 6. 안정성/운영 관점
- 추천 질문 생성이 지연되거나 실패해도 응답 자체는 끊기지 않는다.
- 질문 수는 최대 3개로 제한하고, 중복을 제거한다.
- 생성 실패 시에는 사전 정의된 fallback 질문으로 대체한다.
- 즉, “추천 질문 품질 저하”는 발생할 수 있어도 “대화 중단”으로 이어지지 않도록 설계되어 있다.

## 7. 역할 분담 (컴포넌트 기준)
- Worker
  - 추천 질문 생성 및 정규화
  - 스트림 산출물로 변환
- API
  - 스트림 산출물을 SSE 표준 이벤트로 전달
- UI (`app.py`)
  - 이벤트 수신/저장
  - 버튼 렌더링
  - 버튼 클릭 시 재질문 트리거

## 8. 현재 구조의 장점
- 기존 채팅 스트림을 그대로 재사용하므로 기능 확장 비용이 낮다.
- 추천 질문이 별도 기능이 아니라 “응답 후속 UX”로 붙어 있어 사용자 행동 유도가 자연스럽다.
- 실패 시 fallback이 있어 운영 리스크가 낮다.

## 9. 참고(필요 시만 확인)
- 워커 생성 노드: `packages/worker/src/analytics_agent_worker/agent/nodes/suggested_questions.py`
- 스트림 변환: `packages/worker/src/analytics_agent_worker/agent/worker.py`
- API SSE 전달: `packages/api/src/analytics_agent_api/main.py`
- UI 렌더링/클릭 처리: `packages/ui/src/analytics_agent_ui/app.py`
