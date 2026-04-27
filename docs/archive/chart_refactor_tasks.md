# Chart Subsystem Refactoring Tasks

Status: Archived historical execution record. Superseded for the remaining ChartJS/frontend work by `docs/chartjs_bundler_decomposition_tasks.md`.

Generated from planner + three rounds of reflector review. All blockers and caveats resolved.

---

## Phase 1 — Canonicalize `chart_generator.py`

> Two diverged forks of `generate_chart_config` are both live: `tools/chart_generator.py`
> (imported by `viz_agent.py`) and `agent/tools/chart_generator.py` (imported by `main.py`).
> `tools/chart_action_classifier.py` has zero callers and is dead code.
> **`tools/` itself is NOT empty — it contains six other active modules. Do not delete it.**

- [X] **1.1** Grep the entire repo for any import of `analytics_agent_worker.tools.chart_action_classifier`
      (relative and absolute). Confirm zero callers. Delete
      `packages/worker/src/analytics_agent_worker/tools/chart_action_classifier.py`.
      This deletion is intentional — the active version lives at `agent/tools/chart_action_classifier.py`.
      Also check `tests/unit/test_chart_action_classifier.py` for any `monkeypatch.setattr()` or
      `patch()` calls targeting `analytics_agent_worker.tools.chart_action_classifier.*` and update
      them to `analytics_agent_worker.tools.chart_action_classifier.*`.

- [X] **1.2** Read both `tools/chart_generator.py` and `agent/tools/chart_generator.py` side by side
      and confirm the following divergences (do not start 1.3 until verified):
      - `tools/` has `_logger.warning()` on missing prompt; `agent/tools/` silently returns `None`.
      - `tools/` retry: `not result.charts or any(...)`. `agent/tools/` missing `not result.charts`.
      - `agent/tools/` already has `OutputParserException` catch on the first call — do NOT add a
        second copy.
      - `tools/` uses `_logger`; `agent/tools/` uses `logger`. **Canonical name: `logger`** (the
        name already used in the target file). Rename `_logger` references if they appear after merge.

- [X] **1.3** Apply exactly three targeted changes to
      `packages/worker/src/analytics_agent_worker/agent/tools/chart_generator.py`:
      1. Replace silent `return None` on missing prompt with `logger.warning("...")`-then-return.
      2. Add `not result.charts` to the retry guard: `not result.charts or any(...)`.
      3. Confirm all logger references use `logger` (not `_logger`).
      Do NOT touch the existing `OutputParserException` handling — it is already correct in this file.

- [X] **1.4** Update `packages/worker/src/analytics_agent_worker/agent/nodes/viz_agent.py` to import
      `generate_chart_config` from `analytics_agent_worker.tools.chart_generator`
      instead of `analytics_agent_worker.tools.chart_generator`.

- [X] **1.5** Delete `packages/worker/src/analytics_agent_worker/tools/chart_generator.py`.
      Do NOT delete the `tools/` directory — it contains six other active modules
      (`node_utils.py`, `chainlit_store.py`, `python_sandbox.py`, `report_tools.py`,
      `sql_executor.py`, `suggested_questions.py`). Remove only this one file.

- [X] **1.6** Run `uv run pytest tests/unit/` to confirm no import breakage.

---

## Phase 2 — Create `core/chart_schemas.py` for Chart Domain Types

> Scope: move only `ChartItem`/`ChartOutput` to `core/chart_schemas.py`. Sentinel types
> (`ChartJSArtifact` etc.) stay in `worker.py` — pure in-process stream markers that
> never cross a package boundary.

- [X] **2.1** Audit field definitions before moving anything:
      - `ChartItem`, `ChartOutput` in `agent/tools/chart_generator.py` (post Phase 1)
      - `ChartConfigEntry`, `FilterDefinition` in `packages/core/src/analytics_agent_core/state.py`
      Note: `ChartOutput` already references `FilterDefinition` — after the move,
      `chart_schemas.py` will import `FilterDefinition` from `analytics_agent_core.state`
      (intra-package import, fine).
      Confirm `ChartItem`/`ChartOutput` are structurally distinct from `ChartConfigEntry`.

