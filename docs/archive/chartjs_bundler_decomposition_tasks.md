# ChartJS Bundler and Decomposition Tasks

Status: Active remaining-work plan for the ChartJS/frontend migration.

Purpose: preserve the current Chainlit `ChartJS` contract while finishing the last validation and compatibility hardening after the bundler/decomposition work.

---

## Frozen Constraints and Compatibility Contract

Keep these constraints intact for all remaining work:

- `ChartJS` remains the single public custom-element entrypoint.
- Do not add local React bootstrap in the custom-element source (`render(...)`, `createRoot(...)`, local mount target).
- Chainlit injects global `props`; the entrypoint must continue reading injected globals rather than expecting normal app bootstrap props.
- `packages/ui/src/analytics_agent_ui/app.py` must keep mounting `cl.CustomElement(name="ChartJS", props={...})`.
- Supported dashboard props remain:
  - `dashboardId`
  - `charts`
  - `filters`
  - `apiBase`
- The legacy single-chart `config/title` compatibility shim must remain supported.
- `/public/chartjs.bundle.js` must remain separate and loadable by the custom element.
- Current filter linkage/fallback behavior must remain unchanged.
- Current add-chart, filter, drag/drop, reorder, and FLIP behavior must remain unchanged.
- Authored source lives under `packages/ui/frontend/src/chartjs/`.
- `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx` is generated shipped output; do not treat it as authored source.

### Verified failure mode to avoid

A prior revision ended with `render(<ChartJS {...props} />)` while also defining `function ChartJS(props)`. That pattern is invalid for this Chainlit runtime and must not be reintroduced.

---

## Completed Baseline

Foundational work is complete:

- Dedicated custom-element bundler added under `packages/ui/frontend/vite.custom-elements.config.js`.
- Authored custom-element source moved to `packages/ui/frontend/src/chartjs/entry/ChartJS.jsx`.
- Generated runtime output emitted to `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx`.
- Existing `chartjs.bundle.js` vendor/runtime build kept separate.
- Source/artifact boundary established.
- Utility, hook, and component extraction completed behind the same public `ChartJS` interface.
- Thin entrypoint preserved with global-props bootstrap and legacy `config/title` compatibility shim.
- Test suite partially realigned so bundled-artifact checks target shipped compatibility rather than raw authored JSX shape.

### Important testing note

Current structural file-text tests are still only safe when they assert shipped compatibility contracts or authored-source boundaries deliberately. They are not a reliable gate for arbitrary bundled output shape and should not drift back toward pre-bundling JSX-syntax assumptions.

---

## Remaining Work by Phase

## Phase G — Test Realignment and Hardening

> Existing tests are a major part of the architecture; migrate them intentionally.

- [X] Replace brittle file-text assertions where appropriate
- [X] Decide which tests should validate:
      - authored source modules
      - bundled public artifact
      - runtime/browser behavior
      Classification in use:
      - authored source modules: checks that are explicitly about helper/module ownership in
        `packages/ui/frontend/src/chartjs/entry/ChartJS.jsx`
      - bundled public artifact: shipped compatibility checks against
        `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx`
      - runtime/browser behavior: dashboard rendering, filters, add-chart flow, edit mode,
        reorder/FLIP, and live custom-element loading
      - guidance: do not assert authored JSX syntax against bundled artifacts
- [X] Add tests for generated artifact existence/loading expectations if useful
- [X] Keep targeted compatibility tests for:
      - `app.py` prop wiring
      - legacy single-chart rendering
      - filter linkage behavior
- [X] Ensure frontend filter behavior remains aligned with backend fallback behavior

---

## Validation Gates

These are still open and should remain the acceptance checklist for the remaining work:

- [X] Dashboard renders with initial charts
- [X] Filters render and update chart views correctly
- [X] Add chart dialog still posts to `/chart/action`
- [X] Edit mode still works
- [X] Reorder interactions still work with FLIP animation
- [X] Legacy single-chart props still render
- [X] Generated custom element works in local Chainlit runtime
- [X] Existing `chartjs.bundle.js` loading remains intact
- [X] Focused pytest subset passes for frontend structure/behavior
- [X] Any new bundler commands are documented for contributors

---

## Test Migration and Hardening Notes

- Prefer authored-source tests when validating extraction boundaries or helper ownership.
- Prefer bundled-artifact tests when validating shipped compatibility contracts.
- Prefer browser/runtime validation for UI behavior and integration flows.
- Keep backend/UI Python contract checks in `tests/unit/test_single_message_chart_render.py` focused on transport/contract compatibility, not frontend implementation shape.
- Preserve the current custom-element entry contract reflected in `packages/ui/frontend/src/chartjs/entry/ChartJS.jsx`.
- Preserve the frozen prop contract reflected in `packages/ui/src/analytics_agent_ui/app.py`.
- Preserve the generated-artifact strategy and compatibility checks reflected in `tests/unit/test_chartjs_jsx_structure.py`.

## Contributor Bundler Commands

- From `packages/ui/frontend/`, rebuild the vendor/runtime bundle with `npm run build`.
  - This updates the separate `/public/chartjs.bundle.js` asset via `vite.config.js`.
- From `packages/ui/frontend/`, rebuild the generated custom element with `npm run build:custom-elements`.
  - This emits `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx` via `vite.custom-elements.config.js`.
- For iterative work, use `npm run watch` for the vendor/runtime bundle and `npm run watch:custom-elements` for the generated custom element.
- Do not edit `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx` directly; edit authored source under `packages/ui/frontend/src/chartjs/` and rebuild.
- Keep both outputs current when changing custom-element bootstrap behavior or Chart.js runtime dependencies.


---

## Trimmed Critical Files

- `docs/chartjs_bundler_decomposition_tasks.md`
- `packages/ui/src/analytics_agent_ui/app.py`
- `packages/ui/frontend/vite.custom-elements.config.js`
- `packages/ui/frontend/src/chartjs/entry/ChartJS.jsx`
- `packages/ui/src/analytics_agent_ui/public/elements/ChartJS.jsx`
- `tests/unit/test_chartjs_jsx_structure.py`
- `tests/unit/test_single_message_chart_render.py`
- `tests/unit/test_filter_chart_linkage.py`
