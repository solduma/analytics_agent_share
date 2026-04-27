# 파일 위치: packages/api/src/analytics_agent_api/main.py
# 목적: FastAPI 기반 채팅 API 엔드포인트와 서버 실행 진입점을 제공한다.

import asyncio
import json
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

import uvicorn
from analytics_agent_core.port_utils import kill_port

# FastAPI 웹 프레임워크와 스트리밍 응답 객체
# 프로젝트 내부 설정/스키마/서비스 import
from analytics_agent_core.state import (
    AgentLLMConfigs,
    ChatRequest,
    ChatResponse,
    FilterDefinition,
    LLMConfig,
)
from analytics_agent_worker.service import (
    ChartJSArtifact,
    DashboardFilterArtifact,
    HitlArtifact,
    LLMService,
    NodeLifecycleEvent,
    QueryArtifact,
    SuggestedQuestionsArtifact,
    classify_chart_action_intent,
    generate_chart_config,
    load_agent_llm_configs,
)
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import BaseMessage, BaseMessageChunk, HumanMessage
from pydantic import BaseModel

from analytics_agent_api.auth.jwt import validate_auth_secret
from analytics_agent_api.auth.login_router import router as login_router
from analytics_agent_api.auth.middleware import get_current_user
from analytics_agent_api.auth.service_key import validate_service_key
from analytics_agent_api.history.router import router as history_router
from analytics_agent_api.history.router import update_element_layout_sync
from analytics_agent_api.login_assets import LOGIN_PUBLIC_DIR, LOGIN_STATIC_DIR
from analytics_agent_api.schemas import (
    ChartActionAddResponse,
    ChartActionEditResponse,
    ChartActionFilterResponse,
    ChartActionRequest,
    ChartActionResponse,
    ChartConfigEntry,
    ChartEditResult,
)
from analytics_agent_api.settings import get_api_setting_section

# 프로세스 시작 시 .env 값을 현재 환경으로 로드
load_dotenv()

# Validate auth secrets — raises RuntimeError in production if insecure
validate_auth_secret()
validate_service_key()


# API 애플리케이션 객체
def _cors_allowed_origins() -> list[str]:
    """Return the list of allowed CORS origins derived from [tool.analytics_agent.auth] ui_url + base_url."""
    auth_cfg = get_api_setting_section("auth")
    origins: list[str] = []
    for key in ("ui_url", "base_url"):
        url = str(auth_cfg.get(key, "")).rstrip("/")
        if url and url not in origins:
            origins.append(url)
    return origins or ["http://localhost:8001"]


app = FastAPI(title="LLM Backend (LangGraph Orchestrated)")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(login_router)
app.include_router(history_router)
app.mount("/login/static", StaticFiles(directory=str(LOGIN_STATIC_DIR)), name="login_static")
app.mount("/login/public", StaticFiles(directory=str(LOGIN_PUBLIC_DIR)), name="login_public")
logger = logging.getLogger(__name__)

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)

_api_cfg = get_api_setting_section("api")
_CONFIG_ONLY_TIMEOUT_S = int(_api_cfg.get("config_only_timeout_s", 30))
_REANALYSIS_TIMEOUT_S = int(_api_cfg.get("reanalysis_timeout_s", 120))

_PROJECT_ROOT = Path(__file__).resolve().parents[4]


def _resolve_edit_chart_ids(chart_ids: list[str] | None, current_configs: list) -> list[str]:
    """Resolve chart_ids for the edit path.

    None means "target all charts" — expand to every ID in current_configs.
    An explicit list (including empty) is returned as-is.
    Add/filter paths do not call this function.
    """
    if chart_ids is None:
        return [entry.id for entry in current_configs]
    return chart_ids


def _extract_thread_id(dashboard_id: str) -> str:
    """Extract thread_id from dashboard_id (format: {thread_id}-{message_id}).

    dashboard_id is produced by the UI as f"{thread_id}-{message_id}" where thread_id
    is a UUID (36 chars).  Raises HTTP 400 if the format does not match.
    """
    if len(dashboard_id) > 37 and dashboard_id[36] == "-" and _UUID_RE.match(dashboard_id[:36]):
        return dashboard_id[:36]
    raise HTTPException(status_code=400, detail="Invalid dashboard_id format")


