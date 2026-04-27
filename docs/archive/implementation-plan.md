# Implementation Plan: Interactive Dashboard

Reference PRD: `docs/prd-chartjs-interactive-dashboard.md`

Epics are ordered by dependency. Each epic must be complete and tested before the next begins.
`[ ]` = not started · `[X]` = done and tested

---

## Epic 1 — Multi-Canvas Grouping & Full Chart.js Type Support

> **Goal:** A dashboard request produces one `cl.CustomElement` containing all charts, rendered correctly for any Chart.js type and axis scale. No interactive features yet — read-only output only.
> **Test gate:** (1) Request a 3-chart dashboard with mixed types (bar, pie, radar). Verify one widget appears, all three canvases render, and no console errors occur for any type. (2) Simulate a stream with `chartjs` events but no `dashboard_filter` events — verify charts render correctly and the filter bar is simply absent (no errors, no broken state).

### Worker — chart generator refactor

- [X] Extract chart config generation from `report_agent.py` into `packages/worker/src/analytics_agent_worker/agent/tools/chart_generator.py`
- [X] Extend `ChartOutput` Pydantic model (structured output schema) to include `needs_reanalysis: bool` and `reason: str | None` fields alongside the existing `should_render`, `title`, `config` fields
- [X] Update chart generator system prompt to enumerate all supported Chart.js `type` values: `bar`, `line`, `scatter`, `bubble`, `pie`, `doughnut`, `polarArea`, `radar`, mixed
- [X] Update structured output schema to enumerate all `scales[*].type` values: `linear`, `logarithmic`, `category`, `time`, `timeseries`, `radialLinear`
- [X] Add post-generation validation: reject configs missing a recognised `type` field and retry once
- [X] Update `viz_agent.py` to call `chart_generator.generate_chart_config()` instead of inline logic
- [X] Add `filtered_by` field to the `chartjs_artifact` custom event payload

### Worker — SSE: `dashboard_filter` event

**Event contract (pin here, tested at the Epic 1 gate):**

| Event | Carries | Consumer responsibility |
|---|---|---|
| `chartjs` | Chart config + `filtered_by` (list of filter IDs that link this chart to filters) | Always required — charts do not render without it |
| `dashboard_filter` | Filter definition (id, type, label, dimension, options/min/max, default) | Required for filter bar — **without it, `filters = []` and the filter bar is not rendered, but all charts still render correctly** |

These two event types are a single logical unit; they are always produced and consumed together. `main.py` forwarding and `app.py` collection of both types are **mandatory** — not optional extensions — and must ship in the same deployment as the worker change that starts emitting them. Partial deployment (worker emits `dashboard_filter`; API or UI not yet updated) is the defined degraded state: charts still work, filter bar absent.

- [X] Define `dashboard_filter` SSE event schema in `state.py` or a new `artifacts.py`
- [X] Update `report_agent.py` to emit `dashboard_filter` custom events for shared dimensions when drawing a multi-chart dashboard

### API — SSE forwarding

- [X] Forward `dashboard_filter` events from the worker stream through `main.py` as `{"type": "dashboard_filter", "filter": {...}}` — **required in the same PR as the worker change**

### UI — `app.py` grouping

- [X] Collect `filter_events` alongside `chartjs_events` during stream consumption — **required in the same PR as the worker change**
- [X] Attach stable IDs to chart events (`chart-0`, `chart-1`, …) and filter events (`filter-0`, `filter-1`, …)
- [X] Rename `filtered_by` → `filteredBy` in each chart event dict when constructing the `charts` prop (worker emits snake_case; JS component expects camelCase)
- [X] Emit one `cl.CustomElement` with `{"charts": [...], "filters": [...], "dashboardId": f"{thread_id}-{message_id}"}` when `len(chartjs_events) >= 1 or len(filter_events) >= 1`
- [X] Keep existing no-op path when both lists are empty

### UI — `ChartJS.jsx` restructure

- [X] Replace the current single-canvas component with a `ChartGrid` rendering `ChartCard` components (read-only shell; no interactive features yet)
- [X] `ChartCanvas` sub-component: pass `config` verbatim to `new window.Chart(canvas, config)` — remove any type-specific branches
- [X] Key `ChartCard` by `chart.id` (not array index)
- [X] Implement backward-compatibility shim: if `props.config` present and `props.charts` absent, normalise to `charts = [{id: "chart-0", config, title, filteredBy: []}]`, `filters = []`
- [X] CSS grid layout: 1 chart → 100%; 2 charts → 50/50; 3+ → `auto-fill minmax(360px, 1fr)`

### UI — bundle

- [X] Add `chartjs-adapter-date-fns` to `chartjs.bundle.js` build config for `time`/`timeseries` scale support
- [X] Verify bundle loads correctly in the Chainlit `public/` static serve path

---

## Epic 2 — Element-Level Edit Mode (Edit Toggle · Canvas Selection · Element Chat · Remove)

