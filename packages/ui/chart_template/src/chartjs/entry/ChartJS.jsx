// Chainlit injects `props` globally for custom elements.

import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import AddChartDialog from "../components/AddChartDialog.jsx";
import ChartCard from "../components/ChartCard.jsx";
import ChartGrid from "../components/ChartGrid.jsx";
import ElementWideChat from "../components/ElementWideChat.jsx";
import FilterBar from "../components/FilterBar.jsx";

const BUNDLE_SRC = "/public/chartjs.bundle.js";

function loadChartJS() {
  if (window.Chart) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${BUNDLE_SRC}"]`);
    if (existing) {
      existing.addEventListener("load", resolve);
      existing.addEventListener("error", reject);
      return;
    }
    const script = document.createElement("script");
    script.src = BUNDLE_SRC;
    script.onload = resolve;
    script.onerror = reject;
    document.head.appendChild(script);
  });
}

function ChartCanvas({ config }) {
  const canvasRef = useRef(null);
  const chartRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !config || !config.type) return;

    let cancelled = false;

    loadChartJS().then(() => {
      if (cancelled || !canvasRef.current) return;

      if (chartRef.current) {
        chartRef.current.destroy();
        chartRef.current = null;
      }

      const renderOptions = {
        maintainAspectRatio: false,
        ...(config.options || {}),
        plugins: {
          ...(config.options?.plugins || {}),
          title: { ...(config.options?.plugins?.title || {}), display: false },
        },
      };
      chartRef.current = new window.Chart(canvasRef.current, {
        ...config,
        options: renderOptions,
      });
      chartRef.current.resize();
    });

    return () => {
      cancelled = true;
      if (chartRef.current) {
        chartRef.current.destroy();
        chartRef.current = null;
      }
    };
  }, [config]);

  return (
    <div style={{ position: "relative", width: "100%", height: "320px", maxHeight: "400px" }}>
      <canvas ref={canvasRef} style={{ width: "100%", height: "100%", display: "block" }} />
    </div>
  );
}

function DragHandle({ visible }) {
  return (
    <span
      style={{
        cursor: "grab",
        fontSize: "1rem",
        lineHeight: 1,
        padding: "2px 4px",
        color: "#888",
        opacity: visible ? 1 : 0,
        transition: "opacity 150ms ease",
        userSelect: "none",
      }}
    >
      ⠿
    </span>
  );
}

function RemoveButton({ onRemove }) {
  return (
    <button
      onClick={(e) => {
        e.stopPropagation();
        onRemove();
      }}
      style={{
        background: "none",
        border: "none",
        cursor: "pointer",
        fontSize: "0.9rem",
        padding: "2px 6px",
        lineHeight: 1,
        color: "#666",
      }}
    >
      ✕
    </button>
  );
}

function getChartOrderKey(rows) {
  return rows.map((row) => `${row.id}:${row.chartIds.join(",")}`).join("|");
}

function captureFlipPositions(cardRefs) {
  const snap = {};
  for (const [id, el] of Object.entries(cardRefs.current)) {
    if (el) snap[id] = el.getBoundingClientRect();
  }
  return snap;
}

function applyFlipAnimation(cardRefs, prevRects) {
  if (!prevRects) return;
  for (const [id, el] of Object.entries(cardRefs.current)) {
    if (!el || !prevRects[id]) continue;
    const after = el.getBoundingClientRect();
    const dy = prevRects[id].top - after.top;
    const dx = prevRects[id].left - after.left;
    if (Math.abs(dy) < 1 && Math.abs(dx) < 1) continue;
    el.style.transition = "none";
    el.style.transform = `translate(${dx}px,${dy}px)`;
    void el.getBoundingClientRect();
    el.style.transition = "transform 300ms cubic-bezier(0.25,0.46,0.45,0.94)";
    el.style.transform = "";
  }
}

function useFlipAnimation(cardRefs, chartOrderKey) {
  const prevRects = useRef(null);

  function capturePositions() {
    prevRects.current = captureFlipPositions(cardRefs);
  }

  useLayoutEffect(() => {
    const prev = prevRects.current;
    if (!prev) return;
    prevRects.current = null;
    applyFlipAnimation(cardRefs, prev);
  }, [cardRefs, chartOrderKey]);

  return { capturePositions };
}

