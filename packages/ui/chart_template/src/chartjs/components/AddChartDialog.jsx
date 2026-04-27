import React, { useEffect, useRef, useState } from "react";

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
          force_action: "add",
        }),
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

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 1000,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "rgba(0,0,0,0.45)",
        backdropFilter: "blur(4px)",
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        style={{
          background: "rgba(30,30,40,0.95)",
          border: "1px solid rgba(255,255,255,0.14)",
          borderRadius: "16px",
          boxShadow: "0 24px 64px rgba(0,0,0,0.5)",
          padding: "24px",
          width: "min(480px, 90vw)",
          display: "flex",
          flexDirection: "column",
          gap: "14px",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <span style={{ fontWeight: 600, fontSize: "1rem", color: "rgba(255,255,255,0.85)" }}>Add a new chart</span>
          <button
            onClick={onClose}
            style={{ background: "none", border: "none", cursor: "pointer", fontSize: "1.1rem", color: "#888", padding: "2px 6px" }}
          >
            ✕
          </button>
        </div>
        <span style={{ fontSize: "0.8rem", color: "rgba(255,255,255,0.4)", marginTop: "-6px" }}>
          A new chart canvas will be added to the dashboard.
        </span>
        <input
          ref={inputRef}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="e.g. bar chart of monthly revenue"
          disabled={loading}
          style={{
            background: "rgba(255,255,255,0.06)",
            border: "1px solid rgba(255,255,255,0.18)",
            borderRadius: "10px",
            padding: "10px 14px",
            fontSize: "0.9rem",
            color: "inherit",
            fontFamily: "inherit",
            outline: "none",
            width: "100%",
            boxSizing: "border-box",
          }}
        />
        {error && <div style={{ fontSize: "0.8rem", color: "#e53935" }}>{error}</div>}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: "8px" }}>
          <button
            onClick={onClose}
            style={{
              background: "rgba(255,255,255,0.06)",
              border: "1px solid rgba(255,255,255,0.14)",
              borderRadius: "8px",
              padding: "8px 16px",
              cursor: "pointer",
              fontSize: "0.85rem",
              color: "inherit",
            }}
          >
            Cancel
          </button>
          <button
            onClick={handleSubmit}
            disabled={!instruction.trim() || loading}
            style={{
              background: instruction.trim() && !loading ? "#e91e8c" : "rgba(128,128,128,0.2)",
              border: "none",
              borderRadius: "8px",
              padding: "8px 20px",
              cursor: instruction.trim() && !loading ? "pointer" : "default",
              fontSize: "0.85rem",
              color: "white",
              fontWeight: 600,
              transition: "background 150ms ease",
            }}
          >
            {loading ? "Adding…" : "Add"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default AddChartDialog;
