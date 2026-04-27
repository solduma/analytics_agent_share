import React, { useRef, useState } from "react";

function ReanalysisNotice() {
  return (
    <div style={{ fontSize: "0.85rem", color: "#666", marginTop: "4px" }}>
      Re-analysis triggered — fetching updated data…
    </div>
  );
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
          filters,
        }),
      });
      if (!resp.ok) throw new Error(`${resp.status}`);
      const data = await resp.json();
      if (data.action === "edit") {
        setCharts((prev) =>
          prev.map((c) => {
            const updated = data.results.find((r) => r.id === c.id);
            return updated ? { ...c, config: updated.config, title: updated.title } : c;
          })
        );
        setInstruction("");
      }
      if (data.action === "add") {
        setCharts((prev) => [
          ...prev,
          { id: data.id, title: data.title, config: data.config, filteredBy: data.filteredBy || [] },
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
              if (next[f.id] === undefined) next[f.id] = f.default;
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
              if (next[f.id] === undefined) next[f.id] = f.default;
            }
            return next;
          });
          setCharts((prev) =>
            prev.map((c) => {
              const toLink = newFilters
                .filter((f) => {
                  const ids = f.chartIds && f.chartIds.length > 0 ? f.chartIds : fallbackChartIds;
                  return ids.includes(c.id);
                })
                .map((f) => f.id);
              if (toLink.length === 0) return c;
              return { ...c, filteredBy: [...new Set([...(c.filteredBy || []), ...toLink])] };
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

  return (
    <div style={{ marginTop: "16px" }}>
      {reanalysisTriggered && <ReanalysisNotice />}
      {chatError && (
        <div style={{ fontSize: "0.8rem", color: "#e53935", marginBottom: "6px", padding: "0 4px" }}>{chatError}</div>
      )}
      <div
        style={{
          display: "flex",
          alignItems: "flex-end",
          gap: "8px",
          border: "1px solid rgba(128,128,128,0.25)",
          borderRadius: "1rem",
          padding: "8px 8px 8px 16px",
          background: "rgba(128,128,128,0.06)",
          boxShadow: "0 1px 4px rgba(0,0,0,0.06)",
        }}
      >
        <textarea
          ref={textareaRef}
          value={instruction}
          onChange={(e) => {
            setInstruction(e.target.value);
            autoResize();
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSend();
            }
          }}
          placeholder="Edit selected charts or add a new one…"
          rows={1}
          disabled={chatLoading}
          style={{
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
            overflowY: "auto",
          }}
        />
        <button
          onClick={handleSend}
          disabled={!canSend}
          style={{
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
            transition: "background 150ms ease",
          }}
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
            <path d="M12 20V4M12 4L6 10M12 4L18 10" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
    </div>
  );
}

export default ElementWideChat;
