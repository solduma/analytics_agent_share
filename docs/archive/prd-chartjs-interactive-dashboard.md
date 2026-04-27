# PRD: Interactive Dashboard — Multi-Canvas Editing in ChartJS CustomElement

**Status:** Draft
**Date:** 2026-03-27
**Scope:** `packages/ui/frontend/src/chartjs/entry/ChartJS.jsx` (authored source), `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx` (generated artifact), `packages/api/`, `packages/worker/`

---

## 1. Background & Problem Statement

The current `ChartJS` Chainlit CustomElement renders one Chart.js chart per SSE event, supports only bar and line types, and is entirely read-only. When a user asks the agent to draw a dashboard (multiple charts), each chart appears as a separate, static `cl.CustomElement` message.

Users need to iterate on charts without re-running the full analysis pipeline. The desired UX is:
- All charts produced by a single "draw a dashboard" response are grouped into one interactive dashboard widget.
- The full breadth of Chart.js chart and axis types is available, not just bar and line.
- A transparent pencil icon on the widget enters edit mode, revealing a single element-wide chat input and making canvases click-selectable.
- The element-wide chat edits selected canvases (or all if none selected), adds new charts, or adds filter controls — all via a unified `/chart/action` endpoint.
- Charts can be removed from the dashboard at any time via a ✕ button on each card.
- Cross-canvas filters (dropdowns, range sliders) allow the user to slice all linked charts simultaneously.

---

## 2. Goals

1. **Multi-canvas grouping** — all `chartjs` SSE events from one agent response are rendered together inside one CustomElement as a grid of canvases.
2. **Full Chart.js type & axis support** — the rendering layer and the backend chart generator support every Chart.js chart type and every axis scale type, not just bar and line.
3. **Element-level edit mode** — a transparent pencil icon floats at the top-right of the dashboard widget. Hovering makes it opaque. Clicking it activates edit mode: the icon changes to ✓, an element-wide chat input appears at the bottom, and all canvases become selectable.
4. **Canvas multi-selection** — in edit mode each canvas card shows a drop-shadow (raised, selectable). Clicking a card selects it: the shadow inverts to an inset (depressed) style with a mild background tint. Clicking a selected card deselects it. Multiple cards can be selected simultaneously.
5. **Element-wide chat for edits and additions** — a single chat input, visible only in edit mode at the bottom of the widget, handles both editing existing charts and adding new ones. When canvases are selected the instruction targets only those canvases; when none are selected it targets all charts. Clicking ✓ exits edit mode and hides the chat.
6. **Remove chart** — each chart card has a ✕ remove button (always visible, not gated on edit mode).
7. **Conditional re-analysis on chart edits** — chart edits attempt a lightweight config-only update first; if the backend determines the existing data context is inadequate to satisfy the instruction, a full re-analysis is triggered instead.
8. **Cross-canvas filters** — dropdown and range filter controls are rendered above the chart grid; changing a filter value re-renders all canvases that declare themselves linked to that filter.
9. **Add filter controls after initial render** — new filter controls can be added to the filter bar after the dashboard is first drawn via the element-wide chat or as a side-effect of adding a chart that references a previously undefined filter.
10. **Drag-and-drop canvas reordering** — chart cards can be reordered within the grid by dragging.

---

## 3. Non-Goals

- Persisting dashboard edits to thread history (out of scope for this iteration).
- Authentication / authorization changes.
- Server-side filter evaluation (initial cut: client-side data filtering only).

---

## 4. User Stories

| ID | Story |
|----|-------|
| U1 | As a user, I ask "draw a sales dashboard" and see all charts rendered together in one dashboard widget. |
| U2 | As a user, I hover over the dashboard widget and see a pencil icon appear; I click it to enter edit mode. |
| U3 | As a user, in edit mode I click Chart 2 to select it (card depresses with a tint), type "change to a line chart" in the element chat, and only Chart 2 updates. |
| U4 | As a user, in edit mode with no canvas selected, I type "make all bars blue" and all charts are updated. |
| U5 | As a user, I click the ✓ icon to exit edit mode; the chat disappears and canvases are no longer selectable. |
| U6 | As a user, in edit mode I type "add a scatter plot of region vs. return rate" with no canvas selected, and a new canvas appears in the grid. |
| U7 | As a user, I click a remove button on a chart card to delete that chart from the dashboard. |
| U8 | As a user, I submit an edit that requires data not already in the current context, and the agent transparently runs a full re-analysis to satisfy the request. |
| U9 | As a user, I select "North" from a Region dropdown filter and all charts linked to that filter update to show only North data. |
| U10 | As a user, I drag a date range slider and all time-series charts update to the selected window. |
| U11 | As a user, I ask for a radar chart and it renders correctly alongside bar and pie charts on the same dashboard. |
| U12 | As a user, I type "add a department filter" in the element chat and a new dropdown appears in the filter bar. |
| U13 | As a user, I add a new chart that references a filter not yet in the bar, and the filter appears automatically. |
| U14 | As a user, I drag Chart 3 to the first position in the grid and the order persists for the rest of the session. |