> **Goal:** The dashboard widget has a pencil/✓ edit-mode toggle. In edit mode, canvases are selectable (multi-select) and an element-wide chat input handles chart editing, adding new charts, and adding filter controls — all via a single `POST /chart/action` endpoint. Each card also has a ✕ remove button at all times.
> **Test gate:** On a 3-chart dashboard: (1) hover widget — pencil icon becomes opaque; (2) click pencil — edit mode activates, ✓ appears, chat visible, canvases show drop-shadow; (3) click Chart 2 — inset shadow + tint applied; (4) click Chart 2 again — deselected, raised shadow returns; (5) select Chart 2 + Chart 3, type "change to line chart" — only charts 2 and 3 update; (6) deselect all, type "make all bars blue" — all 3 charts update; (7) type an add-chart instruction — new card appears; (8) trigger a re-analysis edit — ReanalysisNotice appears in chat area; (9) remove Chart 3 via ✕ — grid reflows to 2 cards; (10) click ✓ — edit mode exits, chat hidden, shadows cleared.

### API — `POST /chart/action` endpoint

- [X] Add `POST /chart/action` route to `main.py` with JWT auth (same middleware as `/chat/*`)
- [X] Define `ChartActionRequest` (`dashboard_id`, `instruction`, `chart_ids: list[str] | None`, `current_configs: list[{id, config}]`, `filters: list`); `user_id` and `thread_id` must **not** be accepted from the request body — extract from the validated JWT claims only
- [X] Define `ChartActionResponse` with discriminated `action` field:
  - `action: "edit"` → `{results: [{id, config, title}], reanalysis_triggered: bool}`
  - `action: "add"` → `{id: str, title, config, filteredBy, newFilters, reanalysis_triggered: bool}`
  - `action: "filter"` → `{id: null, newFilters: [...], reanalysis_triggered: false}`
- [X] Server-side ownership check: verify `dashboard_id` was produced from a thread belonging to the authenticated user
- [X] For the edit path only: resolve `chart_ids = null` to all chart IDs in `current_configs` before processing; add/filter paths ignore `chart_ids`
- [X] Backend classifies intent (edit / add / filter) via an LLM call that receives the instruction and current dashboard context (`current_configs` + `filters`); classification and config generation may be a single structured-output call or two sequential calls — implementation choice, but the `action` in the response must always reflect the backend's classification
- [X] Config-only path: call `chart_generator.generate_chart_config()` for each target chart with its `current_config` as context
- [X] Full re-analysis path: on `needs_reanalysis=True` (from `ChartOutput` structured output), dispatch `run_agent_task` via Celery and await result
- [X] For add-chart response: generate an opaque backend ID for the new chart (e.g. `str(uuid4())[:8]`); return it as `id` in the response; frontend uses this as `chart.id` in state
- [X] Handle filter-only instruction: return `action: "filter"`, non-empty `newFilters`, no `config`
- [X] Set server-side timeouts: 30 s for config-only path; 120 s for re-analysis path (Celery dispatch + await); client uses a single 125 s HTTP timeout

### UI — edit mode toggle

- [X] Add `EditModeToggle` component (✎ icon) positioned absolute top-right of the widget
- [X] Default opacity: 30%; on hover: 100%; use CSS transition
- [X] On click (✎ → ✓): set `editMode = true`; apply `box-shadow: 0 4px 12px rgba(0,0,0,0.15)` to all ChartCards
- [X] On click (✓ → ✎): set `editMode = false`; clear `selectedChartIds`; remove shadows and tints; hide `ElementWideChat`

### UI — canvas selection

- [X] In edit mode, make each `ChartCard` clickable (cursor: pointer)
- [X] On card click: toggle membership in `selectedChartIds` Set
- [X] Selected style: `box-shadow: inset 0 2px 8px rgba(0,0,0,0.25)` + `background: rgba(accent, 0.08)`
- [X] Unselected style (edit mode): `box-shadow: 0 4px 12px rgba(0,0,0,0.15)` (raised)
- [X] View mode: no shadow styling on cards

### UI — `ElementWideChat` component

- [X] Render `ElementWideChat` below the chart grid only when `editMode === true`
- [X] `<textarea>` placeholder: `"Edit selected charts or add a new one…"`
- [X] On Send: set `chatLoading = true`, `chatError = null`; disable Send button; pass `chart_ids: [...selectedChartIds]` when selection is non-empty, else `chart_ids: null`; always pass full `current_configs` and `filters`
- [X] On success `action === "edit"`: set `chatLoading = false`; update `charts[i].config` for each entry in `results` (matched by `results[i].id`); clear input
- [X] On success `action === "add"`: set `chatLoading = false`; append `{id, title, config, filteredBy}` to `charts` state; merge any `newFilters`; grid reflows; clear input
- [X] On success `action === "filter"`: set `chatLoading = false`; merge `newFilters` into `filters` state (skip duplicate IDs); initialise `filterValues` entries from each filter's `default`; clear input
- [X] On any success: show `ReanalysisNotice` in chat area when `reanalysis_triggered: true`
- [X] On error: set `chatLoading = false`, `chatError = <message>`; re-enable input

### UI — remove button