async def _dispatch_reanalysis(
    instruction: str, entry: ChartConfigEntry, llm_config: LLMConfig
) -> ChartEditResult | None:
    """Run the agent inline and re-generate chart config from the result."""
    messages = [{"role": "user", "content": f"{instruction}\n\nCurrent chart context: {json.dumps(entry.config)}"}]
    chat_service, _ = _services()
    analysis_text = await asyncio.wait_for(chat_service.ainvoke(messages), timeout=_REANALYSIS_TIMEOUT_S)
    context = HumanMessage(content=f"Analysis result:\n{analysis_text}\n\nEdit instruction: {instruction}")
    output = await asyncio.wait_for(generate_chart_config([context], llm_config), timeout=_CONFIG_ONLY_TIMEOUT_S)
    if output is None or not output.should_render or not output.charts:
        return None
    chart = output.charts[0]
    return ChartEditResult(id=entry.id, config=chart.config, title=chart.title)


async def _run_config_only_edit(
    chart_ids: list[str],
    configs_by_id: dict[str, ChartConfigEntry],
    instruction: str,
    llm_config: LLMConfig,
) -> ChartActionEditResponse:
    """Call chart_generator for each target chart and collect updated configs.

    Charts where needs_reanalysis=True trigger a full Celery re-analysis (120 s timeout)
    before a second generate_chart_config call produces the updated config.
    """
    results: list[ChartEditResult] = []
    reanalysis_triggered = False

    for chart_id in chart_ids:
        entry = configs_by_id.get(chart_id)
        if entry is None:
            continue
        context = HumanMessage(
            content=f"Current chart config (JSON):\n{json.dumps(entry.config)}\n\nEdit instruction: {instruction}"
        )
        output = await asyncio.wait_for(generate_chart_config([context], llm_config), timeout=_CONFIG_ONLY_TIMEOUT_S)
        if output is None or not output.should_render or not output.charts:
            continue
        if output.needs_reanalysis:
            reanalysis_triggered = True
            result = await _dispatch_reanalysis(instruction, entry, llm_config)
            if result is not None:
                results.append(result)
            continue
        chart = output.charts[0]
        results.append(ChartEditResult(id=chart_id, config=chart.config, title=chart.title))

    return ChartActionEditResponse(action="edit", results=results, reanalysis_triggered=reanalysis_triggered)


async def _run_add_chart(
    instruction: str,
    current_configs: list[ChartConfigEntry],
    filters: list[FilterDefinition],
    llm_config: LLMConfig,
) -> ChartActionAddResponse:
    """Generate a new chart config from instruction + dashboard context and return with a backend-assigned ID."""
    charts_json = json.dumps([{"id": c.id, "config": c.config} for c in current_configs]) if current_configs else "none"
    filters_json = json.dumps([f.model_dump() for f in filters]) if filters else "none"
    context = HumanMessage(
        content=f"Existing charts (JSON):\n{charts_json}\nExisting filters (JSON):\n{filters_json}\nAdd chart instruction: {instruction}"
    )
    output = await asyncio.wait_for(generate_chart_config([context], llm_config), timeout=_CONFIG_ONLY_TIMEOUT_S)

    reanalysis_triggered = False
    if output is not None and output.needs_reanalysis:
        reanalysis_triggered = True
        messages = [
            {
                "role": "user",
                "content": f"{instruction}\n\nDashboard context (JSON):\n{charts_json}",
            }
        ]
        chat_service, _ = _services()
        analysis_text = await asyncio.wait_for(chat_service.ainvoke(messages), timeout=_REANALYSIS_TIMEOUT_S)
        context2 = HumanMessage(
            content=(
                f"Analysis result:\n{analysis_text}\n\n"
                f"Existing charts (JSON):\n{charts_json}\n"
                f"Existing filters (JSON):\n{filters_json}\n"
                f"Add chart instruction: {instruction}"
            )
        )
        output = await asyncio.wait_for(generate_chart_config([context2], llm_config), timeout=_CONFIG_ONLY_TIMEOUT_S)

    chart_id = str(uuid4())[:8]

    if output is None or not output.should_render or not output.charts:
        return ChartActionAddResponse(
            action="add",
            id=chart_id,
            title="",
            config={},
            reanalysis_triggered=reanalysis_triggered,
        )

    chart = output.charts[0]

    existing_filter_ids = {f.id for f in filters}
    # Exclude generated filters whose IDs are already in the client's filter bar.
    new_generated_filters = [f for f in output.filters if f.id not in existing_filter_ids]
    covered_ids = existing_filter_ids | {f.id for f in new_generated_filters}
    stub_filters = [
        FilterDefinition(
            id=fid,
            type="dropdown",
            label=fid.removeprefix("filter-").replace("-", " ").title(),
            dimension=fid.removeprefix("filter-"),
        )
        for fid in chart.filtered_by
        if fid not in covered_ids
    ]

    return ChartActionAddResponse(
        action="add",
        id=chart_id,
        title=chart.title,
        config=chart.config,
        filteredBy=chart.filtered_by,
        newFilters=new_generated_filters + stub_filters,
        reanalysis_triggered=reanalysis_triggered,
    )