---

## 5. Detailed Feature Specification

### 5.1 Multi-Canvas Dashboard Layout

**Grouping logic (backend/UI boundary):**
- The API already emits one `{"type": "chartjs", "config": {...}, "title": "..."}` SSE event per chart.
- `app.py` currently collects all `chartjs_events` from a single stream and renders each as an individual `cl.CustomElement`.
- **Change:** Collect all `chartjs_events` and `filter_events` from a stream and send them as one `cl.CustomElement` with `charts`, `filters`, and `dashboardId` props.

**New CustomElement prop contract:**
```jsonc
{
  "dashboardId": "<thread_id>-<message_id>",
  "charts": [
    {
      "id": "chart-0",
      "title": "Monthly Revenue",
      "config": { /* full Chart.js config — any type, any scale */ },
      "filteredBy": ["filter-region", "filter-date"]  // optional; links this canvas to filters
    },
    {
      "id": "chart-1",
      "title": "Product Mix",
      "config": { /* … */ },
      "filteredBy": []
    }
  ],
  "filters": [
    {
      "id": "filter-region",
      "type": "dropdown",
      "label": "Region",
      "dimension": "region",
      "options": ["All", "North", "South", "East", "West"],
      "default": "All"
    },
    {
      "id": "filter-date",
      "type": "range",
      "label": "Date Range",
      "dimension": "date",
      "min": "2024-01",
      "max": "2024-12",
      "step": "month",
      "default": ["2024-01", "2024-12"]
    }
  ]
}
```

**Layout:**
- 1 chart → full width (100%).
- 2 charts → two columns (50% each).
- 3+ charts → responsive CSS grid, `auto-fill`, `minmax(360px, 1fr)`.
- Filter bar is rendered above the grid and does not participate in the grid layout.

---

### 5.2 Full Chart.js Type & Axis Support

#### 5.2.1 Supported chart types

The rendering layer must support all Chart.js built-in types without modification:

| Category | Types |
|---|---|
| Cartesian | `bar`, `line`, `scatter`, `bubble` |
| Radial | `pie`, `doughnut`, `polarArea`, `radar` |
| Mixed | Any Chart.js `type: "bar"` dataset combined with `type: "line"` dataset on the same canvas |

No special-casing per type in `ChartCanvas`. The component passes the full `config` object verbatim to `new window.Chart(canvas, config)`. Type-specific rendering is handled entirely by Chart.js.

#### 5.2.2 Supported axis scale types

The backend chart generator must be able to produce configs using all Chart.js scale types:

| Scale type | Use case |
|---|---|
| `linear` | Numeric axes (default) |
| `logarithmic` | Wide-range numeric data |
| `category` | String labels |
| `time` / `timeseries` | Date/time axes (requires `chartjs-adapter-date-fns` in the bundle) |
| `radialLinear` | Radar and polar area charts |

The `chartjs.bundle.js` must include `chartjs-adapter-date-fns` for time scale support. This is a bundler change, not a JSX change.

#### 5.2.3 Backend chart generator scope

The `chart_generator` utility's system prompt and structured output schema must be updated to:
- List all supported `type` values (currently constrained to `bar`/`line`).
- List all supported `scales[*].type` values.
- Guide the LLM to choose the most appropriate type for the data and instruction, not default to bar.
- Validate the returned config has a `type` field that is a recognised Chart.js type before returning to the caller.

---

### 5.3 Edit Mode & Element-Wide Chat

The dashboard widget has a single edit-mode toggle icon in its top-right corner. There is no per-canvas chat or finalize button.

**Widget layout (view mode — default):**

