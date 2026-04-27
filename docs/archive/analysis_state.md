# Analysis State Contract

## 목적
- analysis subgraph의 step 결과를 일관된 계약으로 고정한다.
- `text_output`(대표 결과)와 `artifacts`(구조 데이터)를 엄격히 분리한다.
- `report_agent` 포함 모든 execution agent가 같은 출력 형태를 사용하도록 기준을 제공한다.

## 핵심 원칙
1. `text_output`은 step의 단일 대표 결과다.
2. `artifacts`는 기계가 읽는 구조 데이터만 담는다.
3. 같은 내용을 `text_output`과 `artifacts`에 중복 기록하지 않는다.
4. `artifacts`에는 자유서술 요약문/설명문을 넣지 않는다.
5. `report_agent`도 결과 본문은 `text_output`에만 작성한다.

## Step Output 표준 포맷

```json
{
  "text_output": "...",
  "artifacts": {
    "sqldb": [],
    "chartjs": [],
    "query": [],
    "file": [],
    "export": [],
    "in_house": []
  }
}
```

## `text_output` 규칙
- 사람 기준으로 읽히는 최종 설명이어야 한다.
- 간결하지만 self-contained 해야 한다.
- JSON/raw payload/code block을 기본적으로 포함하지 않는다.
- artifact를 읽지 않아도 step 결과를 이해할 수 있어야 한다.

## `artifacts` 규칙
- 아래 6개 bucket만 사용한다.
  - `sqldb`
  - `chartjs`
  - `code`
  - `file`
  - `export`
  - `in_house`
- 각 bucket은 항상 list다.
- 구조화 데이터만 넣는다.
- `text_output` 문장을 복사해 넣지 않는다.
- 문자열 필드는 허용된다. 단, 스키마 필드의 값으로만 사용한다.
  - 예: `content`, `language`, `markdown`, `title`
  - 금지: artifact 단일 필드에 자연어 요약문을 그대로 넣는 패턴

## Route별 계약

### `sqldb_agent`
- `text_output`: 쿼리 결과 요약
- `artifacts.sqldb`: SQL code fence / markdown table 파싱 결과(`type`, `language`, `content|markdown`)

### `viz_agent`
- `text_output`: 차트 인사이트 1문장
- `artifacts.chartjs`: Chart.js config 객체

### `query_agent`
- `text_output`: 코드가 무엇을 하는지 설명
- `artifacts.query`: 코드 스니펫/파일 내용

### `files_agent`
- `text_output`: 파일 처리 결과 요약
- `artifacts.file`: 현재 구현 기본값은 빈 배열(구조 payload가 있을 때만 사용)

### `export_agent`
- `text_output`: 내보내기 결과 요약
- `artifacts.export`: 현재 구현 기본값은 빈 배열(구조 payload가 있을 때만 사용)

### `in_house_model_agent`
- `text_output`: 모델 실행 결과 요약
- `artifacts.in_house`: 현재 구현 기본값은 빈 배열(구조 payload가 있을 때만 사용)

### `report_agent`
- `text_output`: 자연어 최종 리포트
- `artifacts`: 기본적으로 비워두고, 구조 export가 있을 때만 사용

## Artifacts 상세 구조 (현재 구현 기준)
아래는 `build_route_artifacts_for_step()` 기준의 현재 저장 형태다.

### `sqldb_agent` -> `artifacts.sqldb`
```json
[
  { "type": "sql", "language": "sql", "content": "SELECT ..." },
  { "type": "table", "markdown": "| col | val |" }
]
```

### `viz_agent` -> `artifacts.chartjs`
```json
[
  {
    "title": "월별 매출",
    "config": { "type": "bar", "data": { "labels": [], "datasets": [] } },
    "filtered_by": ["region", "period"]
  }
]
```

### `query_agent` -> `artifacts.query`
```json
[
  { "language": "python", "content": "print('ok')" },
  { "language": "sql", "content": "SELECT ..." }
]
```

### `files_agent` -> `artifacts.file`
```json
[]
```

### `export_agent` -> `artifacts.export`
```json
[]
```

### `in_house_model_agent` -> `artifacts.in_house`
```json
[]
```

### `report_agent` -> `artifacts`
```json
{
  "sqldb": [],
  "chartjs": [],
  "query": [],
  "file": [],
  "export": [],
  "in_house": []
}
```

추가 메모:
- 질문 주신 형태처럼 `{ "filename": "a.py", "code": "..." }`도 구조화 스키마라면 허용 가능한 형태다.
- 다만 현재 코드 구현(`query_agent`)은 `filename`을 저장하지 않고, `language`/`content`만 저장한다.

## Anti-pattern
- `text_output`를 `artifacts` 안에 재기록
- 동일 문장을 `text_output`/`artifacts` 양쪽에 중복 기록
- `text_output`에 JSON/code raw payload 삽입
- `text_output`를 빈 문자열로 저장
- `artifacts`에 자연어 요약문 저장

## Execution State 표준 스키마

```json
{
  "execution": {
    "context_summary": "...",
    "latest_step_index": 1,
    "step_outputs": [
      {
        "step_index": 0,
        "route": "sqldb_agent",
        "objective": "...",
        "expected_output": "...",
        "text_output": "...",
        "artifacts": {
          "sqldb": [],
          "chartjs": [],
          "query": [],
          "file": [],
          "export": [],
          "in_house": []
        },
        "status": "passed"
      }
    ],
    "review": {
      "feedback": "...",
      "passed": false,
      "retry_count": 0,
      "retry_step_index": 0,
      "escalation_reason": "",
      "transition_reason": ""
    }
  }
}
```

## 필드 역할

| 필드 | 역할 |
|---|---|
| `step_outputs[].text_output` | 사람-readable 대표 결과(다음 step carry-forward 기준 텍스트) |
| `step_outputs[].artifacts.*` | 머신 처리용 구조 데이터 |
| `step_outputs[].status` | `draft`/`passed` 상태 |
| `execution.context_summary` | 누적 요약 캐시(내부 컨텍스트 전용) |
| `execution.latest_step_index` | 최근 갱신된 step index |
| `execution.review` | reviewer 피드백/재시도 제어 상태 |

## 오케스트레이션 적용 규칙
1. 실행 agent는 현재 step에 대해 `text_output` + `artifacts`만 upsert한다.
2. reviewer wrapper는 step 통과 시 `status=passed`로 승격한다.
3. `context_summary`는 `step_outputs`를 요약해 갱신한다.
4. 다음 step branch 입력에는 이전 passed step의 `text_output`만 전달한다.
5. artifacts는 prompt 본문으로 직접 주입하지 않는다.

## 문서 범위와 동기화 기준
- 본 문서는 목표 계약(정책) 문서다.
- 구현 세부 흐름(노드/프롬프트 조립 경로)은 `docs/analysis_state_execution.md`를 기준으로 본다.