# "Label overlap" means a case-insensitive intersection between a filter's option labels and
# the chart's first label array at config["data"]["labels"]. When that comparison is ambiguous
# because no chart labels overlap, we default to all charts so the filter still applies everywhere.
# The frontend mirrors this fallback behavior in ChartJS.jsx via fallbackChartIds.
def _match_chart_ids(filter_def: FilterDefinition, configs: list[ChartConfigEntry]) -> list[str]:
    """Return the chart IDs whose labels overlap with the filter's options (case-insensitive).

    When the filter carries explicit options (e.g. ['All', 'Jan', 'Feb']), only charts
    whose label array shares at least one value with those options are linked. This
    prevents a month filter and a product filter from both being linked to every chart
    when they target different categorical axes.

    Comparison is case-insensitive so 'January' matches 'january' etc.
    Falls back to all chart IDs when no options are present or no chart matches.
    """
    options_set = {o.lower() for o in (filter_def.options or []) if o != "All"}
    if not options_set:
        return [c.id for c in configs]
    matched = [
        c.id
        for c in configs
        if any(str(lbl).lower() in options_set for lbl in (c.config.get("data", {}).get("labels") or []))
    ]
    if not matched:
        logger.info(
            "_match_chart_ids: no label overlap for filter %r; falling back to all %d chart(s)",
            filter_def.id,
            len(configs),
        )
        return [c.id for c in configs]
    return matched


def _chart_label_summary(configs: list[ChartConfigEntry]) -> str:
    """Build a compact label listing for each chart so the LLM can generate matching filter options."""
    lines = []
    for c in configs:
        chart_type = c.config.get("type", "?")
        labels = c.config.get("data", {}).get("labels") or []
        label_str = ", ".join(str(lbl) for lbl in labels[:20])
        if len(labels) > 20:
            label_str += f", … ({len(labels)} total)"
        lines.append(f"- {c.id} ({chart_type}): labels=[{label_str}]")
    return "\n".join(lines) or "none"


async def _run_add_filter(
    instruction: str,
    current_configs: list[ChartConfigEntry],
    filters: list[FilterDefinition],
    llm_config: LLMConfig,
) -> ChartActionFilterResponse:
    """Generate filter definitions from an add-filter instruction via chart_generator."""
    filter_summary = ", ".join(f.id for f in filters) or "none"
    context = HumanMessage(
        content=(
            f"Existing charts:\n{_chart_label_summary(current_configs)}\n"
            f"Existing filters: {filter_summary}\n"
            f"Add filter instruction: {instruction}"
        )
    )
    output = await asyncio.wait_for(generate_chart_config([context], llm_config), timeout=_CONFIG_ONLY_TIMEOUT_S)
    new_filters = output.filters if output is not None else []
    for f in new_filters:
        f.chart_ids = _match_chart_ids(f, current_configs)
    return ChartActionFilterResponse(action="filter", newFilters=new_filters, chartIds=[])


def _chunk_to_text(chunk: object) -> str:
    """LangChain/LangGraph 청크에서 화면에 보낼 텍스트만 추출한다."""
    # 대부분의 message chunk는 content 속성에 토큰이 들어있다.
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            # 단순 문자열 블록
            if isinstance(item, str):
                parts.append(item)
                continue
            # dict 블록이 아니면 무시
            if not isinstance(item, dict):
                continue
            # {"text": "..."} 형태를 우선 처리
            text = item.get("text")
            if isinstance(text, str):
                parts.append(text)
        # 여러 블록을 하나의 토큰 문자열로 합침
        return "".join(parts)
    return ""