```
┌──────────────────────────────────────────────────────┐
│  [filter bar — if filters present]            [✎ 30%]│
│  ┌─────────────────┐  ┌─────────────────┐           │
│  │  Chart 0        │  │  Chart 1        │           │
│  │  [canvas]  [✕]  │  │  [canvas]  [✕]  │           │
│  └─────────────────┘  └─────────────────┘           │
└──────────────────────────────────────────────────────┘
```

**Widget layout (edit mode):**

```
┌──────────────────────────────────────────────────────┐
│  [filter bar — if filters present]            [✓]    │
│  ┌ ─ ─ ─ ─ ─ ─ ─ ┐  ╔═════════════════╗           │
│  │  Chart 0  [✕]   │  ║  Chart 1  [✕]   ║           │
│  │  [canvas]       │  ║░░[canvas]░░░░░░░║           │
│  └ ─ ─ ─ ─ ─ ─ ─ ┘  ╚═════════════════╝           │
│  (unselected — drop-shadow) (selected — inset + tint)│
│  ┌── element-wide chat ─────────────────────────────┐│
│  │  [Edit selected / add chart…]          [Send ▶]  ││
│  └──────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────┘
```

**Edit icon behavior:**
- Default (view mode): pencil icon (✎) at 30% opacity, top-right of widget.
- On hover: opacity 100%.
- On click: enters edit mode — icon changes to ✓, element-wide chat appears at bottom, canvases become selectable.
- ✓ click: exits edit mode — chat hides, canvases return to non-selectable, all selections cleared.

**Canvas selection (edit mode only):**
- All canvases start unselected: visible drop-shadow (raised) signals selectability.
- Click to select: shadow inverts to inset style, mild background tint applied.
- Click again to deselect: returns to raised shadow.
- Multi-select is supported; there is no "select all" control.
- Selection state is cleared when edit mode is exited.

**Element-wide chat targeting:**
- All instructions are sent to the single `POST /chart/action` endpoint (see §5.5).
- `chart_ids`: selected canvas IDs if ≥ 1 selected; `null` if none selected (backend treats as all charts).
- The backend determines whether the instruction is an edit, add-chart, or add-filter and returns the appropriate `action` field.

**Chat behavior:**
- Placeholder: `"Edit selected charts or add a new one…"`
- On Send:
  1. Set `chatLoading = true`, `chatError = null`; show a loading spinner in the chat area; disable the input.
  2. `POST /chart/action` with `{ dashboard_id, chart_ids, instruction, current_configs, filters }`.
  3. On success: set `chatLoading = false`; inspect `action` field and update state accordingly; clear the input.
  4. On error: set `chatLoading = false`, `chatError = <message>`; show inline error; re-enable input.

**Remove button:**
- A small ✕ button is shown on each card at all times (view mode and edit mode).
- On click: card removed from `charts` state; grid reflows. No confirmation.

---

### 5.4 Canvas Card Visual States

Two visual states, applied only in edit mode:

| State | CSS treatment |
|---|---|
| **Unselected** | `box-shadow: 0 4px 12px rgba(0,0,0,0.15)` (raised) |
| **Selected** | `box-shadow: inset 0 2px 8px rgba(0,0,0,0.25)` + `background: rgba(accent, 0.08)` (depressed + tint) |

In view mode all cards render without elevation or selection styling.

---

### 5.5 `POST /chart/action` — Unified Endpoint

All element-wide chat submissions go to a single endpoint. The backend classifies the instruction and returns one of three `action` shapes. The frontend inspects `action` to update state — no pre-send routing needed.

**Request:**
```jsonc
{
  "dashboard_id": "thread123-msg456",
  "instruction": "change to a line chart",
  "chart_ids": ["chart-1"],     // null = all charts; list = selected charts
  "current_configs": [          // full current state of ALL charts on the dashboard (not just selected), for LLM context
    { "id": "chart-1", "config": { /* … */ } }
  ],
  "filters": [ /* current filter defs */ ]
}
```

> `user_id` and `thread_id` derived from JWT — never accepted from the request body.

**Response shapes:**