- [X] Add `RemoveButton` (✕) to `CardHeader`; visible at all times (view mode and edit mode)
- [X] On click: remove card from `charts` state; grid reflows; clear from `selectedChartIds` if present

---

## Epic 3 — Add-Chart / Add-Filter via Element-Wide Chat

> **Goal:** The element-wide chat (introduced in Epic 2) fully handles add-chart and add-filter instructions via the same `POST /chart/action` endpoint — no separate endpoint is needed. The backend classifies intent from the instruction and returns the appropriate `action` field. No new UI component is required.
> **Test gate:** (1) In edit mode, type "add a scatter plot of X vs Y" with no canvas selected — new card appears; (2) type "add a department filter" — filter control appears, no new chart card; (3) add a chart whose `filteredBy` references an unknown filter — that filter also appears in the bar.

### API — `POST /chart/action` (add / filter paths)

These are handled by the same endpoint defined in Epic 2. The additional tasks for Epic 3 are:

- [X] Verify backend intent classifier correctly distinguishes add-chart vs. add-filter instructions from edit instructions
- [X] Config-only path for add-chart: call `chart_generator.generate_chart_config()` with full dashboard context (all existing charts + instruction)
- [X] Full re-analysis fallback for add-chart: same `needs_reanalysis` pattern as edit path
- [X] Filter-only instruction path: return `action: "filter"`, `id: null`, non-empty `newFilters`, `reanalysis_triggered: false`
- [X] New chart whose `filteredBy` references unknown filter IDs: auto-populate `newFilters` with those filter definitions

### UI — `ElementWideChat` (add / filter response handling)

These are handled by the same component defined in Epic 2. Epic 3 verifies:

- [X] `action === "add"` with `id != null`: new card appended to `charts`; `newFilters` merged into `filters`; `filterValues` initialised from each filter's `default`
- [X] `action === "filter"`: no new chart card; `newFilters` merged into `filters`; filter bar appears if previously empty
- [X] Grid reflows correctly after append (1-card → 2-card → 3+ card layout transitions)

---

## Epic 4 — Cross-Canvas Filters

> **Goal:** The filter bar above the chart grid allows the user to slice all linked charts simultaneously via dropdown and range controls. No backend call on filter change.
> **Test gate:** (1) Select a dropdown filter value — only linked charts update, unlinked charts unchanged; (2) drag a range slider — linked time-series charts update; (3) a chart with `filteredBy: []` is completely unaffected by any filter; (4) filter bar absent when `filters` is empty.

### UI — `applyFilters` pure function

- [X] Implement `applyFilters(config, filteredBy, filterValues, filters) → config`
- [X] Dropdown logic: include data points where `dataPoint[dimension] === selectedOption`, or all when `"All"`
- [X] Range logic: include data points where `min <= dataPoint[dimension] <= max`
- [X] Return original config reference unchanged when `filteredBy` is empty (no-op fast path)
- [X] Unit-test `applyFilters` in isolation with fixture configs

### UI — `FilterBar` component

- [X] Add `FilterBar` above `ChartGrid`; render only when `filters.length > 0`
- [X] `DropdownFilter`: `<select>` element bound to `filterValues[id]`; on change update `filterValues` in state
- [X] `RangeFilter`: dual-handle range slider bound to `filterValues[id]` (`[min, max]` tuple where each is `number | string`); display current range values as text
- [X] On any filter change, recompute `filteredConfig` for all charts where `filteredBy` includes the changed filter ID; pass new `filteredConfig` to affected `ChartCanvas` instances
- [X] Verify no network request is made on filter change (pure client-side)

### UI — `ChartCanvas` filtered config wiring

- [X] `ChartCanvas` receives `filteredConfig` (derived) instead of raw `chart.config`
- [X] `useEffect` watches `filteredConfig`; on change destroy old Chart.js instance and create new one; cleanup function must **always** call `chart.destroy()` — including on component unmount — to prevent canvas/WebGL context leaks
- [X] `RangeFilter` onChange must be debounced (≥100 ms) to avoid triggering destroy/recreate on every slider tick

---

## Epic 5 — Drag-and-Drop Canvas Reordering

> **Goal:** Chart cards can be reordered by dragging. Chart.js instances are preserved across reorders (no canvas recreation).
> **Test gate:** (1) Drag Card 3 to position 1 — order updates correctly; (2) verify no canvas flicker during reorder (Chart.js instance not destroyed); (3) filter linkage is preserved after reorder; (4) reorder works in both view mode and edit mode.

### UI — drag-and-drop

- [X] Add drag-handle icon (`⠿`) to `CardHeader`; visible on card hover
- [X] Make `ChartCard` draggable via HTML5 Drag and Drop API (`draggable`, `onDragStart`, `onDragOver`, `onDrop`)
- [X] On drop: reorder `charts` state using insertion semantics (move the dragged card to the drop index, shifting other cards) — not a simple two-entry swap
- [X] Visual feedback: dragged card semi-transparent; drop target card shows highlighted border
- [X] Confirm `ChartCard` is keyed by `chart.id` throughout (prerequisite from Epic 1); verify in a test that `ChartCanvas` `useEffect` does not fire on reorder when config is unchanged
