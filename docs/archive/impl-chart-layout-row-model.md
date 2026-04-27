# Chart Layout — Row Model Implementation

Replaces the flat-array + auto-grid layout with an explicit row model so charts can be arranged freely without disturbing existing positions.

## Requirements recap

1. Any number of charts in the same row
2. Default behavior: each new chart stacks vertically (own row)
3. Adding a chart does **not** shift existing chart positions
4. Charts can be added vertically (new row) **or** horizontally (into an existing row, including between two charts)

---

## Task list

### 1. Remove `getGridStyle` [x]
- [x] Deleted the `getGridStyle(count)` function — no remaining references

### 2. Add `ColAddZone` component [x]
- [x] Added `ColAddZone({ position, onOpenAddDialog })` after `AddZone`
- Narrow 8px invisible strip; expands to 36px on hover with dashed border + "+"
- `position` is `{ type: "in-row", rowId, colIndex }`

### 3. Rewrite `ChartGrid` [x]
- [x] Accepts `rows` prop alongside `charts`
- [x] `chartMap` built with `useMemo` for O(1) lookup
- [x] Renders: `AddZone(new-row, 0)` → for each row: flex-row of cards with `ColAddZone` between them + trailing `ColAddZone` → `AddZone(new-row, rowIdx+1)`
- [x] Each card wrapped in `flex: 1, minWidth: 0` div for equal widths
- [x] Drag-and-drop wiring and FLIP animation preserved unchanged
- [x] Empty state renders single `AddZone(new-row, 0)`

### 4. Update `Dashboard` — `rows` state [x]
- [x] Added `rows` state: `initialCharts.map((c) => ({ id: \`row-${c.id}\`, chartIds: [c.id] }))`

### 5. Update `handleReorder` [x]
- [x] Operates on `rows`: find (rowIdx, colIdx) for both IDs, splice from source, insert before target, filter empty rows

### 6. Update `handleRemoveCard` [x]
- [x] Removes chart id from rows; filters out empty rows

### 7. Update `handleAddFromDialog` [x]
- [x] Position is now `{ type: "new-row", rowIndex } | { type: "in-row", rowId, colIndex }`
- [x] `new-row`: splices a new single-chart row at `rowIndex`
- [x] `in-row`: splices chart id into the target row's `chartIds`; falls back to appending a new row if `rowId` not found

### 8. Update `ElementWideChat` — add action [x]
- [x] Accepts `setRows` prop
- [x] On `data.action === "add"`: pushes `{ id: \`row-${data.id}\`, chartIds: [data.id] }` to rows

### 9. Wire updated props in `Dashboard` JSX [x]
- [x] `<ChartGrid ... rows={rows} ...>`
- [x] `<ElementWideChat ... setRows={setRows} ...>`

### 10. Lint + format [x]
- [x] No Python files changed; JSX-only change — ruff not applicable
- [x] Verified: no remaining `getGridStyle` references; all position types use object form

---

## Progress log

| # | Task | Status |
|---|---|---|
| 1 | Remove `getGridStyle` | ✅ done |
| 2 | Add `ColAddZone` | ✅ done |
| 3 | Rewrite `ChartGrid` | ✅ done |
| 4 | `rows` state in `Dashboard` | ✅ done |
| 5 | Update `handleReorder` | ✅ done |
| 6 | Update `handleRemoveCard` | ✅ done |
| 7 | Update `handleAddFromDialog` | ✅ done |
| 8 | `ElementWideChat` add action | ✅ done |
| 9 | Wire props | ✅ done |
| 10 | Lint + format | ✅ done |