```jsonc
// Edit — one or more charts updated
{ "action": "edit", "results": [{ "id", "config", "title" }], "reanalysis_triggered": false }

// Add chart  (id is a backend-generated opaque string, e.g. a short UUID; frontend uses it as the new chart's id)
{ "action": "add", "id": "chart-<uuid>", "title": "…", "config": {…}, "filteredBy": [], "newFilters": [], "reanalysis_triggered": false }

// Add filter only (no new chart)
{ "action": "filter", "id": null, "newFilters": [{…}], "reanalysis_triggered": false }
```

**Frontend handling by `action`:**
- `"edit"` → update `charts[i].config` for each entry in `results` (matched by `results[i].id`)
- `"add"` → append new card to `charts`; merge any `newFilters` into `filters` state
- `"filter"` → merge `newFilters` into `filters` state; no chart appended

**Timeouts:**
- Server-side: 30 s for the config-only path; 120 s for the re-analysis path. The server enforces these internally.
- Client-side: use a single 125 s HTTP timeout (covers the worst-case re-analysis path plus network overhead). The client cannot predict which path the server will take before receiving the response.

**Auth:** Same JWT bearer token as `/chat/*`.

---

### 5.6 Cross-Canvas Filters

#### 5.6.1 Filter types

| Type | UI control | Applicable dimension types |
|---|---|---|
| `dropdown` | `<select>` element | Categorical (string) dimensions |
| `range` | Dual-handle range slider | Numeric or date/time dimensions |

#### 5.6.2 Filter bar layout

Filters are rendered in a horizontal bar above the chart grid:

```
┌── Filter bar ──────────────────────────────────────────────────────┐
│  Region: [All ▾]     Date Range: [━━●━━━━━●━━] 2024-03 – 2024-09  │
└────────────────────────────────────────────────────────────────────┘
┌── Chart Grid ──────────────────────────────────────────────────────┐
│  [ ChartCard 0 ]  [ ChartCard 1 ]  [ ChartCard 2 ]                 │
└────────────────────────────────────────────────────────────────────┘
┌── ElementWideChat (edit mode only) ─────────────────────────────────┐
│  [Edit selected charts or add a new one…]                    [Send] │
└────────────────────────────────────────────────────────────────────┘
```

The filter bar is visible when `filters.length > 0`. If there are no filters, the bar is not rendered.

#### 5.6.3 Filter-to-canvas linking

Each chart's `filteredBy` array lists the `id`s of filters that affect it. A chart with an empty `filteredBy` array is unaffected by any filter.

#### 5.6.4 Client-side filter application (initial cut)

Filter changes are applied purely in the frontend — no backend call is made. When a filter value changes:

1. `ChartJS` computes new `config` objects for each linked canvas by filtering the `datasets[*].data` arrays in memory against the current filter values.
2. Each affected `ChartCanvas` receives the filtered config as a new prop and re-renders.

**Filtering contract:** For client-side filtering to work, each data point in `datasets[*].data` must carry the filterable dimension as a property (e.g., `{ x: "2024-03", y: 120, region: "North" }`). The backend chart generator is responsible for embedding dimension metadata in data points when `filteredBy` is non-empty.

**Range filter:** Includes data points where `dimension_value >= min && dimension_value <= max`.
**Dropdown filter:** Includes data points where `dimension_value === selectedOption`, or all data points when the selected option is `"All"`.

#### 5.6.5 Filter state

Filter values are tracked in `ChartJS` state as `filterValues: Record<filterId, string | [number | string, number | string]>`. Initialised from each filter's `default` field. Dropdown filters store a `string`; range filters store a two-element tuple `[min, max]` where each element is either a number (numeric dimensions) or a string (date/time dimensions such as `"2024-01"`).

#### 5.6.6 Backend responsibility for filter definitions

The backend emits filter definitions alongside chart configs via a new SSE event type:

```jsonc
{ "type": "dashboard_filter", "filter": { /* filter object as in §5.1 prop contract */ } }
```

`app.py` collects `filter_events` during the stream (same pattern as `chartjs_events`) and includes them in the `filters` prop of the single emitted `cl.CustomElement`.

The worker's `report_agent` (or a dedicated dashboard planner node) is responsible for deciding which filters to emit. The LLM prompt should instruct the agent to emit a `dashboard_filter` event for each shared dimension across multiple charts when drawing a dashboard.

---

### 5.7 Drag-and-Drop Canvas Reordering

Chart cards can be reordered by dragging within the grid. This is a pure client-side state operation.

