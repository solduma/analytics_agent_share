# CLAUDE.md

> **Note for maintainers:** `AGENTS.md` is the tool-agnostic copy of this file. Keep both in sync.

## Workspace

uv workspace, Python ≥ 3.14. All packages use `src/` layout: `packages/<name>/src/analytics_agent_<name>/`.
- **Always use `uv run` to invoke Python tooling** — `uv run pip`, `uv run python`, `uv run pytest`, etc. Never call `pip` or `python` directly.

## Workflow Rules

- **Before editing any file, read it first.** Before modifying a function, grep for all callers.
- **Do not read or search** `.venv`, `dist`, `node_modules`, `.git`, `__pycache__` unless explicitly asked.
- Before finishing: `uv run ruff check --fix && uv run ruff format && uv run pyright`
- Prefer targeted tests: `uv run pytest -k "test_name"` or `uv run pytest tests/unit/`
- When adding/modifying a node: (1) add node file in `nodes/`, (2) wire into `graph.py`, (3) add log events, (4) test + lint

## Key Design Decisions

- **Packages decouple through protocols in `core`, not cross-package imports of implementation details** — the API programs against `ChatService`/`ChartService` protocols in `core`; the worker provides concrete implementations. Shared contract types (artifact dataclasses, SSE event models, config types) live in `core`. Direct imports of worker internals (`agent.*`, node helpers) from the API are forbidden. The `worker.service` module is the public boundary. UI→API remains an HTTP contract. The API and worker are layers of the same application — protocol-based decoupling gives testability and modularity without inter-process HTTP overhead.
- **`core` is framework-free** — only Pydantic contracts, dataclasses, protocol definitions, and utilities. LangGraph-dependent types belong in `analytics_agent_worker.agent.graph_state`. API-specific response types belong in `analytics_agent_api.schemas`. Artifact types and `NodeLifecycleEvent` belong in `core` because they define the SSE contract.
- **`chainlit run` is NOT used** — `app.py` bootstraps Chainlit via uvicorn to avoid `nest_asyncio` incompatibility with Python 3.14.
- **Worker owns shared config** — `packages/worker/pyproject.toml` is the single config for LLM, Celery, Chainlit, and prompt settings. Env vars always override toml values. API auth config is the exception — it lives in `packages/api/pyproject.toml`. Pre-auth TTL is selected by `APP_ENV`: `"dev"` → `qa_pre_auth_ttl_seconds` (30 s), otherwise `pre_auth_ttl_seconds` (300 s).
- **Celery broker defaults to Redis** — SQLite (`sqla+sqlite://`) supported for local testing without Redis.
- **`charts` is an unordered lookup store** — in `ChartJS.jsx`, layout order is determined solely by `rows` state, not `charts` array order.
- **ChartJS.jsx authoring** — edit `chart_template/src/chartjs/entry/ChartJS.jsx`; do NOT edit `public/elements/ChartJS.jsx` (generated artifact).
- **Chart.js uses a local bundle** (`public/chartjs.bundle.js`) — no CDN.

## Agent Graph

17-node flat graph in `packages/worker/src/analytics_agent_worker/agent/graph.py`:

```
START → history_loader → preflight_guardrail
      → [guardrail: interrupt → history_saver → END]
      → requirements_segmenter_agent → planner_agent
      → [planner: sufficient_info → skill_router | else → history_saver]
      → skill_router
      → [route: report_agent | files_agent | export_agent | viz_agent
               | semantic_extractor (→ auth_check → sqldb_agent | query_agent | in_house_model_agent)]
      → synthesize_reviewer
      → [reviewer: retry → skill_router (max 3) | exhausted → fallback_agent | pass → governance_pii_checker_agent]
      → fallback_agent → governance_pii_checker_agent → history_saver → END
```

Review retry loop: max 3 retries. HITL interrupt/resume via `Command`. ArtifactBuffer resets on viz_agent retry, flushes after suggested_questions.

## Node Logging

Use `log_agent_event()` from `analytics_agent_core.agent_logger`. Convenience wrappers: `log_node_start`, `log_node_end`, `log_node_error`.

Required fields for every event: `ts`, `level`, `event`, `user_id`, `run_id`, `thread_id`, `node`, `status`, `duration_ms`.
LLM nodes add on success: `model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `run_total_tokens`.
Errors add: `error_type`, `error`.

- `node_start` with `status="running"`, `duration_ms=0`
- `node_end` with `status="ok"`
- Error: `event="error"`, `status="error"`
- Field names must be stable across nodes for downstream log analysis.

## SSE Event Protocol (API → UI)

```
{"token": "text"}                                    // stream text
{"type": "node", "phase": ..., "node": ..., ...}     // progress event
{"type": "chartjs", "config": {...}, "title": ...}   // render chart
{"type": "dashboard_filter", "filter": {...}}        // render filter
{"type": "query", "query": {...}}                    // show SQL
{"type": "suggested_questions", "questions": [...]}  // follow-up buttons
{"type": "hitl", "stage": ..., "request_id": ..., ...} // approval UI
{"done": true}                                       // end of stream
```

## Code Style

Ruff (lint + format) via pre-commit hooks. Line length 120, double quotes, spaces.
Suppressed D rules: `D100`, `D101`, `D104`, `D105`, `D107`, `D203`, `D213`. `E501` suppressed (formatter handles it).
Docstrings: **D212** (summary on first line), **D211** (no blank line before class).

## Package Versions

Never use `import module; module.__version__`. Use `uv pip list | grep <name>` or `importlib.metadata.version`.