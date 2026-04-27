# Architectural Assessment: analytics-agent

**Date:** 2026-04-24

## Overall Impression

This is a well-scoped, thoughtfully decomposed analytics agent service built on a solid foundation (uv workspace, LangGraph, FastAPI, Chainlit). The core pipeline — natural language in, structured analysis plan out, multi-step execution with review loops, chart generation — is coherent and functional. The architecture shows clear intent behind each package boundary. However, there are several structural tensions and incomplete surfaces that will bite as the system scales.

---

## Strengths

**1. Clean package separation.** The workspace structure is well-reasoned. `core` stays framework-free (only Pydantic), worker owns the graph, API owns auth, UI owns presentation. The CLAUDE.md explicitly forbids cross-package Python imports, which is the right instinct.

**2. Graph architecture is ambitious but well-structured.** The 17-node flat graph with conditional routing, review retry loops (max 3), HITL interrupt/resume via `Command`, governance check, and multi-step plan execution shows serious design thinking. The wrapper node pattern (`_preflight_guardrail_wrapper_node`, `_synthesize_reviewer_wrapper_node`, `_governance_wrapper_node`) centralizes cross-cutting state mutation at graph-level rather than scattering it across nodes — this is good.

**3. Structured planner output.** The planner dynamically builds a Pydantic model per department (via `create_model`) that constrains route selection to allowed branches. This is a clever way to enforce skill policy at the LLM output level rather than post-hoc validation.

**4. Chart artifact buffering.** The `ArtifactBuffer` pattern in `worker.py` — buffering chart/filter artifacts during execution, resetting on viz_agent retry, flushing only after suggested_questions — correctly handles the "reviewer rejects, agent retries, don't show stale charts" problem. This is a subtle correctness issue that's been solved properly.

**5. Auth is multi-layered and production-aware.** JWT + LDAP + OTP + Redis session store + service key for inter-service calls. The insecure-secret detection at startup (raises in production, warns in dev) is a good practice. The Redis denylist for session revocation is present.

**6. Logging convention is consistent.** JSONL via `log_agent_event`, with structured node lifecycle events. The `node_utils.py` convenience wrappers (`log_node_start`, `log_node_end`, `log_node_error`) make it easy for node authors to comply.

**7. Configuration from TOML with env var overrides.** Single source of truth in `packages/worker/pyproject.toml`, env vars always win. This is a pragmatic approach that avoids config drift.

---

## Problems and Risks

<!-- ### P1: API imports Worker directly — violates stated architecture

The CLAUDE.md explicitly states: "Packages communicate via HTTP API contracts, not Python imports." Yet `api/main.py` does:

```python
from analytics_agent_worker.service import (
    ChartJSArtifact, DashboardFilterArtifact, HitlArtifact,
    LLMService, NodeLifecycleEvent, QueryArtifact,
    SuggestedQuestionsArtifact, classify_chart_action_intent,
    generate_chart_config, load_agent_llm_configs,
)
```

This makes the API package depend on `langgraph`, `langchain-openai`, `celery`, and `chromadb` — the entire worker dependency tree. The API can't be deployed without the worker. This defeats the purpose of package separation and means:
- API container image must include all worker deps
- API restarts on worker dep changes
- Testing the API in isolation requires the full worker dependency tree
- The Celery task path (`run_agent_task`) is unused — the API calls `LLMService` inline

**This is the single biggest architectural debt.** The API should call the worker via HTTP (or at minimum via a thin adapter), not import its internals. -->

<!-- ### P2: `node_utils.py` is 1340 lines — a God Helper module

This file handles: LLM creation, usage extraction, request context, all nested-state getters and builders (routing, planner, execution, governance, hitl, auth_probe), step output management, context summary composition, branch execution context messages, synthesis review context, fallback context, governance context, logging serialization, and more.

Every node depends on it. Any change to any state shape ripples through it. It's the single point of coupling in the worker. This should be decomposed into:
- State accessors (per-state-type files or a state namespace)
- LLM factory
- Message builders (per-node-group context builders)
- Logging helpers -->
<!-- 
### P3: GraphState is a 160-line TypedDict with 16+ `NotRequired` fields

`GraphState` carries planner, execution, routing, governance, hitl, auth_probe — essentially the entire application state in one flat dict. Every node receives the entire world and returns partial updates. There's no encapsulation. The pattern of `get_X_state(state)` → `build_X_state_update(state, ...)` is repeated 7 times for different sub-states, all in `node_utils.py`.

The problem: any node can silently stomp any field, and there's no type-safety on the return dicts from nodes (they return `dict[str, Any]`). LangGraph merges by shallow dict update, so a typo in a key name creates a silently orphaned field. -->

### P4: Safety modules are stubs

`guardrails.py`, `cost_tracker.py`, `output_filter.py` are placeholder files with docstrings only. The preflight guardrail node exists but delegates to what appears to be a simple check — the real guardrails (content filtering, prompt injection defense, cost limits) are not implemented. Given that this system processes arbitrary user input and makes LLM calls with configurable token limits, this is a real risk.