def _message_chunk_to_text(chunk: object) -> str:
    """LangGraph `messages` 스트림 청크에서 토큰 텍스트만 추출한다."""
    if isinstance(chunk, tuple) and chunk:
        return _message_chunk_to_text(chunk[0])

    if isinstance(chunk, dict):
        for key in ("chunk", "message", "output"):
            if key in chunk:
                text = _message_chunk_to_text(chunk[key])
                if text:
                    return text
        content = chunk.get("content")
        if isinstance(content, str):
            return content
        messages = chunk.get("messages")
        if isinstance(messages, list) and messages:
            return _message_chunk_to_text(messages[-1])

    if isinstance(chunk, (BaseMessageChunk | BaseMessage)):
        return _chunk_to_text(chunk)

    return ""


@lru_cache(maxsize=1)
def _llm_configs():
    """Load and cache AgentLLMConfigs for use outside of LLMService (e.g. chart action endpoint)."""
    try:
        return load_agent_llm_configs()
    except FileNotFoundError:
        llm_config = LLMConfig()
        return AgentLLMConfigs(
            default_chat=llm_config,
            light_chat=llm_config.model_copy(),
            fallback_chat=llm_config.model_copy(),
            optional_chat=llm_config.model_copy(),
        )


@lru_cache(maxsize=1)
def _services() -> tuple[LLMService, LLMService]:
    """일반 응답용과 스트리밍용 LLM 서비스를 1회 생성해 캐시한다."""
    try:
        agent_llm_configs = load_agent_llm_configs()
    except FileNotFoundError:
        # 설정 파일 없이도 최소 동작 가능하도록 기본값 사용
        llm_config = LLMConfig()
        agent_llm_configs = AgentLLMConfigs(
            default_chat=llm_config,
            light_chat=llm_config.model_copy(),
            fallback_chat=llm_config.model_copy(),
            optional_chat=llm_config.model_copy(),
        )

    streaming_configs = agent_llm_configs.model_copy(deep=True)
    streaming_configs.default_chat.streaming = True

    return (
        LLMService(agent_llm_configs),
        LLMService(streaming_configs),
    )


# -----------------------------
# Health
# -----------------------------
@app.get("/health")
def health():
    """헬스체크 요청에 대한 고정 응답을 반환한다."""
    # 컨테이너/로드밸런서 health check 용도
    return {"ok": True}


# -----------------------------
# Chat APIs
# -----------------------------
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, current_user: dict = Depends(get_current_user)):
    """단발성 채팅 요청을 처리하고 최종 텍스트 응답을 반환한다."""
    chat_service, _ = _services()
    content = chat_service.invoke(
        req.messages,
        user_id=current_user.get("user_id", req.user_id),
        thread_id=req.thread_id,
        department_id=req.department_id,
        allow_hitl=False,
    )
    return ChatResponse(content=content)