**Implementation:**
- Use the HTML5 Drag and Drop API (`draggable`, `onDragStart`, `onDragOver`, `onDrop` on `ChartCard`).
- On a successful drop, move the dragged card to the drop index, shifting other cards — insertion semantics, not a two-entry swap. React re-renders the grid in the new order.
- `ChartCard` must be keyed by `chart.id` (not array index) so React preserves the card DOM node — and the Chart.js instance inside it — across reorders rather than destroying and recreating them.
- No backend call — reorder is client-side only.

**Visual affordance:**
- Cards show a drag-handle icon (`⠿`) in the `CardHeader` on hover.
- The dragged card is rendered semi-transparent; the drop target card shows a highlighted border.

**Interaction with filters:** Filter linkage is carried in `chart.filteredBy`, which travels with the chart object during reorder. No special handling needed.

---

### 5.8 Adding Filter Controls After Initial Render

`filters` state is mutable after initial render. New filter controls can be added in two ways:

**Path A — Implicit, via `POST /chart/action` add response:**
When a new chart is added and its `filteredBy` references a filter ID not yet present in `filters` state, the `action: "add"` response includes a `newFilters` array:

```jsonc
{
  "action": "add",
  "id": "chart-a1b2c3d4",
  "title": "Sales by Department",
  "config": { /* … */ },
  "filteredBy": ["filter-dept"],
  "newFilters": [
    { "id": "filter-dept", "type": "dropdown", "label": "Department",
      "dimension": "department", "options": ["All", "Sales", "Ops", "Eng"], "default": "All" }
  ],
  "reanalysis_triggered": false
}
```

`ChartJS` merges `newFilters` into the `filters` state array and initialises `filterValues[filter-dept]` from the filter's `default`.

**Path B — Explicit, via element-wide chat:**
If the user's instruction is interpreted by the backend as a filter-add request rather than a chart-add request (e.g., "add a department filter"), `POST /chart/action` returns `action: "filter"` with no chart but with a non-empty `newFilters`:

```jsonc
{
  "action": "filter",
  "id": null,
  "newFilters": [ { /* filter def */ } ],
  "reanalysis_triggered": false
}
```

`ChartJS` handles the `id: null` case by skipping chart array append and only merging `newFilters`.

**Deduplication:** Before merging, `ChartJS` checks whether a filter with the same `id` already exists; if so, the incoming definition is ignored.

---

### 5.9 API Endpoints

#### `POST /chart/action` — Unified chart action endpoint

The full request/response contract is defined in **§5.5**. Summary:

- One endpoint handles all element-wide chat submissions: edit, add-chart, and add-filter.
- Backend determines the `action` from the instruction and returns the corresponding response shape.
- Auth: JWT bearer token, same middleware as `/chat/*`. `user_id`/`thread_id` derived from JWT only.
- Timeouts: server-side 30 s (config-only) / 120 s (re-analysis); client uses a single 125 s HTTP timeout. See §5.5 for full detail.

---

### 5.10 Shared Backend Utility

The chart generator utility lives at:

```
packages/worker/src/analytics_agent_worker/agent/tools/chart_generator.py
```

**`ChartOutput` Pydantic model** (structured output schema — single LLM call, no separate classification):

```python
class ChartOutput(BaseModel):
    should_render: bool          # True if a chart should be rendered
    title: str                   # Chart title; empty string when should_render is False
    config: dict                 # Full Chart.js v4 config (any type, any scale)
    needs_reanalysis: bool       # True if the instruction requires a full re-analysis run
    reason: str | None           # Optional explanation when needs_reanalysis is True
```

`needs_reanalysis` is a field in the same structured output call that generates the chart config. No separate LLM classification call is made. When `needs_reanalysis=True`, the LLM should return `config: {}` (empty object) and `should_render: False` — the config is intentionally empty because the necessary data does not yet exist. The `/chart/action` endpoint detects `needs_reanalysis=True`, ignores `config`, and dispatches `run_agent_task` via Celery; the Celery task produces the real chart config through a full analysis run.

The schema must enumerate all valid `type` values (`bar`, `line`, `scatter`, `bubble`, `pie`, `doughnut`, `polarArea`, `radar`, mixed) and all valid `scales[*].type` values (`linear`, `logarithmic`, `category`, `time`, `timeseries`, `radialLinear`).

---

### 5.11 Backward Compatibility

