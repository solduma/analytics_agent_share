import React, { useState, useRef, useEffect, useMemo, useLayoutEffect } from "react";
function AddChartDialog({ position, onClose, onAdd, dashboardId, apiBase, authToken, charts, filters }) {
  const [instruction, setInstruction] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);
  useEffect(() => {
    if (inputRef.current) inputRef.current.focus();
  }, []);
  async function handleSubmit() {
    const text = instruction.trim();
    if (!text || loading) return;
    setLoading(true);
    setError(null);
    try {
      const headers = { "Content-Type": "application/json" };
      if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
      const resp = await fetch(`${apiBase}/chart/action`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          dashboard_id: dashboardId,
          instruction: text,
          chart_ids: null,
          current_configs: charts.map((c) => ({ id: c.id, config: c.config })),
          filters,
          force_action: "add"
        })
      });
      if (!resp.ok) throw new Error(`${resp.status}`);
      const data = await resp.json();
      if (data.action === "add") {
        onAdd(data, position);
        onClose();
      } else {
        setError("Unexpected response from server.");
      }
    } catch (err) {
      setError(err.message || "Request failed");
    } finally {
      setLoading(false);
    }
  }
  function handleKeyDown(e) {
    if (e.key === "Enter") handleSubmit();
    if (e.key === "Escape") onClose();
  }
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      style: {
        position: "fixed",
        inset: 0,
        zIndex: 1e3,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "rgba(0,0,0,0.45)",
        backdropFilter: "blur(4px)"
      },
      onClick: (e) => {
        if (e.target === e.currentTarget) onClose();
      }
    },
    /* @__PURE__ */ React.createElement(
      "div",
      {
        style: {
          background: "rgba(30,30,40,0.95)",
          border: "1px solid rgba(255,255,255,0.14)",
          borderRadius: "16px",
          boxShadow: "0 24px 64px rgba(0,0,0,0.5)",
          padding: "24px",
          width: "min(480px, 90vw)",
          display: "flex",
          flexDirection: "column",
          gap: "14px"
        }
      },
      /* @__PURE__ */ React.createElement("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "center" } }, /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 600, fontSize: "1rem", color: "rgba(255,255,255,0.85)" } }, "Add a new chart"), /* @__PURE__ */ React.createElement(
        "button",
        {
          onClick: onClose,
          style: { background: "none", border: "none", cursor: "pointer", fontSize: "1.1rem", color: "#888", padding: "2px 6px" }
        },
        "✕"
      )),
      /* @__PURE__ */ React.createElement("span", { style: { fontSize: "0.8rem", color: "rgba(255,255,255,0.4)", marginTop: "-6px" } }, "A new chart canvas will be added to the dashboard."),
      /* @__PURE__ */ React.createElement(
        "input",
        {
          ref: inputRef,
          value: instruction,
          onChange: (e) => setInstruction(e.target.value),
          onKeyDown: handleKeyDown,
          placeholder: "e.g. bar chart of monthly revenue",
          disabled: loading,
          style: {
            background: "rgba(255,255,255,0.06)",
            border: "1px solid rgba(255,255,255,0.18)",
            borderRadius: "10px",
            padding: "10px 14px",
            fontSize: "0.9rem",
            color: "inherit",
            fontFamily: "inherit",
            outline: "none",
            width: "100%",
            boxSizing: "border-box"
          }
        }
      ),
      error && /* @__PURE__ */ React.createElement("div", { style: { fontSize: "0.8rem", color: "#e53935" } }, error),
      /* @__PURE__ */ React.createElement("div", { style: { display: "flex", justifyContent: "flex-end", gap: "8px" } }, /* @__PURE__ */ React.createElement(
        "button",
        {
          onClick: onClose,
          style: {
            background: "rgba(255,255,255,0.06)",
            border: "1px solid rgba(255,255,255,0.14)",
            borderRadius: "8px",
            padding: "8px 16px",
            cursor: "pointer",
            fontSize: "0.85rem",
            color: "inherit"
          }
        },
        "Cancel"
      ), /* @__PURE__ */ React.createElement(
        "button",
        {
          onClick: handleSubmit,
          disabled: !instruction.trim() || loading,
          style: {
            background: instruction.trim() && !loading ? "#e91e8c" : "rgba(128,128,128,0.2)",
            border: "none",
            borderRadius: "8px",
            padding: "8px 20px",
            cursor: instruction.trim() && !loading ? "pointer" : "default",
            fontSize: "0.85rem",
            color: "white",
            fontWeight: 600,
            transition: "background 150ms ease"
          }
        },
        loading ? "Adding…" : "Add"
      ))
    )
  );
}
function ChartCard({
  chart,
  filteredConfig,
  editMode,
  isSelected,
  isDragging,
  isDropTarget,
  onCardClick,
  onRemove,
  onDragStart,
  onDragOver,
  onDrop,
  onDragEnd,
  cardRef,
  DragHandle: DragHandle2,
  RemoveButton: RemoveButton2,
  ChartCanvas: ChartCanvas2
}) {
  const [cardHovered, setCardHovered] = useState(false);
  let border = "1px solid rgba(255,255,255,0.14)";
  let boxShadow = "0 4px 24px rgba(0,0,0,0.18), inset 0 1px 0 rgba(255,255,255,0.08)";
  let background = "rgba(255,255,255,0.06)";
  if (isSelected) {
    border = "1.5px solid rgba(0,212,255,0.9)";
    boxShadow = "0 0 0 1px rgba(0,212,255,0.4), 0 0 18px rgba(0,212,255,0.3), inset 0 0 12px rgba(0,212,255,0.05)";
    background = "rgba(0,212,255,0.04)";
  } else if (isDropTarget) {
    border = "2px solid #e91e8c";
    boxShadow = "0 0 0 1px rgba(233,30,140,0.3), 0 4px 24px rgba(0,0,0,0.18)";
  } else if (cardHovered && !editMode) {
    boxShadow = "0 8px 32px rgba(0,0,0,0.24), inset 0 1px 0 rgba(255,255,255,0.12)";
    border = "1px solid rgba(255,255,255,0.22)";
  }
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      ref: cardRef,
      draggable: true,
      onDragStart: () => onDragStart(chart.id),
      onDragOver: (e) => {
        e.preventDefault();
        onDragOver(chart.id);
      },
      onDrop: (e) => {
        e.preventDefault();
        onDrop(chart.id);
      },
      onDragEnd: () => onDragEnd(),
      onClick: editMode ? () => onCardClick(chart.id) : void 0,
      onMouseEnter: () => setCardHovered(true),
      onMouseLeave: () => setCardHovered(false),
      style: {
        padding: "16px",
        borderRadius: "16px",
        border,
        boxShadow,
        background,
        backdropFilter: "blur(12px)",
        WebkitBackdropFilter: "blur(12px)",
        opacity: isDragging ? 0.4 : 1,
        cursor: editMode ? "pointer" : "default",
        transition: "box-shadow 200ms ease, border-color 200ms ease, opacity 150ms ease",
        willChange: "transform"
      }
    },
    /* @__PURE__ */ React.createElement("div", { style: { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "4px" } }, /* @__PURE__ */ React.createElement("div", { style: { display: "flex", alignItems: "center", gap: "4px" } }, /* @__PURE__ */ React.createElement(DragHandle2, { visible: cardHovered }), chart.title && /* @__PURE__ */ React.createElement("h3", { style: { margin: 0, fontSize: "1rem", fontWeight: 600 } }, chart.title)), editMode && /* @__PURE__ */ React.createElement(RemoveButton2, { onRemove: () => onRemove(chart.id) })),
    /* @__PURE__ */ React.createElement(ChartCanvas2, { config: filteredConfig })
  );
}
function ChartGrid({
  charts,
  rows,
  filteredConfigs,
  editMode,
  selectedChartIds,
  onCardClick,
  onRemoveCard,
  onReorder,
  onOpenAddDialog,
  ChartCard: ChartCard2,
  AddZone: AddZone2,
  ColAddZone: ColAddZone2,
  DragHandle: DragHandle2,
  RemoveButton: RemoveButton2,
  ChartCanvas: ChartCanvas2,
  useFlipAnimation: useFlipAnimation2,
  getChartOrderKey: getChartOrderKey2
}) {
  const draggedIdRef = useRef(null);
  const [draggedId, setDraggedId] = useState(null);
  const [dropTargetId, setDropTargetId] = useState(null);
  const cardRefs = useRef({});
  const chartOrderKey = getChartOrderKey2(rows);
  const { capturePositions } = useFlipAnimation2(cardRefs, chartOrderKey);
  const chartMap = useMemo(() => {
    const m = {};
    for (const c of charts) m[c.id] = c;
    return m;
  }, [charts]);
  function handleDragStart(id) {
    draggedIdRef.current = id;
    setDraggedId(id);
  }
  function handleDragOver(id) {
    if (id !== draggedIdRef.current) setDropTargetId(id);
  }
  function handleDrop(targetId) {
    const sourceId = draggedIdRef.current;
    if (sourceId !== null && sourceId !== targetId) {
      capturePositions();
      let sourceRow = -1, sourceCol = -1, targetRow = -1, targetCol = -1;
      for (let r = 0; r < rows.length; r++) {
        for (let c = 0; c < rows[r].chartIds.length; c++) {
          if (rows[r].chartIds[c] === sourceId) {
            sourceRow = r;
            sourceCol = c;
          }
          if (rows[r].chartIds[c] === targetId) {
            targetRow = r;
            targetCol = c;
          }
        }
      }
      if (sourceRow !== -1 && targetRow !== -1) {
        const next = rows.map((row) => ({ ...row, chartIds: [...row.chartIds] }));
        next[sourceRow].chartIds[sourceCol] = targetId;
        next[targetRow].chartIds[targetCol] = sourceId;
        onReorder(next);
      }
    }
    draggedIdRef.current = null;
    setDraggedId(null);
    setDropTargetId(null);
  }
  function handleDragEnd() {
    draggedIdRef.current = null;
    setDraggedId(null);
    setDropTargetId(null);
  }
  if (!rows || rows.length === 0) {
    return /* @__PURE__ */ React.createElement("div", { style: { display: "flex", flexDirection: "column", gap: 0 } }, /* @__PURE__ */ React.createElement(AddZone2, { position: { type: "new-row", rowIndex: 0 }, onOpenAddDialog }));
  }
  return /* @__PURE__ */ React.createElement("div", { style: { display: "flex", flexDirection: "column", gap: 0 } }, /* @__PURE__ */ React.createElement(AddZone2, { position: { type: "new-row", rowIndex: 0 }, onOpenAddDialog }), rows.map((row, rowIdx) => /* @__PURE__ */ React.createElement("div", { key: row.id, style: { display: "flex", flexDirection: "column", gap: 0 } }, /* @__PURE__ */ React.createElement("div", { style: { display: "flex", alignItems: "stretch", gap: 0 } }, row.chartIds.map((chartId, colIdx) => {
    const chart = chartMap[chartId];
    if (!chart) return null;
    return /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement(
      ColAddZone2,
      {
        key: `col-add-${row.id}-${colIdx}`,
        position: { type: "in-row", rowId: row.id, colIndex: colIdx },
        onOpenAddDialog
      }
    ), /* @__PURE__ */ React.createElement("div", { key: chartId, style: { flex: 1, minWidth: 0 } }, /* @__PURE__ */ React.createElement(
      ChartCard2,
      {
        chart,
        filteredConfig: filteredConfigs[chartId],
        editMode,
        isSelected: selectedChartIds.has(chartId),
        isDragging: draggedId === chartId,
        isDropTarget: dropTargetId === chartId,
        onCardClick,
        onRemove: onRemoveCard,
        onDragStart: handleDragStart,
        onDragOver: handleDragOver,
        onDrop: handleDrop,
        onDragEnd: handleDragEnd,
        cardRef: (el) => {
          cardRefs.current[chartId] = el;
        },
        DragHandle: DragHandle2,
        RemoveButton: RemoveButton2,
        ChartCanvas: ChartCanvas2
      }
    )));
  }), /* @__PURE__ */ React.createElement(
    ColAddZone2,
    {
      position: { type: "in-row", rowId: row.id, colIndex: row.chartIds.length },
      onOpenAddDialog
    }
  )), /* @__PURE__ */ React.createElement(AddZone2, { position: { type: "new-row", rowIndex: rowIdx + 1 }, onOpenAddDialog }))));
}
function ReanalysisNotice() {
  return /* @__PURE__ */ React.createElement("div", { style: { fontSize: "0.85rem", color: "#666", marginTop: "4px" } }, "Re-analysis triggered — fetching updated data…");
}
function ElementWideChat({ dashboardId, apiBase, authToken, selectedChartIds, charts, setCharts, setRows, filters, setFilters, setFilterValues }) {
  const [instruction, setInstruction] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState(null);
  const [reanalysisTriggered, setReanalysisTriggered] = useState(false);
  const textareaRef = useRef(null);
  function autoResize() {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
  }
  async function handleSend() {
    if (!instruction.trim()) return;
    setChatLoading(true);
    setChatError(null);
    const chartIds = selectedChartIds.size > 0 ? [...selectedChartIds] : null;
    const currentConfigs = charts.map((c) => ({ id: c.id, config: c.config }));
    try {
      const headers = { "Content-Type": "application/json" };
      if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
      const resp = await fetch(`${apiBase}/chart/action`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          dashboard_id: dashboardId,
          instruction,
          chart_ids: chartIds,
          current_configs: currentConfigs,
          filters
        })
      });
      if (!resp.ok) throw new Error(`${resp.status}`);
      const data = await resp.json();
      if (data.action === "edit") {
        setCharts(
          (prev) => prev.map((c) => {
            const updated = data.results.find((r) => r.id === c.id);
            return updated ? { ...c, config: updated.config, title: updated.title } : c;
          })
        );
        setInstruction("");
      }
      if (data.action === "add") {
        setCharts((prev) => [
          ...prev,
          { id: data.id, title: data.title, config: data.config, filteredBy: data.filteredBy || [] }
        ]);
        setRows((prev) => [...prev, { id: `row-${data.id}`, chartIds: [data.id] }]);
        if (data.newFilters && data.newFilters.length > 0) {
          setFilters((prev) => {
            const existingIds = new Set(prev.map((f) => f.id));
            return [...prev, ...data.newFilters.filter((f) => !existingIds.has(f.id))];
          });
          setFilterValues((prev) => {
            const next = { ...prev };
            for (const f of data.newFilters) {
              if (next[f.id] === void 0) next[f.id] = f.default;
            }
            return next;
          });
        }
        setInstruction("");
      }
      if (data.action === "filter") {
        const newFilters = data.newFilters || [];
        const fallbackChartIds = data.chartIds || [];
        if (newFilters.length > 0) {
          setFilters((prev) => {
            const existingIds = new Set(prev.map((f) => f.id));
            return [...prev, ...newFilters.filter((f) => !existingIds.has(f.id))];
          });
          setFilterValues((prev) => {
            const next = { ...prev };
            for (const f of newFilters) {
              if (next[f.id] === void 0) next[f.id] = f.default;
            }
            return next;
          });
          setCharts(
            (prev) => prev.map((c) => {
              const toLink = newFilters.filter((f) => {
                const ids = f.chartIds && f.chartIds.length > 0 ? f.chartIds : fallbackChartIds;
                return ids.includes(c.id);
              }).map((f) => f.id);
              if (toLink.length === 0) return c;
              return { ...c, filteredBy: [.../* @__PURE__ */ new Set([...c.filteredBy || [], ...toLink])] };
            })
          );
        }
        setInstruction("");
      }
      setReanalysisTriggered(!!data.reanalysis_triggered);
    } catch (err) {
      setChatError(err.message || "Request failed");
    } finally {
      setChatLoading(false);
    }
  }
  const canSend = !chatLoading && instruction.trim().length > 0;
  return /* @__PURE__ */ React.createElement("div", { style: { marginTop: "16px" } }, reanalysisTriggered && /* @__PURE__ */ React.createElement(ReanalysisNotice, null), chatError && /* @__PURE__ */ React.createElement("div", { style: { fontSize: "0.8rem", color: "#e53935", marginBottom: "6px", padding: "0 4px" } }, chatError), /* @__PURE__ */ React.createElement(
    "div",
    {
      style: {
        display: "flex",
        alignItems: "flex-end",
        gap: "8px",
        border: "1px solid rgba(128,128,128,0.25)",
        borderRadius: "1rem",
        padding: "8px 8px 8px 16px",
        background: "rgba(128,128,128,0.06)",
        boxShadow: "0 1px 4px rgba(0,0,0,0.06)"
      }
    },
    /* @__PURE__ */ React.createElement(
      "textarea",
      {
        ref: textareaRef,
        value: instruction,
        onChange: (e) => {
          setInstruction(e.target.value);
          autoResize();
        },
        onKeyDown: (e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSend();
          }
        },
        placeholder: "Edit selected charts or add a new one…",
        rows: 1,
        disabled: chatLoading,
        style: {
          flex: 1,
          resize: "none",
          border: "none",
          background: "transparent",
          outline: "none",
          fontSize: "0.9rem",
          fontFamily: "inherit",
          color: "inherit",
          padding: "4px 0",
          lineHeight: 1.5,
          maxHeight: "120px",
          overflowY: "auto"
        }
      }
    ),
    /* @__PURE__ */ React.createElement(
      "button",
      {
        onClick: handleSend,
        disabled: !canSend,
        style: {
          background: canSend ? "#e91e8c" : "rgba(128,128,128,0.2)",
          border: "none",
          borderRadius: "50%",
          width: "32px",
          height: "32px",
          minWidth: "32px",
          cursor: canSend ? "pointer" : "default",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transition: "background 150ms ease"
        }
      },
      /* @__PURE__ */ React.createElement("svg", { width: "16", height: "16", viewBox: "0 0 24 24", fill: "none" }, /* @__PURE__ */ React.createElement("path", { d: "M12 20V4M12 4L6 10M12 4L18 10", stroke: "white", strokeWidth: "2.5", strokeLinecap: "round", strokeLinejoin: "round" }))
    )
  ));
}
const _MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December"
];
const _DOW = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
function _toDateStr(y, m, d) {
  return `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}
function _parseDate(s) {
  if (!s) return null;
  const [y, m, d] = s.split("-").map(Number);
  return isNaN(y) ? null : { y, m: m - 1, d };
}
function _calendarCells(year, month) {
  const firstDow = new Date(year, month, 1).getDay();
  const days = new Date(year, month + 1, 0).getDate();
  return [...Array(firstDow).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)];
}
function CalendarPicker({ value, min, max, onSelect, onClose }) {
  const init = _parseDate(value) || _parseDate(min) || { y: (/* @__PURE__ */ new Date()).getFullYear(), m: (/* @__PURE__ */ new Date()).getMonth() };
  const [vy, setVy] = useState(init.y);
  const [vm, setVm] = useState(init.m);
  const ref = useRef(null);
  useEffect(() => {
    function onDown(e) {
      if (ref.current && !ref.current.contains(e.target)) onClose();
    }
    function onKey(e) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);
  const minP = _parseDate(min);
  const maxP = _parseDate(max);
  const minY = minP ? minP.y : vy - 10;
  const maxY = maxP ? maxP.y : vy + 10;
  const years = Array.from({ length: maxY - minY + 1 }, (_, i) => minY + i);
  function prevMonth() {
    vm === 0 ? (setVm(11), setVy((y) => y - 1)) : setVm((m) => m - 1);
  }
  function nextMonth() {
    vm === 11 ? (setVm(0), setVy((y) => y + 1)) : setVm((m) => m + 1);
  }
  const cells = _calendarCells(vy, vm);
  const today = /* @__PURE__ */ new Date();
  const navBtn = {
    background: "rgba(255,255,255,0.08)",
    border: "1px solid rgba(255,255,255,0.18)",
    borderRadius: "6px",
    color: "rgba(255,255,255,0.9)",
    cursor: "pointer",
    fontSize: "1rem",
    fontWeight: 700,
    lineHeight: 1,
    padding: "5px 11px"
  };
  const ctrlSelect = {
    background: "rgba(255,255,255,0.08)",
    border: "1px solid rgba(255,255,255,0.15)",
    borderRadius: "6px",
    color: "inherit",
    cursor: "pointer",
    fontFamily: "inherit",
    fontSize: "0.85rem",
    fontWeight: 600,
    outline: "none",
    padding: "4px 6px"
  };
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      ref,
      style: {
        position: "absolute",
        top: "calc(100% + 6px)",
        left: 0,
        zIndex: 9999,
        background: "rgba(22,22,32,0.98)",
        border: "1px solid rgba(255,255,255,0.14)",
        borderRadius: "14px",
        boxShadow: "0 12px 40px rgba(0,0,0,0.6)",
        padding: "14px",
        minWidth: "256px",
        backdropFilter: "blur(16px)",
        WebkitBackdropFilter: "blur(16px)"
      }
    },
    /* @__PURE__ */ React.createElement("div", { style: { display: "flex", alignItems: "center", gap: "6px", marginBottom: "10px" } }, /* @__PURE__ */ React.createElement("button", { onClick: prevMonth, style: navBtn }, "‹"), /* @__PURE__ */ React.createElement("select", { value: vm, onChange: (e) => setVm(Number(e.target.value)), style: { ...ctrlSelect, flex: 1 } }, _MONTH_NAMES.map((n, i) => /* @__PURE__ */ React.createElement("option", { key: i, value: i }, n))), /* @__PURE__ */ React.createElement("select", { value: vy, onChange: (e) => setVy(Number(e.target.value)), style: ctrlSelect }, years.map((y) => /* @__PURE__ */ React.createElement("option", { key: y, value: y }, y))), /* @__PURE__ */ React.createElement("button", { onClick: nextMonth, style: navBtn }, "›")),
    /* @__PURE__ */ React.createElement("div", { style: { display: "grid", gridTemplateColumns: "repeat(7,1fr)", gap: "2px", marginBottom: "4px" } }, _DOW.map((d) => /* @__PURE__ */ React.createElement(
      "div",
      {
        key: d,
        style: {
          textAlign: "center",
          fontSize: "0.68rem",
          fontWeight: 600,
          color: "rgba(255,255,255,0.35)",
          padding: "2px 0"
        }
      },
      d
    ))),
    /* @__PURE__ */ React.createElement("div", { style: { display: "grid", gridTemplateColumns: "repeat(7,1fr)", gap: "2px" } }, cells.map((d, i) => {
      if (!d) return /* @__PURE__ */ React.createElement("div", { key: i });
      const ds = _toDateStr(vy, vm, d);
      const disabled = min && ds < min || max && ds > max;
      const selected = ds === value;
      const isToday = vy === today.getFullYear() && vm === today.getMonth() && d === today.getDate();
      return /* @__PURE__ */ React.createElement(
        "div",
        {
          key: i,
          onClick: () => !disabled && (onSelect(ds), onClose()),
          style: {
            textAlign: "center",
            borderRadius: "6px",
            padding: "5px 0",
            fontSize: "0.82rem",
            fontWeight: selected ? 700 : 400,
            cursor: disabled ? "default" : "pointer",
            background: selected ? "#e91e8c" : isToday ? "rgba(233,30,140,0.18)" : "transparent",
            color: disabled ? "rgba(255,255,255,0.2)" : selected ? "#fff" : "rgba(255,255,255,0.85)",
            outline: isToday && !selected ? "1px solid rgba(233,30,140,0.5)" : "none",
            transition: "background 100ms ease"
          }
        },
        d
      );
    }))
  );
}
function DateInput({ value, min, max, onChange }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);
  return /* @__PURE__ */ React.createElement("div", { ref: wrapRef, style: { position: "relative", display: "inline-block" } }, /* @__PURE__ */ React.createElement(
    "span",
    {
      onClick: () => setOpen((o) => !o),
      style: {
        fontSize: "0.85rem",
        fontFamily: "inherit",
        fontWeight: 600,
        color: "inherit",
        userSelect: "none",
        whiteSpace: "nowrap",
        cursor: "pointer",
        display: "inline-block"
      }
    },
    value || "—"
  ), open && /* @__PURE__ */ React.createElement(CalendarPicker, { value, min, max, onSelect: onChange, onClose: () => setOpen(false) }));
}
function DateRangeFilter({ filter, value, onFilterChange, getDateFilterBounds: getDateFilterBounds2, getDateFilterDisplayValue: getDateFilterDisplayValue2, dateValueToIndex: dateValueToIndex2 }) {
  const labels = filter.indexLabels;
  const loIdx = Math.round(Number((value == null ? void 0 : value[0]) ?? filter.min));
  const hiIdx = Math.round(Number((value == null ? void 0 : value[1]) ?? filter.max));
  const { minDateVal, maxDateVal } = getDateFilterBounds2(labels);
  const [loDateStr, setLoDateStr] = useState(() => getDateFilterDisplayValue2(labels, loIdx, 0));
  const [hiDateStr, setHiDateStr] = useState(() => getDateFilterDisplayValue2(labels, hiIdx, labels.length - 1));
  useEffect(() => {
    setLoDateStr(getDateFilterDisplayValue2(labels, loIdx, 0));
  }, [loIdx, labels, getDateFilterDisplayValue2]);
  useEffect(() => {
    setHiDateStr(getDateFilterDisplayValue2(labels, hiIdx, labels.length - 1));
  }, [hiIdx, labels, getDateFilterDisplayValue2]);
  if (!minDateVal) {
    const selectStyle = {
      appearance: "none",
      WebkitAppearance: "none",
      border: "none",
      background: "transparent",
      fontSize: "0.85rem",
      color: "inherit",
      fontFamily: "inherit",
      fontWeight: 600,
      cursor: "pointer",
      outline: "none"
    };
    return /* @__PURE__ */ React.createElement("div", { style: { display: "flex", gap: "6px", alignItems: "center" } }, /* @__PURE__ */ React.createElement(
      "select",
      {
        value: loIdx,
        onChange: (e) => {
          const n = Number(e.target.value);
          onFilterChange(filter.id, [n, Math.max(hiIdx, n)]);
        },
        style: selectStyle
      },
      labels.map((l, i) => /* @__PURE__ */ React.createElement("option", { key: i, value: i, disabled: i > hiIdx }, l))
    ), /* @__PURE__ */ React.createElement("span", { style: { color: "rgba(128,128,128,0.5)", fontSize: "0.75rem" } }, "→"), /* @__PURE__ */ React.createElement(
      "select",
      {
        value: hiIdx,
        onChange: (e) => {
          const n = Number(e.target.value);
          onFilterChange(filter.id, [Math.min(loIdx, n), n]);
        },
        style: selectStyle
      },
      labels.map((l, i) => /* @__PURE__ */ React.createElement("option", { key: i, value: i, disabled: i < loIdx }, l))
    ));
  }
  return /* @__PURE__ */ React.createElement("div", { style: { display: "flex", gap: "6px", alignItems: "center" } }, /* @__PURE__ */ React.createElement(
    DateInput,
    {
      value: loDateStr,
      min: minDateVal,
      max: hiDateStr,
      onChange: (dateStr) => {
        const idx = dateValueToIndex2(dateStr, labels);
        if (idx >= 0) {
          setLoDateStr(dateStr);
          onFilterChange(filter.id, [idx, Math.max(hiIdx, idx)]);
        }
      }
    }
  ), /* @__PURE__ */ React.createElement("span", { style: { color: "rgba(128,128,128,0.5)", fontSize: "0.75rem" } }, "→"), /* @__PURE__ */ React.createElement(
    DateInput,
    {
      value: hiDateStr,
      min: loDateStr,
      max: maxDateVal,
      onChange: (dateStr) => {
        const idx = dateValueToIndex2(dateStr, labels);
        if (idx >= 0) {
          setHiDateStr(dateStr);
          onFilterChange(filter.id, [Math.min(loIdx, idx), idx]);
        }
      }
    }
  ));
}
function RangeFilter({ filter, value, onFilterChange }) {
  const [[lo, hi], setLoHi] = useState(() => value || [filter.min, filter.max]);
  const timerRef = useRef(null);
  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current);
  }, []);
  useEffect(() => {
    setLoHi(([lo2, hi2]) => [
      Math.max(Number(filter.min), Math.min(Number(lo2), Number(filter.max))),
      Math.max(Number(filter.min), Math.min(Number(hi2), Number(filter.max)))
    ]);
  }, [filter.min, filter.max]);
  function scheduleChange(newLo, newHi) {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => onFilterChange(filter.id, [newLo, newHi]), 100);
  }
  function handleLoChange(e) {
    const newLo = Number(e.target.value);
    const clampedHi = Math.max(Number(hi), newLo);
    setLoHi([newLo, clampedHi]);
    scheduleChange(newLo, clampedHi);
  }
  function handleHiChange(e) {
    const newHi = Number(e.target.value);
    const clampedLo = Math.min(Number(lo), newHi);
    setLoHi([clampedLo, newHi]);
    scheduleChange(clampedLo, newHi);
  }
  const sliderStyle = { width: "80px", accentColor: "#e91e8c", cursor: "pointer" };
  return /* @__PURE__ */ React.createElement("div", { style: { display: "flex", flexDirection: "column", gap: "3px" } }, /* @__PURE__ */ React.createElement("div", { style: { display: "flex", gap: "6px", alignItems: "center" } }, /* @__PURE__ */ React.createElement(
    "input",
    {
      type: "range",
      min: filter.min,
      max: filter.max,
      step: filter.step || 1,
      value: Number(lo),
      onChange: handleLoChange,
      style: sliderStyle
    }
  ), /* @__PURE__ */ React.createElement(
    "input",
    {
      type: "range",
      min: filter.min,
      max: filter.max,
      step: filter.step || 1,
      value: Number(hi),
      onChange: handleHiChange,
      style: sliderStyle
    }
  )), /* @__PURE__ */ React.createElement("span", { style: { fontSize: "0.72rem", color: "#e91e8c", fontWeight: 500, letterSpacing: "0.01em" } }, lo, " – ", hi));
}
function FilterBar({ filters, filterValues, onFilterChange, editMode, onRemoveFilter, getDateFilterBounds: getDateFilterBounds2, getDateFilterDisplayValue: getDateFilterDisplayValue2, dateValueToIndex: dateValueToIndex2 }) {
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      style: {
        display: "flex",
        flexWrap: "wrap",
        gap: "8px",
        alignItems: "center",
        marginBottom: "14px",
        padding: "8px 12px",
        borderRadius: "0.75rem",
        background: "rgba(128,128,128,0.04)",
        border: "1px solid rgba(128,128,128,0.15)"
      }
    },
    /* @__PURE__ */ React.createElement(
      "span",
      {
        style: {
          fontSize: "0.72rem",
          fontWeight: 600,
          letterSpacing: "0.06em",
          textTransform: "uppercase",
          color: "#888",
          marginRight: "4px",
          userSelect: "none"
        }
      },
      "Filters"
    ),
    filters.map((f) => /* @__PURE__ */ React.createElement(
      "div",
      {
        key: f.id,
        style: {
          display: "flex",
          alignItems: "center",
          gap: "6px",
          padding: "3px 10px",
          borderRadius: "1rem",
          border: "1px solid rgba(128,128,128,0.2)",
          background: "rgba(128,128,128,0.06)",
          fontSize: "0.85rem",
          transition: "border-color 150ms ease"
        }
      },
      /* @__PURE__ */ React.createElement("span", { style: { color: "#888", fontWeight: 500, fontSize: "0.8rem", whiteSpace: "nowrap" } }, f.label),
      /* @__PURE__ */ React.createElement("span", { style: { color: "rgba(128,128,128,0.35)", fontSize: "0.7rem" } }, "▸"),
      f.type === "dropdown" ? /* @__PURE__ */ React.createElement(
        "select",
        {
          value: (f.options || []).includes(filterValues[f.id]) ? filterValues[f.id] : (f.options || [])[0] ?? "",
          onChange: (e) => onFilterChange(f.id, e.target.value),
          style: {
            appearance: "none",
            WebkitAppearance: "none",
            border: "none",
            background: "transparent",
            fontSize: "0.85rem",
            color: "inherit",
            fontFamily: "inherit",
            fontWeight: 600,
            cursor: "pointer",
            outline: "none",
            paddingRight: "2px"
          }
        },
        (f.options || []).map((opt) => /* @__PURE__ */ React.createElement("option", { key: opt, value: opt }, opt))
      ) : f.indexLabels ? /* @__PURE__ */ React.createElement(
        DateRangeFilter,
        {
          filter: f,
          value: filterValues[f.id] ?? f.default,
          onFilterChange,
          getDateFilterBounds: getDateFilterBounds2,
          getDateFilterDisplayValue: getDateFilterDisplayValue2,
          dateValueToIndex: dateValueToIndex2
        }
      ) : /* @__PURE__ */ React.createElement(RangeFilter, { filter: f, value: filterValues[f.id] ?? f.default, onFilterChange }),
      editMode && /* @__PURE__ */ React.createElement(
        "button",
        {
          onClick: () => onRemoveFilter(f.id),
          style: {
            background: "none",
            border: "none",
            cursor: "pointer",
            fontSize: "0.75rem",
            padding: "0 0 0 2px",
            lineHeight: 1,
            color: "#888",
            display: "flex",
            alignItems: "center"
          }
        },
        "✕"
      )
    ))
  );
}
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
      var _a, _b, _c;
      if (cancelled || !canvasRef.current) return;
      if (chartRef.current) {
        chartRef.current.destroy();
        chartRef.current = null;
      }
      const renderOptions = {
        maintainAspectRatio: false,
        ...config.options || {},
        plugins: {
          ...((_a = config.options) == null ? void 0 : _a.plugins) || {},
          title: { ...((_c = (_b = config.options) == null ? void 0 : _b.plugins) == null ? void 0 : _c.title) || {}, display: false }
        }
      };
      chartRef.current = new window.Chart(canvasRef.current, {
        ...config,
        options: renderOptions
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
  return /* @__PURE__ */ React.createElement("div", { style: { position: "relative", width: "100%", height: "320px", maxHeight: "400px" } }, /* @__PURE__ */ React.createElement("canvas", { ref: canvasRef, style: { width: "100%", height: "100%", display: "block" } }));
}
function DragHandle({ visible }) {
  return /* @__PURE__ */ React.createElement(
    "span",
    {
      style: {
        cursor: "grab",
        fontSize: "1rem",
        lineHeight: 1,
        padding: "2px 4px",
        color: "#888",
        opacity: visible ? 1 : 0,
        transition: "opacity 150ms ease",
        userSelect: "none"
      }
    },
    "⠿"
  );
}
function RemoveButton({ onRemove }) {
  return /* @__PURE__ */ React.createElement(
    "button",
    {
      onClick: (e) => {
        e.stopPropagation();
        onRemove();
      },
      style: {
        background: "none",
        border: "none",
        cursor: "pointer",
        fontSize: "0.9rem",
        padding: "2px 6px",
        lineHeight: 1,
        color: "#666"
      }
    },
    "✕"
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
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      onMouseEnter: () => setHovered(true),
      onMouseLeave: () => setHovered(false),
      onClick: () => onOpenAddDialog(position),
      style: {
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
        flexShrink: 0
      }
    },
    hovered && /* @__PURE__ */ React.createElement("span", { style: { fontSize: "1.2rem", color: "rgba(100,100,100,0.8)", lineHeight: 1, fontWeight: 400 } }, "+")
  );
}
function ColAddZone({ position, onOpenAddDialog }) {
  const [hovered, setHovered] = useState(false);
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      onMouseEnter: () => setHovered(true),
      onMouseLeave: () => setHovered(false),
      onClick: () => onOpenAddDialog(position),
      style: {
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
        flexShrink: 0
      }
    },
    hovered && /* @__PURE__ */ React.createElement("span", { style: { fontSize: "1.2rem", color: "rgba(100,100,100,0.8)", lineHeight: 1, fontWeight: 400 } }, "+")
  );
}
function EditModeToggle({ editMode, onToggle, widgetHovered }) {
  return /* @__PURE__ */ React.createElement(
    "button",
    {
      onClick: onToggle,
      style: {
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
        alignItems: "center"
      }
    },
    editMode ? "✓" : /* @__PURE__ */ React.createElement("svg", { width: "18", height: "18", viewBox: "0 0 24 24", fill: "none", xmlns: "http://www.w3.org/2000/svg" }, /* @__PURE__ */ React.createElement("path", { fillRule: "evenodd", clipRule: "evenodd", d: "M13.2929 4.29291C15.0641 2.52167 17.9359 2.52167 19.7071 4.2929C21.4784 6.06414 21.4784 8.93588 19.7071 10.7071L18.7073 11.7069L11.6135 18.8007C10.8766 19.5376 9.92793 20.0258 8.89999 20.1971L4.16441 20.9864C3.84585 21.0395 3.52127 20.9355 3.29291 20.7071C3.06454 20.4788 2.96053 20.1542 3.01362 19.8356L3.80288 15.1C3.9742 14.0721 4.46243 13.1234 5.19932 12.3865L13.2929 4.29291ZM13 7.41422L6.61353 13.8007C6.1714 14.2428 5.87846 14.8121 5.77567 15.4288L5.21656 18.7835L8.57119 18.2244C9.18795 18.1216 9.75719 17.8286 10.1993 17.3865L16.5858 11L13 7.41422ZM18 9.5858L14.4142 6.00001L14.7071 5.70712C15.6973 4.71693 17.3027 4.71693 18.2929 5.70712C19.2831 6.69731 19.2831 8.30272 18.2929 9.29291L18 9.5858Z", fill: "currentColor" }))
  );
}
const _MONTH_ABBR = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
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
    maxDateVal: labelToDateValue(labels[labels.length - 1])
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
        if (value === "All" || value === void 0 || value === null) return true;
        return dimVal === value;
      }
      if (f.type === "range") {
        if (value === void 0 || value === null) return true;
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
    data: keepIndices.filter((i) => i < ds.data.length).map((i) => ds.data[i])
  }));
  if (cloned.data.labels) {
    cloned.data.labels = keepIndices.map((i) => labels[i]);
  }
  return cloned;
}
function deriveFilterDefinition(filter, charts) {
  var _a, _b, _c, _d, _e, _f;
  const linked = charts.filter((c) => (c.filteredBy || []).includes(filter.id));
  if (linked.length === 0) return filter;
  const existingOptSet = filter.type === "dropdown" && filter.options && filter.options.length > 0 ? new Set(filter.options.filter((o) => o !== "All").map((o) => String(o).toLowerCase())) : null;
  const vals = [];
  for (const chart of linked) {
    const labels = ((_b = (_a = chart.config) == null ? void 0 : _a.data) == null ? void 0 : _b.labels) || [];
    const data = ((_f = (_e = (_d = (_c = chart.config) == null ? void 0 : _c.data) == null ? void 0 : _d.datasets) == null ? void 0 : _e[0]) == null ? void 0 : _f.data) || [];
    const labelsRelevant = existingOptSet === null || labels.some((l) => existingOptSet.has(String(l).toLowerCase()));
    for (let i = 0; i < data.length; i++) {
      const point = data[i];
      let v;
      if (typeof point === "object" && point !== null && filter.dimension in point) {
        v = point[filter.dimension];
      } else if (labelsRelevant) {
        v = labels[i];
      }
      if (v !== void 0 && v !== null) vals.push(v);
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
    const seen = /* @__PURE__ */ new Set();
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
    if (next[f.id] === void 0) {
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
  const [rows, setRows] = useState(
    () => initialRows && initialRows.length > 0 ? initialRows : initialCharts.map((c) => ({ id: `row-${c.id}`, chartIds: [c.id] }))
  );
  const [filters, setFilters] = useState(initialFilters);
  const [filterValues, setFilterValues] = useState(() => getInitialFilterValues(initialFilters, initialCharts));
  const [editMode, setEditMode] = useState(false);
  const [selectedChartIds, setSelectedChartIds] = useState(/* @__PURE__ */ new Set());
  const [widgetHovered, setWidgetHovered] = useState(false);
  const [addDialogPosition, setAddDialogPosition] = useState(null);
  const effectiveFilters = useMemo(
    () => filters.map((f) => deriveFilterDefinition(f, charts)),
    [filters, charts]
  );
  useEffect(() => {
    setFilterValues((prev) => clampFilterValues(prev, effectiveFilters));
  }, [effectiveFilters]);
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
        body: JSON.stringify({ dashboard_id: dashboardId, charts, rows, filters })
      }).catch(() => {
      });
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
      setSelectedChartIds(/* @__PURE__ */ new Set());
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
      const removed = prev.map((row) => ({ ...row, chartIds: row.chartIds.filter((chartId) => chartId !== id) })).filter((row) => row.chartIds.length > 0);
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
            chartIds: [...row.chartIds.slice(0, insertAt), chart.id, ...row.chartIds.slice(insertAt)]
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
      filteredBy: (chart.filteredBy || []).filter((id) => id !== filterId)
    })));
  }
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      style: {
        position: "relative",
        display: "flex",
        flexDirection: "column",
        gap: "16px"
      },
      onMouseEnter: () => setWidgetHovered(true),
      onMouseLeave: () => setWidgetHovered(false)
    },
    /* @__PURE__ */ React.createElement(EditModeToggle, { editMode, widgetHovered, onToggle: handleToggleEditMode }),
    effectiveFilters.length > 0 && /* @__PURE__ */ React.createElement(
      FilterBar,
      {
        filters: effectiveFilters,
        filterValues,
        onFilterChange: handleFilterChange,
        editMode,
        onRemoveFilter: handleRemoveFilter,
        getDateFilterBounds,
        getDateFilterDisplayValue,
        dateValueToIndex
      }
    ),
    /* @__PURE__ */ React.createElement(
      ChartGrid,
      {
        charts,
        rows,
        filteredConfigs,
        editMode,
        selectedChartIds,
        onCardClick: handleCardClick,
        onRemoveCard: handleChartRemove,
        onReorder: handleRowsReorder,
        onOpenAddDialog: handleOpenAddDialog,
        ChartCard,
        AddZone,
        ColAddZone,
        DragHandle,
        RemoveButton,
        ChartCanvas,
        useFlipAnimation,
        getChartOrderKey
      }
    ),
    editMode && /* @__PURE__ */ React.createElement(
      ElementWideChat,
      {
        dashboardId,
        apiBase,
        authToken,
        selectedChartIds,
        charts,
        setCharts,
        setRows,
        filters,
        setFilters,
        setFilterValues
      }
    ),
    addDialogPosition !== null && /* @__PURE__ */ React.createElement(
      AddChartDialog,
      {
        position: addDialogPosition,
        dashboardId,
        apiBase,
        authToken,
        charts,
        filters,
        onAdd: handleAddFromDialog,
        onClose: () => setAddDialogPosition(null)
      }
    )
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
function ChartJS() {
  const charts = normalizeChartsFromProps();
  const filters = normalizeFiltersFromProps();
  const rows = normalizeRowsFromProps();
  const dashboardId = normalizeDashboardIdFromProps();
  const apiBase = normalizeApiBaseFromProps();
  const authToken = props.authToken || "";
  return /* @__PURE__ */ React.createElement(Dashboard, { charts, filters, rows, dashboardId, apiBase, authToken });
}
export {
  Dashboard,
  applyFilters,
  applyFlipAnimation,
  captureFlipPositions,
  clampFilterValues,
  dateValueToIndex,
  ChartJS as default,
  deriveFilterDefinition,
  getChartOrderKey,
  getDateFilterBounds,
  getDateFilterDisplayValue,
  getInitialFilterValues,
  labelToDateValue,
  normalizeApiBaseFromProps,
  normalizeChartsFromProps,
  normalizeDashboardIdFromProps,
  normalizeFiltersFromProps,
  useFlipAnimation
};
