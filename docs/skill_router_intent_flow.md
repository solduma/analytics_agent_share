# Skill Router Intent Flow Report

## Overview

`skill_router.py` itself does not perform first-pass natural-language intent classification.
Its role is narrower and more deterministic:

- `requirements_segmenter_agent` converts the current request into requirement segments.
- `planner_agent` decides whether the request is executable and emits a step-by-step `plan`.
- `skill_router` reads the current planner step and exposes `routing.selected_branch`.
- `graph.py` then routes that branch either to a direct execution node or to the gated path
  (`semantic_extractor -> auth_check -> gated skill`).

Because of that, the practical "intent classification flow" around `skill_router.py` is the
combined flow from segmentation through planning, branch selection, gated execution, review,
and possible loop-back to the next planner step.

## Mermaid

```mermaid
flowchart TD
    A["User request"] --> B["history_loader<br/>load prior thread history"]
    B --> C["preflight_guardrail<br/>sanitize current turn and block unsafe early exits"]
    C -->|"interrupt"| Z["history_saver -> END"]
    C -->|"pass"| D["requirements_segmenter_agent<br/>split request into requirement segments"]

    D --> E["planner_agent<br/>decide sufficient_info and build plan[]"]
    E -->|"sufficient_info=false"| Z
    E -->|"sufficient_info=true"| F["skill_router<br/>read planner[current_step_index].route"]

    F --> G{"selected_branch"}
    G -->|"report_agent"| H["report_agent"]
    G -->|"files_agent"| I["files_agent"]
    G -->|"export_agent"| J["export_agent"]
    G -->|"viz_agent"| K["viz_agent"]
    G -->|"sqldb_agent / query_agent / in_house_model_agent"| L["semantic_extractor"]
    G -->|"missing or unsupported"| Z

    L --> M["auth_check<br/>validate authorization and readiness"]
    M -->|"unauthorized or incomplete"| Z
    M -->|"sqldb_agent"| N["sqldb_agent"]
    M -->|"query_agent"| O["query_agent"]
    M -->|"in_house_model_agent"| P["in_house_model_agent"]

    H --> Q["synthesize_reviewer"]
    I --> Q
    J --> Q
    K --> Q
    N --> Q
    O --> Q
    P --> Q

    Q -->|"retry_same_step"| F
    Q -->|"advance_to_next_step"| F
    Q -->|"review_retry_exhausted"| R["fallback_agent"]
    Q -->|"plan_completed or terminal pass"| S["governance_pii_checker_agent"]

    R --> S
    S --> Z
```

## What `skill_router.py` Actually Does

Source: [skill_router.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/nodes/skill_router.py)

`skill_router` has three concrete responsibilities:

1. Read the current planner step from `planner.plan[current_step_index]`.
2. Copy the planner step's `route` into routing state as `selected_branch`.
3. Derive `skill_route` only for gated branches that require downstream authorization logic.

The mapping is:

| Planner route | `selected_branch` | `skill_route` | Next graph routing |
|---|---|---|---|
| `report_agent` | `report_agent` | `""` | direct to `report_agent` |
| `files_agent` | `files_agent` | `""` | direct to `files_agent` |
| `export_agent` | `export_agent` | `""` | direct to `export_agent` |
| `viz_agent` | `viz_agent` | `""` | direct to `viz_agent` |
| `sqldb_agent` | `sqldb_agent` | `sql_agent` | `semantic_extractor -> auth_check -> sqldb_agent` |
| `query_agent` | `query_agent` | `query_agent` | `semantic_extractor -> auth_check -> query_agent` |
| `in_house_model_agent` | `in_house_model_agent` | `in_house_model_agent` | `semantic_extractor -> auth_check -> in_house_model_agent` |

## Detailed Flow Notes

### 1. Segmentation and planning happen before routing

`skill_router` does not inspect the raw user utterance directly.
The branch decision is already embedded in the planner output:

- `requirements_segmenter_agent` structures the user request.
- `planner_agent` emits a normalized `plan`.
- each plan step contains a `route`.

That means the semantic interpretation step lives mostly in `planner_agent`, not in `skill_router`.

### 2. `skill_router` is a state projection node

The node is intentionally thin:

- it does not call an LLM
- it does not re-rank branches
- it does not inspect data readiness
- it simply exposes the current step's route into `routing`

This keeps the routing handoff deterministic and easy to audit.

### 3. Direct branches vs gated branches

There are two branch families after `skill_router`.

Direct branches:

- `report_agent`
- `files_agent`
- `export_agent`
- `viz_agent`

These go straight from graph routing into the target node.

Gated branches:

- `sqldb_agent`
- `query_agent`
- `in_house_model_agent`

These first pass through:

- `semantic_extractor`
- `auth_check`

This extra path exists because those skills need structured execution payloads and readiness checks.

### 4. Reviewer loop returns to `skill_router`

After each branch completes, `synthesize_reviewer` decides whether to:

- retry the same step
- advance to the next planner step
- fall back
- finish and hand off to governance

Both `retry_same_step` and `advance_to_next_step` loop back to `skill_router`.
This means `skill_router` is not just a one-time router; it is the re-entry point for multi-step plans.

## Why This Matters

If someone reads `skill_router.py` in isolation, it can look like the routing logic is too small to
explain the whole behavior. The actual intent flow is distributed:

- request interpretation: `requirements_segmenter_agent`, `planner_agent`
- branch exposure: `skill_router`
- branch materialization: `graph._route_after_skill_router()`
- gated authorization path: `semantic_extractor`, `auth_check`
- iterative execution loop: `synthesize_reviewer`

So the right mental model is:

`planner decides`, `skill_router publishes`, `graph routes`, `reviewer loops`.

## Key References

- [skill_router.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/nodes/skill_router.py)
- [graph.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/graph.py)
- [planner_agent.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/nodes/planner_agent.py)
- [requirements_segmenter_agent.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/nodes/requirements_segmenter_agent.py)
- [auth_check.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/nodes/auth_check.py)
- [semantic_extractor_agent.py](/Users/a453866/Python/analytics_agent/packages/worker/src/analytics_agent_worker/agent/nodes/semantic_extractor_agent.py)