### P5: `InMemorySaver` checkpointer loses state on restart

`LLMService.__init__` creates an `InMemorySaver()` for HITL interrupt/resume. This means:
- HITL state is lost on API restart
- Can't scale to multiple API processes (each has its own checkpointer)
- The Celery task path (`run_agent_task`) creates a fresh graph with no checkpointer, so HITL doesn't work through Celery at all

For production, this needs a persistent checkpointer (PostgreSQL, Redis, or SQLite).
<!-- 
### P6: Custom JWT implementation

`auth/jwt.py` implements JWT from scratch with HMAC-SHA256. This works, but:
- No token rotation strategy
- No `jti` (token ID) for per-token revocation
- The `exp` claim is checked at decode time, but the actual session enforcement is in Redis — so there are two independent expiry mechanisms that could diverge
- A standard library (`PyJWT` or `python-jose`) would handle edge cases (timing attacks on `exp`, algorithm confusion attacks) that a hand-rolled implementation might miss -->

### P7: Config coupling through worker pyproject.toml

Both the UI (`packages/ui/`) and the API (`packages/api/`) read settings from the worker's `pyproject.toml`. The UI reads Chainlit settings from there; the API reads LM settings from there. This means:
- You can't deploy the UI without access to the worker package
- Worker config changes can break other packages
- The CLAUDE.md says "Worker owns shared config" as a design decision, but it creates a hidden deployment dependency

### P8: No integration/e2e test coverage

50+ unit test files exist but only 1 e2e test file (`tests/e2e/test_scenarios.py`) and 1 integration test directory (empty). The most critical paths — the full graph execution, SSE streaming, chart rendering, HITL flow — are only testable by running the whole stack. This is a risk for refactoring.

---

## Architectural Observations

**Korean-first UI.** All user-facing strings, prompt templates, and much of the code comments are in Korean. This is clearly a Korean-market product. The architecture doesn't internationalize — strings are hardcoded, not in resource bundles. If multilingual support becomes a requirement, this will be expensive to retrofit.

**Two execution paths that diverge.** The API can call `LLMService` inline (streaming via `astream_events`) or dispatch to Celery (`run_agent_task`). The Celery path doesn't support HITL, doesn't stream, and creates a fresh graph per request. These two paths will continue to diverge. Pick one and commit — likely the inline path, since it supports the full feature set.

**Chart action endpoint is a mini-agent.** `POST /chart/action` in `main.py` runs LLM calls directly (`classify_chart_action_intent`, `generate_chart_config`, and potentially a full re-analysis via `_dispatch_reanalysis`). This is 200+ lines of business logic in the API main module. It should be extracted to a service or routed through the worker graph.

**The `service.py` re-export pattern.** `packages/worker/src/analytics_agent_worker/service.py` re-exports types from `worker.py` and `settings.py` so the API doesn't need to know internal module paths. This is a weak abstraction — it's still a direct import, just with a cleaner surface. A proper HTTP boundary would make this unnecessary.

---

## Recommendations (Priority Order)

<!-- 1. **Break the API→Worker import.** Introduce a thin HTTP client adapter in the API that calls the worker's chat endpoint. Move `classify_chart_action_intent` and `generate_chart_config` into a shared utility or make the API call the worker for chart actions. This is the highest-impact change because it unlocks independent deployment and testing. -->
<!-- 
2. **Decompose `node_utils.py`.** Split into `state_accessors.py`, `llm_factory.py`, `context_builders.py`, `log_helpers.py`. Each under 300 lines. This makes the graph nodes' dependency surface explicit and reduces blast radius of state shape changes. -->

3. **Replace `InMemorySaver` with persistent checkpointer.** At minimum, use `SqliteSaver` from `langgraph-checkpoint-sqlite`. For multi-process deployment, use `PostgresSaver` from `langgraph-checkpoint-postgres`.

<!-- 4. **Replace custom JWT with PyJWT.** Small change, big safety improvement. Add `jti` for per-token revocation. Unify expiry with Redis TTL. -->

5. **Implement safety stubs.** At minimum: cost tracking with per-run token limits, basic prompt injection detection in preflight_guardrail, and output filtering in governance_pii_checker.

6. **Add contract tests for SSE protocol.** The SSE event protocol (`{token}`, `{type: "chartjs"}`, `{type: "hitl"}`, `{done: true}`) is the most critical integration contract and has zero test coverage. Write tests that verify the API emits the correct event sequence for each graph path.

7. **Choose one execution path.** Eliminate the Celery task path or make it feature-equivalent. Currently it's a maintenance burden with no clear use case (the inline path does everything the Celery path does, plus streaming and HITL).

---

## Summary

The architecture is sound at the package boundary level but the API→Worker import breaks the most important boundary. The graph design is sophisticated and handles real edge cases (review retry, artifact buffering, HITL), but the shared state pattern (one 16-field TypedDict, one 1340-line utility file) creates tight coupling that will make the graph harder to extend. Safety and persistence are the biggest gaps for production readiness.