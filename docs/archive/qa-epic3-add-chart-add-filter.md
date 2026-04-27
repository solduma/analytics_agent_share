# QA Scenario: Epic 3 — Add-Chart / Add-Filter via Element-Wide Chat

Reference: `docs/implementation-plan.md` § Epic 3

**Prerequisites:** Epic 1 and Epic 2 are complete and passing their test gates. Start each scenario from a fresh dashboard with 2 existing charts (e.g. a bar and a line chart, no filters). The dashboard must be in **edit mode** (pencil toggled to ✓) before any chat input is sent.

---

## Scenario 1 — Add a chart (no canvas selected, config-only path)

**Steps:**
1. Open a 2-chart dashboard (bar + line). Enter edit mode.
2. Ensure no canvas is selected (no inset shadow on any card).
3. In the element-wide chat, type: `add a scatter plot of revenue vs. units sold`
4. Click Send.

**Expected:**
- Send button disables; loading indicator appears.
- `POST /chart/action` is called with `chart_ids: null`, `instruction` as typed, and full `current_configs` for both existing charts.
- Response has `action: "add"`, a non-null `id` (opaque short string), `title`, `config` (Chart.js scatter config), `filteredBy: []` (or an empty list), `newFilters: []`, `reanalysis_triggered: false`.
- A third card appears in the grid; layout transitions from 2-card (50/50) to 3+-card (`auto-fill minmax(360px, 1fr)`).
- The new card renders a valid scatter canvas — no console errors.
- The new card's `chart.id` matches the `id` returned in the response.
- Chat input clears; Send re-enables.
- No filter bar appears (filters still empty).

**Must not:**
- Modify or re-render the two existing chart cards.
- Show a `ReanalysisNotice`.

---

## Scenario 2 — Add a chart (re-analysis path)

**Steps:**
1. Same starting state as Scenario 1 (2-chart dashboard, edit mode, nothing selected).
2. Type an instruction that requires fresh data: `add a chart showing monthly sales trend from the database`
3. Click Send.

**Expected:**
- Backend returns `action: "add"`, `reanalysis_triggered: true`.
- New chart card appears in the grid.
- `ReanalysisNotice` is displayed in the chat area.
- Chat input clears; Send re-enables.

---

## Scenario 3 — Add a filter (no new chart card)

**Steps:**
1. Same starting state (2-chart dashboard, edit mode, no filters).
2. In the element-wide chat, type: `add a department filter`
3. Click Send.

**Expected:**
- `POST /chart/action` is called with the instruction and `current_configs`.
- Response has `action: "filter"`, `id: null`, `newFilters` containing at least one filter definition, `reanalysis_triggered: false`.
- No new chart card is added; grid still shows 2 cards.
- Filter bar appears above the grid (was previously absent).
- Each filter in `newFilters` is initialised in `filterValues` from its `default` field.
- Chat input clears; Send re-enables.

**Must not:**
- Render a third chart card.
- Show a `ReanalysisNotice`.

---

## Scenario 4 — Add a filter when a filter bar already exists (dedup)

**Steps:**
1. Start with 2-chart dashboard, edit mode, **one existing filter** already in state (e.g. `filter-0: department`).
2. Type: `add a region filter`
3. Click Send.

**Expected:**
- Response has `action: "filter"`, `newFilters` contains the region filter.
- Region filter is merged into `filters` state — duplicate IDs are skipped.
- Filter bar now shows both controls (department + region).
- No new chart card.

**Edge case — duplicate filter ID:**
4. Type: `add a department filter` again.
5. The duplicate is silently skipped; filter bar still shows exactly two controls.

---

## Scenario 5 — Add a chart whose `filteredBy` references an unknown filter

**Steps:**
1. Start with 2-chart dashboard, edit mode, **no filters**.
2. Type: `add a bar chart of sales by region, linked to the region filter`
3. Click Send.

**Expected:**
- Response has `action: "add"`, `filteredBy: ["<region-filter-id>"]`, `newFilters` contains the region filter definition (auto-populated by the backend because it was unknown).
- New chart card appears.
- Filter bar appears (was absent) showing the region filter control.
- `filterValues` is initialised for the new filter from its `default`.

---

## Scenario 6 — Grid reflow across layout breakpoints

**Steps:**
1. Start with **1-chart** dashboard, edit mode.
2. Add a chart → grid transitions to 2-card layout (50/50).
3. Add another chart → grid transitions to 3+-card layout (`auto-fill minmax(360px, 1fr)`).

**Expected at each step:**
- Layout class / CSS grid changes are applied without a page reload.
- No existing canvas is destroyed or re-created during reflow (Chart.js instance stable).
- Cards are keyed by `chart.id`; React does not unmount/remount existing cards on append.

---

## Scenario 7 — Intent classifier: edit vs. add vs. filter disambiguation

For each instruction below, verify the `action` field in the response:

| Instruction | Expected `action` |
|---|---|
| `change the bar chart to a line chart` | `edit` |
| `make all bars blue` | `edit` |
| `add a pie chart of category share` | `add` |
| `add a date range filter` | `filter` |
| `remove the legend from chart 1` | `edit` |
| `add a filter for product type` | `filter` |

Instructions that are ambiguous (e.g. `add a chart and filter by region`) should resolve to `add`, with the linked filter in `newFilters`.

---

## Scenario 8 — Error and loading state

**Steps:**
1. In edit mode, submit any add-chart instruction.
2. While the request is in-flight, verify Send is disabled and a loading indicator is visible.
3. Simulate a network error (e.g. kill the API mid-request or use DevTools to block the request).

**Expected:**
- `chatError` message appears in the chat area.
- Send re-enables; textarea is editable again.
- Existing charts are unchanged.
- No partial card is appended to the grid.

---

## Regression checks (must still pass after Epic 3)

- Epic 2 edit path: selecting charts and typing an edit instruction still correctly targets only selected charts.
- Epic 2 remove button: ✕ still removes cards and clears them from `selectedChartIds`.
- Epic 1 backward-compat shim: a `props.config`-only payload (no `charts` array) still renders a single card without errors.
- No console errors occur during any of the above scenarios.