The CustomElement must gracefully handle the old single-chart props shape:
- If `props.charts` is absent but `props.config` is present, treat it as `charts = [{ id: "chart-0", config: props.config, title: props.title, filteredBy: [] }]` and `filters = []`.

---

## 6. Component Architecture

### 6.1 `ChartJS.jsx` — new structure

```
ChartJS (root, receives { charts, filters, dashboardId })
├── EditModeToggle (✎ / ✓ icon, top-right corner of widget)
├── FilterBar (rendered when filters.length > 0)
│     └── FilterControl (one per filter in filters[])
│           ├── DropdownFilter  (when type === "dropdown")
│           └── RangeFilter     (when type === "range")
├── ChartGrid (CSS grid, drag-and-drop enabled)
│     └── ChartCard (one per chart in charts[], keyed by chart.id)
│           ├── CardHeader: drag handle (⠿) + <h3> title + RemoveButton (✕)
│           └── ChartCanvas (receives filteredConfig; click-selectable in edit mode)
└── ElementWideChat (rendered only when editMode === true)
      ├── <textarea> placeholder="Edit selected charts or add a new one…"
      ├── SendButton
      ├── ReanalysisNotice (conditional)
      └── ErrorMessage (conditional)
```

### 6.2 State owned by `ChartJS`

| State field | Type | Description |
|---|---|---|
| `charts` | `Array<{id, title, config, filteredBy}>` | Mutable; updated on edits, add, remove, and reorder |
| `filters` | `Array<FilterDef>` | Mutable; new filter controls can be appended after initial render |
| `filterValues` | `Record<filterId, string \| [number\|string, number\|string]>` | Current value of each filter control; initialised from `filter.default`. Dropdowns: `string`; ranges: `[min, max]` where each is a number or ISO date string. |
| `editMode` | `boolean` | Whether the widget is in edit mode (chat visible, canvases selectable) |
| `selectedChartIds` | `Set<string>` | IDs of currently selected canvases; cleared on edit mode exit |
| `chatLoading` | `boolean` | Element-wide chat request in flight |
| `chatError` | `string \| null` | Latest chat error message |

### 6.3 Derived filtered configs

`ChartCanvas` does not receive `chart.config` directly. Instead, `ChartJS` computes a `filteredConfig` for each canvas:

```
filteredConfig = applyFilters(chart.config, chart.filteredBy, filterValues, filters)
```

`applyFilters` is a pure function: it returns a new config object with `datasets[*].data` filtered according to current `filterValues`. If `filteredBy` is empty, `filteredConfig === chart.config` (no-op).

### 6.4 Chart.js instance lifecycle

- `ChartCanvas` uses `useEffect` watching `filteredConfig`.
- When `filteredConfig` changes (due to an edit or a filter value change), the existing Chart.js instance is destroyed and a new one is created.
- Because `ChartCard` is keyed by `chart.id`, React does **not** unmount cards on reorder — only their DOM position changes. A reorder does not change `filteredConfig`, so the `useEffect` is not re-triggered and Chart.js instances survive reordering without recreation.
- `loadChartJS()` singleton loader is unchanged.
- The bundle must include `chartjs-adapter-date-fns` for `time`/`timeseries` scale support.

---

## 7. SSE Protocol Change (app.py)

New SSE event types emitted by the worker:

| Event field | Meaning |
|---|---|
| `{"type": "chartjs", "config": {…}, "title": "…", "filtered_by": […]}` | One chart to add to the dashboard |
| `{"type": "dashboard_filter", "filter": {…}}` | One filter control to add to the filter bar |

`app.py` behavior after stream completion:
- If `len(chartjs_events) >= 1` **or** `len(filter_events) >= 1`:
  - Attach stable IDs (`chart-0`, `chart-1`, …) to chart events.
  - Attach stable IDs (`filter-0`, `filter-1`, …) to filter events.
  - **Field name mapping:** Worker SSE events use Python snake_case (`filtered_by`). The JS component expects camelCase (`filteredBy`). `app.py` must rename `filtered_by` → `filteredBy` when constructing the `charts` prop array.
  - Emit one `cl.CustomElement(name="ChartJS", props={"charts": [...], "filters": [...], "dashboardId": ...})`.
- If both lists are empty: no CustomElement emitted (unchanged).