- [X] **2.2** Create `packages/core/src/analytics_agent_core/chart_schemas.py` containing:
      - `ChartItem`
      - `ChartOutput`
      Use Pydantic `BaseModel` matching the pattern in `state.py`. Preserve all `Field(...)`
      descriptions — these types are used with `.with_structured_output()` and the field
      descriptions feed the LLM schema.

- [X] **2.3** Check `packages/core/src/analytics_agent_core/__init__.py`. If the package uses
      an explicit `__all__` or re-exports modules there, add `chart_schemas` to it so that
      `from analytics_agent_core.chart_schemas import ChartItem` resolves correctly for Pyright
      and at runtime in the uv workspace.

- [X] **2.4** Update `packages/worker/src/analytics_agent_worker/agent/tools/chart_generator.py`
      to import `ChartItem`, `ChartOutput` from `analytics_agent_core.chart_schemas`.
      Remove local definitions.

- [X] **2.5** Verify `packages/api/src/analytics_agent_api/main.py` requires no changes.
      `main.py` uses `generate_chart_config()` by return type only — it does not import
      `ChartItem`/`ChartOutput` directly. Sentinel types stay in `worker.py`; `main.py`
      continues importing them from there. No new imports needed.

- [X] **2.6** Update test files that import `ChartItem`/`ChartOutput` directly from
      `analytics_agent_worker.tools.chart_generator`. Change those type import lines
      to `analytics_agent_core.chart_schemas`. Files to update:
      - `tests/unit/test_chart_generator.py`
      - `tests/unit/test_add_chart.py`
      - `tests/unit/test_add_filter.py`
      - `tests/unit/test_chart_config_only_edit.py`
      - `tests/unit/test_chart_scale_support.py`
      - `tests/unit/test_chart_type_support.py`
      - `tests/unit/test_reanalysis_edit.py`
      Note: `monkeypatch.setattr()` targets in these files (`create_chat_llm`, `read_prompt_text`)
      remain at `analytics_agent_worker.tools.chart_generator.*` — those do not need to change.

- [X] **2.7** Run `uv run ruff check --fix && uv run ruff format` and `uv run pytest tests/unit/`.

---

## Phase 3 — Explicit `ArtifactBuffer` in `worker.py`

> `viz_agent.py`'s `NODE_NAME = "analysis.viz_agent"` is used for logging only. The graph
> registers the node as `"viz_agent"` (in `graph.py`). The constant must match the registration
> name or the buffer reset silently stops working.
>
> **Type contract:** `ArtifactBuffer` must store and flush sentinel instances
> (`ChartJSArtifact`, `DashboardFilterArtifact`), NOT plain dicts. Both `main.py` and
> `test_worker_chart_buffering.py` use `isinstance(chunk, ChartJSArtifact)` checks on the
> flushed values. Returning `list[dict]` from `flush()` would silently break these checks.

- [X] **3.1** Read `packages/worker/src/analytics_agent_worker/agent/graph.py` and confirm the
      exact string used to register the viz_agent node. Expected: `"viz_agent"`.

- [X] **3.2** Add to `packages/worker/src/analytics_agent_worker/agent/worker.py`:
      ```python
      _VIZ_AGENT_NODE_NAME = "viz_agent"  # graph registration name; NOT viz_agent.NODE_NAME
      ```
      Replace every raw string comparison against this node name with `_VIZ_AGENT_NODE_NAME`.

- [X] **3.3** Extract buffer state and lifecycle into an `ArtifactBuffer` class at the top of
      `worker.py` (or in a new `agent/artifact_buffer.py` if it grows beyond ~60 lines).
      Expose exactly three methods with these signatures:
      - `reset() -> None` — clears all buffers; called only inside the
        `_is_top_level_langgraph_node_event`-gated viz_agent branch (preserve existing gate)
      - `add(event_name: str, payload: dict) -> None` — constructs the appropriate sentinel
        (`ChartJSArtifact` or `DashboardFilterArtifact`) from `payload` and appends it to the
        correct internal list
      - `flush() -> list[ChartJSArtifact | DashboardFilterArtifact]` — returns accumulated
        sentinel instances in emit order and clears all buffers
      Instantiate `ArtifactBuffer()` at the top of `_astream_v2_events` (per-call, not on `self`).
      The caller (`_astream_v2_events`) then yields the instances from `flush()` directly — no
      dict conversion — preserving the `isinstance` checks downstream.