@app.post("/chat/stream")
async def chat_stream(req: ChatRequest, current_user: dict = Depends(get_current_user)):
    """채팅 요청을 SSE 스트림으로 중계한다."""
    _, streaming_service = _services()
    user_id = current_user.get("user_id", req.user_id)

    async def event_gen():
        """LLM 청크를 SSE 포맷으로 변환해 순차 전송한다."""
        try:
            if req.hitl is not None:
                stream = streaming_service.astream_resume(
                    user_id=user_id,
                    thread_id=req.thread_id,
                    decision=req.hitl.decision,
                    request_id=req.hitl.request_id,
                    edit_instruction=req.hitl.edit_instruction,
                )
            else:
                stream = streaming_service.astream(
                    req.messages,
                    user_id=user_id,
                    thread_id=req.thread_id,
                    department_id=req.department_id,
                )

            async for chunk in stream:
                if isinstance(chunk, NodeLifecycleEvent):
                    yield f"data: {json.dumps({'type': 'node', 'phase': chunk.phase, 'id': chunk.event_id, 'node': chunk.node, 'label': chunk.label, 'output': chunk.output, 'error': chunk.error}, ensure_ascii=False)}\n\n"
                    continue
                if isinstance(chunk, ChartJSArtifact):
                    yield f"data: {json.dumps({'type': 'chartjs', 'config': chunk.config, 'title': chunk.title, 'filtered_by': chunk.filtered_by}, ensure_ascii=False)}\n\n"
                    continue
                if isinstance(chunk, DashboardFilterArtifact):
                    yield f"data: {json.dumps({'type': 'dashboard_filter', 'filter': chunk.filter}, ensure_ascii=False)}\n\n"
                    continue
                if isinstance(chunk, QueryArtifact):
                    yield f"data: {json.dumps({'type': 'query', 'query': chunk.query}, ensure_ascii=False)}\n\n"
                    continue
                if isinstance(chunk, SuggestedQuestionsArtifact):
                    yield f"data: {json.dumps({'type': 'suggested_questions', 'questions': chunk.questions}, ensure_ascii=False)}\n\n"
                    continue
                if isinstance(chunk, HitlArtifact):
                    yield f"data: {json.dumps({'type': 'hitl', 'stage': chunk.stage, 'request_id': chunk.request_id, 'question': chunk.question, 'plan_preview': chunk.plan_preview, 'plan_note': chunk.plan_note, 'allowed_decisions': chunk.allowed_decisions}, ensure_ascii=False)}\n\n"
                    continue
                token = _message_chunk_to_text(chunk)
                if token:
                    # 토큰 단위 이벤트 전송
                    yield f"data: {json.dumps({'token': token}, ensure_ascii=False)}\n\n"
            # 스트림 종료 신호
            yield f"data: {json.dumps({'done': True}, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:
            # 클라이언트 연결 종료/서버 리로드 시 스트리밍 제너레이터를 조용히 종료
            return
        except Exception:
            logger.exception("Unhandled error while streaming chat response")
            error_payload = {
                "error": "Internal server error",
                "done": True,
            }
            yield f"data: {json.dumps(error_payload, ensure_ascii=False)}\n\n"

    # content-type을 SSE로 지정해 브라우저/클라이언트가 스트림으로 처리하게 함
    return StreamingResponse(event_gen(), media_type="text/event-stream")


# -----------------------------
# Chart action API
# -----------------------------
@app.post("/chart/action", response_model=ChartActionResponse)
async def chart_action(req: ChartActionRequest, current_user: dict = Depends(get_current_user)):
    """Chart editing / add / filter action endpoint."""
    thread_id = _extract_thread_id(req.dashboard_id)
    _ = thread_id, current_user  # thread_id ownership check can be added here when needed

    llm_config = _llm_configs().default_chat
    try:
        action = req.force_action or await classify_chart_action_intent(
            instruction=req.instruction,
            current_configs=req.current_configs,
            filters=req.filters,
            llm_config=llm_config,
        )

        if action == "edit":
            chart_ids = _resolve_edit_chart_ids(req.chart_ids, req.current_configs)
            configs_by_id = {entry.id: entry for entry in req.current_configs}
            return await _run_config_only_edit(chart_ids, configs_by_id, req.instruction, llm_config)

        if action == "add":
            return await _run_add_chart(req.instruction, req.current_configs, req.filters, llm_config)

        return await _run_add_filter(req.instruction, req.current_configs, req.filters, llm_config)
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Request timed out") from exc


class UpdateLayoutRequest(BaseModel):
    """Payload for persisting dashboard layout edits back to Chainlit's element store."""

    dashboard_id: str
    charts: list[dict]
    rows: list[dict]
    filters: list[dict]


@app.post("/chart/update-layout")
async def update_chart_layout(req: UpdateLayoutRequest, current_user: dict = Depends(get_current_user)):
    """Persist dashboard layout changes (chart additions, removals, reorder) to the element store."""
    found = await asyncio.to_thread(update_element_layout_sync, req.dashboard_id, req.charts, req.rows, req.filters)
    if not found:
        raise HTTPException(status_code=404, detail="Dashboard element not found")
    return {"ok": True}


def main() -> None:
    """환경 변수 기반 설정으로 FastAPI 서버를 실행한다."""
    # 서버 실행 설정을 환경 변수에서 읽음
    host = os.getenv("API_HOST", "0.0.0.0")
    port = int(os.getenv("API_PORT", "8000"))
    kill_port(port)
    reload_enabled = os.getenv("API_RELOAD", "").lower() in {"1", "true", "yes"}
    # uvicorn 앱 실행
    uvicorn.run("analytics_agent_api.main:app", host=host, port=port, reload=reload_enabled)


if __name__ == "__main__":
    # `python -m analytics_agent_api.main` 실행 시 진입점
    main()