> **Rationale for the `>= 1` OR condition:** A response that emits only `dashboard_filter` events (e.g., a user follow-up asking the agent to add a filter to an existing dashboard via the main chat) must still produce a CustomElement so the filter bar can be rendered. With only `len(chartjs_events) >= 1` as the gate, filter-only responses would be silently dropped.

---

## 8. Sequence Diagrams

### Chart edit — config-only path

```
User clicks ✎ → enters edit mode
        │
User clicks Chart 1, Chart 2 (selectedChartIds = {"chart-1", "chart-2"})
        │
User types instruction in ElementWideChat → Send
        │
ChartJS.jsx sets chatLoading = true
        │
POST /chart/action  {dashboard_id, chart_ids: ["chart-1","chart-2"], current_configs, filters, instruction}
        │
        ▼ FastAPI → chart_generator (LLM, full type/scale schema) × N charts
        │   needs_reanalysis=False
        ▼
Response: { action: "edit", results: [{id, config, title}, …], reanalysis_triggered: false }
        │
ChartJS.jsx updates charts[i].config for each result → filteredConfigs recomputed
ChartCanvas useEffect → destroy old Chart.js → new Chart.js(filteredConfig)
```

### Chart edit — full re-analysis path

```
POST /chart/action → chart_generator → needs_reanalysis=True
        │
        ▼ dispatch run_agent_task (Celery, await)
        │
Response: { action: "edit", …, reanalysis_triggered: true }
        │
ChartJS.jsx updates configs + shows ReanalysisNotice in ElementWideChat
```

### Edit mode toggle

```
User hovers widget → pencil icon (✎) becomes opaque
        │
User clicks ✎
        │
ChartJS.jsx: editMode = true → icon → ✓, ElementWideChat appears
Canvases: drop-shadow applied (raised, selectable)
        │
User clicks canvas → selectedChartIds.add(id) → inset shadow + tint
User clicks canvas again → selectedChartIds.delete(id) → raised shadow
        │
User clicks ✓ → editMode = false, selectedChartIds cleared, chat hides
```

### Filter change

```
User changes a FilterControl value
        │
ChartJS.jsx updates filterValues[filterId]
        │
For each chart where filteredBy includes filterId:
  filteredConfig = applyFilters(chart.config, …, filterValues)
  ChartCanvas receives new filteredConfig prop
  useEffect → destroy old Chart.js → new Chart.js(filteredConfig)
        │
(No network request — pure client-side)
```

### Add chart (via element-wide chat)

```
User (in edit mode) types add-chart instruction → Send
        │
ChartJS.jsx sets chatLoading = true
        │
POST /chart/action  {dashboard_id, chart_ids: null, current_configs, filters, instruction}
        │
Response: { action: "add", id, title, config, filteredBy, newFilters, reanalysis_triggered }
        │
ChartJS.jsx appends to charts[]; merges newFilters into filters[]; grid reflows; new ChartCard rendered
```

---

## 9. Acceptance Criteria

| ID | Criterion |
|----|-----------|
| AC1 | A "draw a dashboard" response with N charts renders as exactly one CustomElement containing N canvases. |
| AC2 | The pencil icon (✎) is transparent at rest and becomes opaque on hover. |
| AC3 | Clicking ✎ enters edit mode: icon becomes ✓, element-wide chat appears, canvases gain drop-shadow (raised). |
| AC4 | In edit mode, clicking a canvas selects it (inset shadow + tint); clicking again deselects it. |
| AC5 | Submitting an **edit** instruction with 2 canvases selected updates only those 2 canvases. |
| AC6 | Submitting an **edit** instruction with no canvas selected updates all charts. |
| AC7 | During a chat request the send button is disabled and a loading indicator is shown in the chat area. |
| AC8 | A failed request shows an error in the chat area and re-enables the input; canvases retain their previous configs. |
| AC9 | When a chart edit triggers full re-analysis, a `ReanalysisNotice` is shown in the chat area. |
| AC10 | Clicking ✓ exits edit mode: chat hides, canvas shadows clear, selectedChartIds reset to empty. |
| AC11 | Clicking the `✕` remove button on a card removes it from the grid; the layout adjusts. |
| AC12 | Submitting an add-chart instruction in the element chat appends a new card to the grid. |
| AC13 | A single-chart response renders correctly (backward-compatible with old `config`/`title` props shape). |
| AC14 | `POST /chart/action` returns a valid response (all `action` shapes) within the applicable timeout (30 s config-only, 120 s re-analysis). |
| AC15 | Pie, doughnut, radar, polarArea, scatter, and bubble charts render correctly without any type-specific code in `ChartCanvas`. |
| AC16 | A chart with `scales.y.type = "logarithmic"` or `scales.x.type = "time"` renders correctly. |
| AC17 | Selecting a dropdown filter value re-renders all linked canvases with filtered data; unlinked canvases are unchanged. |
| AC18 | Adjusting a range filter re-renders all linked canvases; no backend request is made. |
| AC19 | A chart with `filteredBy: []` is not affected by any filter change. |
| AC20 | The filter bar is not rendered when the dashboard has no filters. |
| AC21 | Chart cards can be reordered by dragging; the new order persists in state for the session. |
| AC22 | Reordering does not destroy or recreate Chart.js instances (verified by absence of canvas flicker). |
| AC23 | Adding a chart whose `filteredBy` references a new filter ID causes that filter to appear in the filter bar. |
| AC24 | Sending a filter-only instruction (e.g., "add a department filter") in the element chat adds the filter control without adding a new chart card. |
| AC25 | Duplicate filter IDs from `newFilters` are silently ignored (no duplicate controls appear). |

