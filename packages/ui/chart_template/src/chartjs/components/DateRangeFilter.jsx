import React, { useEffect, useState } from "react";
import DateInput from "./DateInput.jsx";

function DateRangeFilter({ filter, value, onFilterChange, getDateFilterBounds, getDateFilterDisplayValue, dateValueToIndex }) {
  const labels = filter.indexLabels;
  const loIdx = Math.round(Number(value?.[0] ?? filter.min));
  const hiIdx = Math.round(Number(value?.[1] ?? filter.max));

  const { minDateVal, maxDateVal } = getDateFilterBounds(labels);

  const [loDateStr, setLoDateStr] = useState(() => getDateFilterDisplayValue(labels, loIdx, 0));
  const [hiDateStr, setHiDateStr] = useState(() => getDateFilterDisplayValue(labels, hiIdx, labels.length - 1));

  useEffect(() => {
    setLoDateStr(getDateFilterDisplayValue(labels, loIdx, 0));
  }, [loIdx, labels, getDateFilterDisplayValue]);
  useEffect(() => {
    setHiDateStr(getDateFilterDisplayValue(labels, hiIdx, labels.length - 1));
  }, [hiIdx, labels, getDateFilterDisplayValue]);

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
      outline: "none",
    };
    return (
      <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
        <select
          value={loIdx}
          onChange={(e) => {
            const n = Number(e.target.value);
            onFilterChange(filter.id, [n, Math.max(hiIdx, n)]);
          }}
          style={selectStyle}
        >
          {labels.map((l, i) => <option key={i} value={i} disabled={i > hiIdx}>{l}</option>)}
        </select>
        <span style={{ color: "rgba(128,128,128,0.5)", fontSize: "0.75rem" }}>→</span>
        <select
          value={hiIdx}
          onChange={(e) => {
            const n = Number(e.target.value);
            onFilterChange(filter.id, [Math.min(loIdx, n), n]);
          }}
          style={selectStyle}
        >
          {labels.map((l, i) => <option key={i} value={i} disabled={i < loIdx}>{l}</option>)}
        </select>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
      <DateInput
        value={loDateStr}
        min={minDateVal}
        max={hiDateStr}
        onChange={(dateStr) => {
          const idx = dateValueToIndex(dateStr, labels);
          if (idx >= 0) {
            setLoDateStr(dateStr);
            onFilterChange(filter.id, [idx, Math.max(hiIdx, idx)]);
          }
        }}
      />
      <span style={{ color: "rgba(128,128,128,0.5)", fontSize: "0.75rem" }}>→</span>
      <DateInput
        value={hiDateStr}
        min={loDateStr}
        max={maxDateVal}
        onChange={(dateStr) => {
          const idx = dateValueToIndex(dateStr, labels);
          if (idx >= 0) {
            setHiDateStr(dateStr);
            onFilterChange(filter.id, [Math.min(loIdx, idx), idx]);
          }
        }}
      />
    </div>
  );
}

export default DateRangeFilter;