- [X] **3.4** Add `logger.debug(...)` calls inside `reset()`, `add()`, and `flush()`.
      Log artifact type and count only — not the full payload.

- [X] **3.5** Add a docstring to `ArtifactBuffer` stating: which node name triggers `reset()`,
      which LangGraph custom event names populate it, and which node triggers `flush()`.

- [X] **3.6** Confirm `tests/unit/test_worker_chart_buffering.py` still passes. The test calls
      `_astream_v2_events` directly and checks `isinstance(item, ChartJSArtifact)` on yielded
      values — these checks must still hold after the `ArtifactBuffer` extraction.

- [X] **3.7** Run `uv run pytest tests/unit/`.

---

## Phase 4 — Observable `_match_chart_ids()` Fallback

- [X] **4.1** In `packages/api/src/analytics_agent_api/main.py`, add a `logger.info()` call
      on the fallback branch inside `_match_chart_ids()`. Use only variables that actually
      exist in scope at that point. The fallback branch has access to: the current
      `FilterDefinition` object (call it `filter_def`), `configs` (the list of `ChartConfigEntry`),
      and the locally computed `options_set` / `matched` sets. A concrete log line:
      ```python
      logger.info(
          "_match_chart_ids: no label overlap for filter %r; "
          "falling back to all %d chart(s)",
          filter_def.id, len(configs),
      )
      ```
      Use `logger.info()`, not `logger.warning()` — the fallback fires in normal usage and
      `WARNING` would generate false-positive noise.

- [X] **4.2** Add a comment block above `_match_chart_ids()` explaining:
      - What "label overlap" means: case-insensitive intersection of filter option labels and
        the chart's first dataset label array (`config["data"]["labels"]`)
      - Why fallback-to-all is the chosen UX default: ambiguous scope → apply everywhere
      - That the frontend mirrors this behavior via `ChartJS.jsx`'s `fallbackChartIds` logic

---

## Phase 5 — Decompose `ChartJS.jsx`

> Existing Vite build at `packages/ui/frontend/vite.config.js` produces `chartjs.bundle.js`
> (Chart.js IIFE only). Phase 5 bundler work must be separate and must not disturb this build.

- [X] **5.0** **(Prerequisite gate)** Verify whether Chainlit's custom elements runtime supports
      ES module `import` between sibling files under `public/elements/`. Check the Chainlit
      version in `packages/ui/pyproject.toml`, read its release notes or source for how it
      serves custom element files, and if needed test with a minimal two-file JSX pair.
      - If native multi-file imports **are** supported: proceed with 5.1–5.8.
      - If **not** supported: add a separate bundler entry point for JSX components
        (distinct from the existing `vite.config.js`). Do not split files without a working
        import mechanism. Defer 5.1–5.8 until the build system is in place.
        Outcome: local env is on Chainlit 2.10.0, whose frontend fetches `/public/elements/${name}.jsx`
        as a single source blob (`.venv/.../index-Dfxzo6t5.js`); sibling-file ESM imports are therefore
        not proven/supported here. Treat Phase 5 extraction as bundler-gated and add a separate JSX bundler
        entry point before 5.1–5.8.