function AddZone({ position, onOpenAddDialog }) {
  const [hovered, setHovered] = useState(false);
  return (
    <div
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onClick={() => onOpenAddDialog(position)}
      style={{
        width: "100%",
        height: hovered ? "36px" : "10px",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        cursor: "pointer",
        transition: "height 180ms ease, opacity 180ms ease",
        opacity: hovered ? 1 : 0,
        borderRadius: "8px",
        border: hovered ? "1px dashed rgba(128,128,128,0.6)" : "none",
        background: hovered ? "rgba(128,128,128,0.08)" : "transparent",
        userSelect: "none",
        flexShrink: 0,
      }}
    >
      {hovered && (
        <span style={{ fontSize: "1.2rem", color: "rgba(100,100,100,0.8)", lineHeight: 1, fontWeight: 400 }}>+</span>
      )}
    </div>
  );
}

function ColAddZone({ position, onOpenAddDialog }) {
  const [hovered, setHovered] = useState(false);
  return (
    <div
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onClick={() => onOpenAddDialog(position)}
      style={{
        alignSelf: "stretch",
        width: hovered ? "36px" : "8px",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        cursor: "pointer",
        transition: "width 180ms ease, opacity 180ms ease",
        opacity: hovered ? 1 : 0,
        borderRadius: "8px",
        border: hovered ? "1px dashed rgba(128,128,128,0.6)" : "none",
        background: hovered ? "rgba(128,128,128,0.08)" : "transparent",
        userSelect: "none",
        flexShrink: 0,
      }}
    >
      {hovered && (
        <span style={{ fontSize: "1.2rem", color: "rgba(100,100,100,0.8)", lineHeight: 1, fontWeight: 400 }}>+</span>
      )}
    </div>
  );
}