---

## 10. Open Questions

| # | Question | Owner | Status |
|---|---|---|---|
| Q1 | Should `/chart/action` share the same JWT middleware as `/chat/*`, or use a simpler API key for the initial cut? | API team | **Resolved** — same JWT middleware as `/chat/*`; `user_id` and `thread_id` extracted from JWT claims only, never from request body. See §5.5. |
| Q2 | What structured signal does the LLM use for `needs_reanalysis`? Options: (a) reserved field in structured output schema, (b) separate classification call. | Worker team | **Resolved** — `needs_reanalysis: bool` is a field in `ChartOutput` structured output (no separate LLM call). See §5.10. |
| Q3 | Should finalize/edit state per card persist in thread history? | Product | **Removed** — per-card finalize/edit toggle no longer exists. Edit mode is a transient widget state (pencil ↔ ✓ toggle); it does not persist. |
| Q4 | Chart edit instructions: appended to main thread history or kept separate? (Current proposal: separate.) | Product | **Resolved** — deferred. §3 Non-Goals explicitly excludes persisting dashboard edits to thread history for this iteration. `/chart/action` does not read or write thread history. |
| Q5 | Should the element-wide chat support removing a chart by instruction (e.g., "remove the pie chart")? | Product | **Resolved** — out of scope. The ✕ button on each card is the only removal mechanism. Instruction-based removal is an explicit deferral (see §11). |
| Q6 | For `time`/`timeseries` scales: which date adapter is bundled (`chartjs-adapter-date-fns`, `chartjs-adapter-luxon`, or other)? This affects the bundle build config. | Frontend | **Resolved** — `chartjs-adapter-date-fns`. Smallest footprint, most widely used, standard recommendation. Implementation plan Epic 1 bundle task reflects this. |
| Q7 | Should range filter state be represented as absolute values or relative (e.g., percentile handles)? | Product | **Resolved** — absolute values. §5.6.4 defines filter logic as `dimension_value >= min && dimension_value <= max`; §6.2 types `filterValues` as `Record<filterId, string \| [number\|string, number\|string]>` to cover both numeric and date-string ranges. |
| Q8 | Should filter changes trigger a backend re-query rather than client-side data slicing in a future iteration? If yes, design the `POST /chart/filter` endpoint now to avoid a breaking prop change later. | Product / API team | **Resolved** — deferred. Server-side filter evaluation is explicitly in §11 out of scope. No pre-design needed; the `filteredBy` array on each chart is the extension point if this is added later. |
| Q9 | Should removing a filter control also be in scope? | Product | **Resolved** — deferred. Explicitly in §11 out of scope. |

---

## 11. Out of Scope (Explicit Deferrals)

- Undo / redo per-canvas edit history UI.
- Export dashboard as PNG or PDF.
- Persisting edit mode state or card order across page reload.
- Server-side filter evaluation (`POST /chart/filter` endpoint).
- Removing existing filter controls from the filter bar after initial render.
- Instruction-based chart removal (e.g., "remove the pie chart") — the ✕ button on each card is the only removal mechanism.