- [X] **5.1** Read `ChartJS.jsx` fully and finalize props contracts for each extracted unit:
      - `FilterBar` — props: `filters`, `filterValues`, `onFilterChange`
      - `ChartCard` — props: `chart`, `isSelected`, `onSelect`, `onRemove`, `cardRef`
      - `AddChartDialog` — props: `position`, `onClose`, `onAdd`
      - `useFlipAnimation(cardRefs, charts)` — accepts the `cardRefs` map (chart id → ref) and
        `charts` array (for `useLayoutEffect` dependency); returns `{ capturePositions }` where
        `capturePositions()` snapshots current `getBoundingClientRect()` values into `prevRects`
      - `Dashboard` — top-level orchestration, state owner
      - `ChartJS` CustomElement wrapper — Chainlit lifecycle bridge + legacy compat shim
      Confirm the compat shim for legacy single-chart `config`/`title` props stays in `ChartJS.jsx`.

> Extraction note: sibling-file JSX/JS splits were prototyped locally, but under the current
> Chainlit 2.10.0 runtime they are not shippable. Until a dedicated JSX bundler exists,
> `ChartJS.jsx` must remain self-contained.

- [ ] **5.2** Extract `FilterBar` into `public/elements/FilterBar.jsx` (controlled component).
      Blocked pending a dedicated JSX bundler entry point for Chainlit custom elements.

- [ ] **5.3** Extract `ChartCard` into `public/elements/ChartCard.jsx`.
      Confirm Chart.js instance is initialized in `useEffect` tied to a `ref` on `ChartCard`
      itself, so canvas lifecycle survives the move. Blocked pending JSX bundling support.

- [ ] **5.4** Extract `AddChartDialog` into `public/elements/AddChartDialog.jsx`.
      Blocked pending JSX bundling support.

- [ ] **5.5** Extract FLIP animation into `public/elements/useFlipAnimation.js`.
      Implement signature: `useFlipAnimation(cardRefs, charts)` returns `{ capturePositions }`.
      `capturePositions()` stores `getBoundingClientRect()` results in a `prevRects` ref keyed
      by chart id. The `useLayoutEffect` (triggered by `charts` change) reads `prevRects` and
      applies invert+play transforms. Blocked pending JSX bundling support.

- [X] **5.5a** Roll back the unsupported sibling-file split and restore `ChartJS.jsx` to a
      self-contained runtime file so Chainlit 2.10.0 can load the custom element without
      module-resolution failures. Remove the temporary extracted sibling files after rollback
      so `ChartJS.jsx` is again the only live custom-element source for this path.

- [ ] **5.6** After JSX bundling support exists, reduce `ChartJS.jsx` to orchestration only
      (target: under 300 lines): top-level state, component composition, `CustomElement`
      lifecycle hooks, legacy compat shim.

- [X] **5.7** Verify `packages/ui/src/analytics_agent_ui/app.py` CustomElement props
      (`dashboardId`, `charts`, `filters`, `apiBase`) unchanged. No `app.py` edits expected.

- [X] **5.8** Keep Python source-inspection tests aligned with the architecture that actually
      ships. For the current rollback path, tests should continue to read `ChartJS.jsx` as the
      source of truth until a dedicated JSX bundler exists.
      Grep reference for impacted tests:
      ```bash
      grep -rl "JSX_PATH\|ChartJS.jsx\|AddChartDialog.jsx\|ChartCard.jsx\|FilterBar.jsx\|useFlipAnimation.js" tests/
      ```
      Update any extraction-specific assertions so they match the shipped single-file runtime.

- [ ] **5.9** Add a dedicated JSX/component bundler entry point for custom elements under
      `public/elements/`, distinct from the existing `chartjs.bundle.js` Vite build. Only after
      that bundler exists should 5.2–5.6 be resumed.
      Run the grep command above to catch all affected tests before resuming extraction work.

---

## Phase Ordering

```
Phase 1 (canonicalize chart_generator)
    │
    ▼
Phase 2 (create core/chart_schemas.py)
    │
    ├──▶ Phase 3 (ArtifactBuffer in worker)   ─┐
    │                                           │ can run in parallel
    └──▶ Phase 4 (_match_chart_ids logging)   ─┘
                        │
                        ▼
               Phase 5 (ChartJS.jsx decompose)
                  — requires 5.0 gate first —
```

Phases 3 and 4 have no data dependency on each other and can be done concurrently.
Phase 5 must come last and is gated on the import mechanism verification in 5.0.