function EditModeToggle({ editMode, onToggle, widgetHovered }) {
  return (
    <button
      onClick={onToggle}
      style={{
        background: "none",
        border: "none",
        borderRadius: "4px",
        cursor: "pointer",
        padding: "4px",
        lineHeight: 1,
        color: "#888",
        opacity: widgetHovered || editMode ? 1 : 0.15,
        transition: "opacity 150ms ease",
        display: "flex",
        alignItems: "center",
      }}
    >
      {editMode ? (
        "✓"
      ) : (
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
          <path fillRule="evenodd" clipRule="evenodd" d="M13.2929 4.29291C15.0641 2.52167 17.9359 2.52167 19.7071 4.2929C21.4784 6.06414 21.4784 8.93588 19.7071 10.7071L18.7073 11.7069L11.6135 18.8007C10.8766 19.5376 9.92793 20.0258 8.89999 20.1971L4.16441 20.9864C3.84585 21.0395 3.52127 20.9355 3.29291 20.7071C3.06454 20.4788 2.96053 20.1542 3.01362 19.8356L3.80288 15.1C3.9742 14.0721 4.46243 13.1234 5.19932 12.3865L13.2929 4.29291ZM13 7.41422L6.61353 13.8007C6.1714 14.2428 5.87846 14.8121 5.77567 15.4288L5.21656 18.7835L8.57119 18.2244C9.18795 18.1216 9.75719 17.8286 10.1993 17.3865L16.5858 11L13 7.41422ZM18 9.5858L14.4142 6.00001L14.7071 5.70712C15.6973 4.71693 17.3027 4.71693 18.2929 5.70712C19.2831 6.69731 19.2831 8.30272 18.2929 9.29291L18 9.5858Z" fill="currentColor"/>
        </svg>
      )}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Custom calendar date picker (fully replaces native <input type="date">)
// ---------------------------------------------------------------------------

const _MONTH_ABBR = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

/** Convert any recognised label to yyyy-mm-dd, or "" if unrecognised. */
function labelToDateValue(label) {
  if (!label) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(label)) return label;
  if (/^\d{4}-\d{2}$/.test(label)) return `${label}-01`;
  const m = label.match(/^([A-Za-z]{3,})\s+(\d{4})$/);
  if (m) {
    const mo = _MONTH_ABBR.indexOf(m[1].toLowerCase().slice(0, 3));
    if (mo >= 0) return `${m[2]}-${String(mo + 1).padStart(2, "0")}-01`;
  }
  return "";
}

/** Find the index in indexLabels whose date value best matches dateStr (yyyy-mm-dd). */
function dateValueToIndex(dateStr, labels) {
  if (!dateStr) return -1;
  for (let i = 0; i < labels.length; i++) {
    if (labelToDateValue(labels[i]) === dateStr) return i;
  }
  const target = Date.parse(dateStr);
  if (Number.isNaN(target)) return -1;
  let best = 0;
  let bestDiff = Infinity;
  for (let i = 0; i < labels.length; i++) {
    const lv = Date.parse(labelToDateValue(labels[i]));
    if (Number.isNaN(lv)) continue;
    const diff = Math.abs(lv - target);
    if (diff < bestDiff) {
      bestDiff = diff;
      best = i;
    }
  }
  return best;
}

function getDateFilterBounds(labels) {
  return {
    minDateVal: labelToDateValue(labels[0]),
    maxDateVal: labelToDateValue(labels[labels.length - 1]),
  };
}

function getDateFilterDisplayValue(labels, index, fallbackIndex) {
  return labelToDateValue(labels[index] || labels[fallbackIndex]);
}


function applyFilters(config, filteredBy, filterValues, filters) {
  if (!filteredBy || filteredBy.length === 0) return config;

  const activeFilters = filters.filter((f) => filteredBy.includes(f.id));
  if (activeFilters.length === 0) return config;

  const cloned = JSON.parse(JSON.stringify(config));
  const labels = cloned.data.labels || [];

  function getPointValue(point, dimension, labelIndex) {
    if (typeof point === "object" && point !== null && dimension in point) {
      return point[dimension];
    }
    return labels[labelIndex];
  }

  function keepPoint(point, index) {
    return activeFilters.every((f) => {
      const value = filterValues[f.id];
      const dimVal = getPointValue(point, f.dimension, index);
      if (f.type === "dropdown") {
        if (value === "All" || value === undefined || value === null) return true;
        return dimVal === value;
      }
      if (f.type === "range") {
        if (value === undefined || value === null) return true;
        const [min, max] = value;
        if (f.indexLabels) {
          const idx = f.indexLabels.indexOf(String(dimVal));
          if (idx === -1) return true;
          return idx >= Math.round(min) && idx <= Math.round(max);
        }
        return dimVal >= min && dimVal <= max;
      }
      return true;
    });
  }

  const firstDataset = cloned.data.datasets[0];
  const sampleData = firstDataset ? firstDataset.data : [];
  const refLen = cloned.data.labels ? cloned.data.labels.length : sampleData.length;
  const keepIndices = Array.from({ length: refLen }, (_, i) => i).filter((i) => keepPoint(sampleData[i] ?? null, i));

  cloned.data.datasets = cloned.data.datasets.map((ds) => ({
    ...ds,
    data: keepIndices.filter((i) => i < ds.data.length).map((i) => ds.data[i]),
  }));

  if (cloned.data.labels) {
    cloned.data.labels = keepIndices.map((i) => labels[i]);
  }

  return cloned;
}

function deriveFilterDefinition(filter, charts) {
  const linked = charts.filter((c) => (c.filteredBy || []).includes(filter.id));
  if (linked.length === 0) return filter;

  const existingOptSet =
    filter.type === "dropdown" && filter.options && filter.options.length > 0
      ? new Set(filter.options.filter((o) => o !== "All").map((o) => String(o).toLowerCase()))
      : null;

  const vals = [];
  for (const chart of linked) {
    const labels = chart.config?.data?.labels || [];
    const data = chart.config?.data?.datasets?.[0]?.data || [];
    const labelsRelevant =
      existingOptSet === null || labels.some((l) => existingOptSet.has(String(l).toLowerCase()));
    for (let i = 0; i < data.length; i++) {
      const point = data[i];
      let v;
      if (typeof point === "object" && point !== null && filter.dimension in point) {
        v = point[filter.dimension];
      } else if (labelsRelevant) {
        v = labels[i];
      }
      if (v !== undefined && v !== null) vals.push(v);
    }
  }

  if (vals.length === 0) return filter;

  if (filter.type === "dropdown") {
    const unique = [...new Set(vals.map(String))];
    return { ...filter, options: ["All", ...unique] };
  }

  if (filter.type === "range") {
    const nums = vals.map(Number).filter((n) => !isNaN(n));
    if (nums.length > 0) {
      return { ...filter, min: Math.min(...nums), max: Math.max(...nums) };
    }
    const seen = new Set();
    const ordered = [];
    for (const v of vals) {
      const s = String(v);
      if (!seen.has(s)) {
        seen.add(s);
        ordered.push(s);
      }
    }
    if (ordered.length > 1) {
      return { ...filter, min: 0, max: ordered.length - 1, step: 1, indexLabels: ordered };
    }
    return filter;
  }

  return filter;
}

function getInitialFilterValues(filters, charts) {
  const init = {};
  for (const f of filters.map((filter) => deriveFilterDefinition(filter, charts))) {
    init[f.id] = f.type === "range" ? [f.min, f.max] : (f.options || [])[0] ?? f.default;
  }
  return init;
}

function clampFilterValues(prev, effectiveFilters) {
  let dirty = false;
  const next = { ...prev };
  for (const f of effectiveFilters) {
    if (next[f.id] === undefined) {
      next[f.id] = f.type === "range" ? [f.min, f.max] : (f.options || [])[0] ?? f.default;
      dirty = true;
    } else if (f.type === "dropdown" && !(f.options || []).includes(next[f.id])) {
      next[f.id] = (f.options || [])[0] ?? f.default;
      dirty = true;
    } else if (f.type === "range" && Array.isArray(next[f.id])) {
      const [lo, hi] = next[f.id];
      const clo = Math.max(f.min, Math.min(lo, f.max));
      const chi = Math.max(f.min, Math.min(hi, f.max));
      if (clo !== lo || chi !== hi) {
        next[f.id] = [clo, chi];
        dirty = true;
      }
    }
  }
  return dirty ? next : prev;
}

function Dashboard({ charts: initialCharts, filters: initialFilters, rows: initialRows, dashboardId, apiBase, authToken }) {
  const [charts, setCharts] = useState(initialCharts);
  const [rows, setRows] = useState(() =>
    initialRows && initialRows.length > 0
      ? initialRows
      : initialCharts.map((c) => ({ id: `row-${c.id}`, chartIds: [c.id] }))
  );
  const [filters, setFilters] = useState(initialFilters);
  const [filterValues, setFilterValues] = useState(() => getInitialFilterValues(initialFilters, initialCharts));
  const [editMode, setEditMode] = useState(false);
  const [selectedChartIds, setSelectedChartIds] = useState(new Set());
  const [widgetHovered, setWidgetHovered] = useState(false);
  const [addDialogPosition, setAddDialogPosition] = useState(null);

  const effectiveFilters = useMemo(
    () => filters.map((f) => deriveFilterDefinition(f, charts)),
    [filters, charts]
  );

  useEffect(() => {
    setFilterValues((prev) => clampFilterValues(prev, effectiveFilters));
  }, [effectiveFilters]);

  // Persist layout/chart changes back to the server so they survive page reload.
  const _layoutPersisted = useRef(false);
  useEffect(() => {
    if (!_layoutPersisted.current) {
      _layoutPersisted.current = true;
      return;
    }
    const timer = setTimeout(() => {
      const headers = { "Content-Type": "application/json" };
      if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
      fetch(`${apiBase}/chart/update-layout`, {
        method: "POST",
        headers,
        body: JSON.stringify({ dashboard_id: dashboardId, charts, rows, filters }),
      }).catch(() => {});
    }, 600);
    return () => clearTimeout(timer);
  }, [charts, rows, filters]);

  const filteredConfigs = useMemo(() => {
    const result = {};
    for (const chart of charts) {
      result[chart.id] = applyFilters(chart.config, chart.filteredBy || [], filterValues, effectiveFilters);
    }
    return result;
  }, [charts, filterValues, effectiveFilters]);

  function handleToggleEditMode() {
    if (editMode) {
      setEditMode(false);
      setSelectedChartIds(new Set());
    } else {
      setEditMode(true);
    }
  }

  function handleCardClick(id) {
    setSelectedChartIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function handleFilterChange(filterId, value) {
    setFilterValues((prev) => ({ ...prev, [filterId]: value }));
  }

  function handleChartRemove(id) {
    setCharts((prev) => prev.filter((c) => c.id !== id));
    setRows((prev) => {
      const removed = prev
        .map((row) => ({ ...row, chartIds: row.chartIds.filter((chartId) => chartId !== id) }))
        .filter((row) => row.chartIds.length > 0);
      return removed;
    });
    setSelectedChartIds((prev) => {
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  }

  function handleRowsReorder(nextRows) {
    setRows(nextRows);
  }

  function handleOpenAddDialog(position) {
    setAddDialogPosition(position);
  }

  function handleAddFromDialog(chart, position) {
    setCharts((prev) => [...prev, chart]);
    setRows((prev) => {
      const nextRow = { id: `row-${chart.id}`, chartIds: [chart.id] };
      if (!position) return [...prev, nextRow];
      if (position.type === "new-row") {
        const insertAt = Math.max(0, Math.min(position.rowIndex, prev.length));
        return [...prev.slice(0, insertAt), nextRow, ...prev.slice(insertAt)];
      }
      if (position.type === "in-row") {
        return prev.map((row) => {
          if (row.id !== position.rowId) return row;
          const insertAt = Math.max(0, Math.min(position.colIndex, row.chartIds.length));
          return {
            ...row,
            chartIds: [...row.chartIds.slice(0, insertAt), chart.id, ...row.chartIds.slice(insertAt)],
          };
        });
      }
      return [...prev, nextRow];
    });
    setAddDialogPosition(null);
  }

  function handleRemoveFilter(filterId) {
    setFilters((prev) => prev.filter((f) => f.id !== filterId));
    setFilterValues((prev) => {
      const next = { ...prev };
      delete next[filterId];
      return next;
    });
    setCharts((prev) => prev.map((chart) => ({
      ...chart,
      filteredBy: (chart.filteredBy || []).filter((id) => id !== filterId),
    })));
  }

  return (
    <div
      style={{
        position: "relative",
        display: "flex",
        flexDirection: "column",
        gap: "16px",
      }}
      onMouseEnter={() => setWidgetHovered(true)}
      onMouseLeave={() => setWidgetHovered(false)}
    >
      <EditModeToggle editMode={editMode} widgetHovered={widgetHovered} onToggle={handleToggleEditMode} />
      {effectiveFilters.length > 0 && (
        <FilterBar
          filters={effectiveFilters}
          filterValues={filterValues}
          onFilterChange={handleFilterChange}
          editMode={editMode}
          onRemoveFilter={handleRemoveFilter}
          getDateFilterBounds={getDateFilterBounds}
          getDateFilterDisplayValue={getDateFilterDisplayValue}
          dateValueToIndex={dateValueToIndex}
        />
      )}
      <ChartGrid
        charts={charts}
        rows={rows}
        filteredConfigs={filteredConfigs}
        editMode={editMode}
        selectedChartIds={selectedChartIds}
        onCardClick={handleCardClick}
        onRemoveCard={handleChartRemove}
        onReorder={handleRowsReorder}
        onOpenAddDialog={handleOpenAddDialog}
        ChartCard={ChartCard}
        AddZone={AddZone}
        ColAddZone={ColAddZone}
        DragHandle={DragHandle}
        RemoveButton={RemoveButton}
        ChartCanvas={ChartCanvas}
        useFlipAnimation={useFlipAnimation}
        getChartOrderKey={getChartOrderKey}
      />
      {editMode && (
        <ElementWideChat
          dashboardId={dashboardId}
          apiBase={apiBase}
          authToken={authToken}
          selectedChartIds={selectedChartIds}
          charts={charts}
          setCharts={setCharts}
          setRows={setRows}
          filters={filters}
          setFilters={setFilters}
          setFilterValues={setFilterValues}
        />
      )}
      {addDialogPosition !== null && (
        <AddChartDialog
          position={addDialogPosition}
          dashboardId={dashboardId}
          apiBase={apiBase}
          authToken={authToken}
          charts={charts}
          filters={filters}
          onAdd={handleAddFromDialog}
          onClose={() => setAddDialogPosition(null)}
        />
      )}
    </div>
  );
}

function normalizeChartsFromProps() {
  return props.charts || (props.config ? [{ id: "chart-0", title: props.title || "", config: props.config, filteredBy: [] }] : []);
}

function normalizeFiltersFromProps() {
  return props.filters || [];
}

function normalizeRowsFromProps() {
  return props.rows || [];
}

function normalizeDashboardIdFromProps() {
  return props.dashboardId || "dashboard-0";
}

function normalizeApiBaseFromProps() {
  return props.apiBase || "";
}

// Chainlit injects `props` globally for custom elements.
// Backward-compatibility shim: if old single-chart props are passed (props.config present,
// props.charts absent), normalise to the multi-chart format so existing sessions keep working.
function ChartJS() {
  const charts = normalizeChartsFromProps();
  const filters = normalizeFiltersFromProps();
  const rows = normalizeRowsFromProps();
  const dashboardId = normalizeDashboardIdFromProps();
  const apiBase = normalizeApiBaseFromProps();
  const authToken = props.authToken || "";

  return <Dashboard charts={charts} filters={filters} rows={rows} dashboardId={dashboardId} apiBase={apiBase} authToken={authToken} />;
}

export {
  Dashboard,
  normalizeApiBaseFromProps,
  normalizeChartsFromProps,
  normalizeDashboardIdFromProps,
  normalizeFiltersFromProps,
  applyFilters,
  applyFlipAnimation,
  captureFlipPositions,
  clampFilterValues,
  dateValueToIndex,
  deriveFilterDefinition,
  getChartOrderKey,
  getDateFilterBounds,
  getDateFilterDisplayValue,
  getInitialFilterValues,
  labelToDateValue,
  useFlipAnimation,
  ChartJS as default,
};

