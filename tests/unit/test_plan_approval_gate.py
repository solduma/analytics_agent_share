import pytest
from analytics_agent_worker.agent.nodes.plan_approval_gate import (
    _build_insufficient_info_note_from_state,
    _build_insufficient_info_preview,
    _InterpreterPatch,
    plan_approval_gate_node,
)
from langchain_core.messages import AIMessage


class _DummyStructuredLLM:
    def __init__(self, results):
        self._results = list(results)
        self.messages = []

    async def ainvoke(self, messages):
        self.messages.append(messages)
        if not self._results:
            raise AssertionError("No structured result prepared")
        return self._results.pop(0)


class _DummyLLM:
    def __init__(self, results):
        self.structured = _DummyStructuredLLM(results)

    def with_structured_output(self, *_args, **_kwargs):
        return self.structured


class _InterruptQueue:
    def __init__(self, decisions):
        self._decisions = list(decisions)
        self.payloads = []

    def __call__(self, payload):
        self.payloads.append(payload)
        if not self._decisions:
            raise AssertionError("No decision payload prepared for interrupt")
        return self._decisions.pop(0)


def _base_state() -> dict:
    return {
        "user_id": "user-1",
        "department_id": "agentic_ai",
        "run_id": "run-1",
        "thread_id": "thread-1",
        "run_total_tokens": 7,
        "allow_hitl": True,
        "planner": {
            "analysis_plan": "",
            "plan": [
                {
                    "route": "report_agent",
                    "source_segment_indexes": [1],
                    "exclusion_filters": [],
                    "rationale": "요약 필요",
                    "objective": "요약한다",
                    "required_data": ["요약 대상"],
                    "expected_output": "요약 결과",
                }
            ],
            "sufficient_info": True,
            "data_readiness": "ready",
            "followup_message": "",
            "current_step_index": 0,
        },
    }


def test_build_insufficient_info_preview_compacts_to_core_fields() -> None:
    state = _base_state()
    state["planner"]["analysis_plan"] = """{
      "data_readiness": "차트 실행을 위해 데이터 위치와 기준 컬럼이 더 필요합니다. 현재 입력에는 출처와 기간 정보가 없습니다.",
      "missing_information": [
        "매출 데이터의 출처(파일 업로드 여부 또는 DB/테이블)",
        "분석 기간 또는 집계 기준",
        "원하는 차트 유형(예: 선그래프, 막대그래프, 원그래프)",
        "차트에 사용할 필수 컬럼(예: 날짜, 매출값)"
      ],
      "clarifying_questions": [
        "매출 데이터는 어디에 있나요? (CSV/Excel 파일, DB/테이블 등)",
        "어느 기간의 매출을 그릴까요?",
        "원하는 차트 유형이 있나요?"
      ]
    }"""
    state["planner"]["sufficient_info"] = False
    state["planner"]["plan"] = []

    plan_note = _build_insufficient_info_note_from_state(state)
    preview = _build_insufficient_info_preview(plan_note)

    assert set(plan_note.keys()) == {"summary", "required_inputs", "clarifying_questions"}
    assert len(plan_note["required_inputs"]) == 3
    assert len(plan_note["clarifying_questions"]) == 2
    assert isinstance(plan_note["summary"], str) and plan_note["summary"]
    assert preview == "아래 내용을 참고하여 추가 정보를 입력하면 바로 진행할 수 있습니다."


@pytest.mark.asyncio
async def test_plan_approval_gate_approve_keeps_existing_plan(monkeypatch) -> None:
    interrupts = _InterruptQueue([{"decision": "approve", "request_id": "req-1"}])
    monkeypatch.setattr("analytics_agent_worker.agent.nodes.plan_approval_gate.interrupt", interrupts)
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.create_chat_llm",
        lambda _config: _DummyLLM([]),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.read_prompt_text",
        lambda *_args, **_kwargs: "interpreter prompt",
    )

    node = plan_approval_gate_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(_base_state())

    assert result["hitl"]["status"] == "approved"
    assert "planner" not in result
    assert result["run_total_tokens"] == 7
    assert len(interrupts.payloads) == 1
    assert interrupts.payloads[0]["allowed_decisions"] == ["approve", "reject"]


@pytest.mark.asyncio
async def test_plan_approval_gate_edit_success_applies_patch_and_approves(monkeypatch) -> None:
    interrupts = _InterruptQueue(
        [
            {"decision": "edit", "edit_instruction": "route를 sqldb로"},
            {"decision": "approve"},
        ]
    )
    llm = _DummyLLM(
        [
            {
                "parsed": object(),
                "raw": AIMessage(content='{"ok":true}'),
                "parsing_error": None,
            }
        ]
    )
    monkeypatch.setattr("analytics_agent_worker.agent.nodes.plan_approval_gate.interrupt", interrupts)
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.read_prompt_text",
        lambda *_args, **_kwargs: "interpreter prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.extract_usage",
        lambda _raw: (2, 3, 5),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate._normalize_interpreter_patch",
        lambda _parsed: _InterpreterPatch(
            sufficient_info=True,
            data_readiness="ready_after_edit",
            missing_information=[],
            clarifying_questions=[],
            plan=[
                {
                    "route": "sqldb_agent",
                    "source_segment_indexes": [1],
                    "exclusion_filters": [],
                    "rationale": "DB 조회 필요",
                    "objective": "매출을 조회한다",
                    "required_data": ["sales_db.orders"],
                    "expected_output": "조회 결과",
                }
            ],
        ),
    )

    state = _base_state()
    state["planner"]["plan"] = []
    state["planner"]["sufficient_info"] = False
    node = plan_approval_gate_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(state)

    assert result["hitl"]["status"] == "approved"
    assert result["planner"]["sufficient_info"] is True
    assert result["planner"]["plan"][0]["route"] == "sqldb_agent"
    assert result["run_total_tokens"] == 12
    assert len(interrupts.payloads) == 2
    assert "수정된 계획입니다" in interrupts.payloads[1]["question"]
    assert all(payload["allowed_decisions"] == ["approve", "reject"] for payload in interrupts.payloads)


@pytest.mark.asyncio
async def test_plan_approval_gate_edit_insufficient_reinterrupts_then_reject(monkeypatch) -> None:
    interrupts = _InterruptQueue(
        [
            {"decision": "edit", "edit_instruction": "조금 바꿔줘"},
            {"decision": "approve"},
            {"decision": "reject"},
        ]
    )
    llm = _DummyLLM(
        [
            {
                "parsed": object(),
                "raw": AIMessage(content='{"ok":true}'),
                "parsing_error": None,
            }
        ]
    )
    monkeypatch.setattr("analytics_agent_worker.agent.nodes.plan_approval_gate.interrupt", interrupts)
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.read_prompt_text",
        lambda *_args, **_kwargs: "interpreter prompt",
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.extract_usage",
        lambda _raw: (1, 1, 2),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate._normalize_interpreter_patch",
        lambda _parsed: _InterpreterPatch(
            sufficient_info=False,
            data_readiness="still_missing",
            missing_information=["table_name"],
            clarifying_questions=["어느 테이블인가요?"],
            plan=[],
        ),
    )

    state = _base_state()
    state["planner"]["plan"] = []
    state["planner"]["sufficient_info"] = False

    node = plan_approval_gate_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(state)

    assert len(interrupts.payloads) == 3
    assert all(payload["allowed_decisions"] == ["approve", "reject"] for payload in interrupts.payloads)
    assert result["hitl"]["status"] == "rejected"
    assert result["final_response"] == "분석을 중단했습니다. 필요하신 사항이 있으면 말씀해 주세요."
    assert result["messages"][0].content == "분석을 중단했습니다. 필요하신 사항이 있으면 말씀해 주세요."


@pytest.mark.asyncio
async def test_plan_approval_gate_approve_insufficient_reinterrupts(monkeypatch) -> None:
    interrupts = _InterruptQueue(
        [
            {"decision": "approve"},
            {"decision": "reject"},
        ]
    )
    monkeypatch.setattr("analytics_agent_worker.agent.nodes.plan_approval_gate.interrupt", interrupts)
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.create_chat_llm",
        lambda _config: _DummyLLM([]),
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.read_prompt_text",
        lambda *_args, **_kwargs: "interpreter prompt",
    )

    state = _base_state()
    state["planner"]["plan"] = []
    state["planner"]["sufficient_info"] = False

    node = plan_approval_gate_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(state)

    assert len(interrupts.payloads) == 2
    assert all(payload["allowed_decisions"] == ["approve", "reject"] for payload in interrupts.payloads)
    assert "승인으로 진행할 수 없습니다" in interrupts.payloads[1]["question"]
    assert isinstance(interrupts.payloads[1]["plan_note"], dict)
    assert len(interrupts.payloads[1]["plan_note"].get("required_inputs", [])) <= 3
    assert result["hitl"]["status"] == "rejected"
    assert result["final_response"] == "분석을 중단했습니다. 필요하신 사항이 있으면 말씀해 주세요."


@pytest.mark.asyncio
async def test_plan_approval_gate_edit_parse_error_reinterrupts_then_reject(monkeypatch) -> None:
    interrupts = _InterruptQueue(
        [
            {"decision": "edit", "edit_instruction": "형태 못 맞춤"},
            {"decision": "reject"},
        ]
    )
    llm = _DummyLLM(
        [
            {
                "parsed": None,
                "raw": AIMessage(content="{}"),
                "parsing_error": ValueError("bad parse"),
            }
        ]
    )
    monkeypatch.setattr("analytics_agent_worker.agent.nodes.plan_approval_gate.interrupt", interrupts)
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.create_chat_llm",
        lambda _config: llm,
    )
    monkeypatch.setattr(
        "analytics_agent_worker.agent.nodes.plan_approval_gate.read_prompt_text",
        lambda *_args, **_kwargs: "interpreter prompt",
    )

    state = _base_state()
    node = plan_approval_gate_node(type("Cfg", (), {"model": "test-model"})())
    result = await node(state)

    assert len(interrupts.payloads) == 2
    assert all(payload["allowed_decisions"] == ["approve", "reject"] for payload in interrupts.payloads)
    assert result["hitl"]["status"] == "rejected"
    assert result["routing"]["post_history_destination"] == "hitl_rejected"
    assert result["final_response"] == "분석을 중단했습니다. 필요하신 사항이 있으면 말씀해 주세요."
    assert result["messages"][0].content == "분석을 중단했습니다. 필요하신 사항이 있으면 말씀해 주세요."
