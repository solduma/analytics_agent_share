import React from "react";
import DateRangeFilter from "./DateRangeFilter.jsx";
import RangeFilter from "./RangeFilter.jsx";

function FilterBar({ filters, filterValues, onFilterChange, editMode, onRemoveFilter, getDateFilterBounds, getDateFilterDisplayValue, dateValueToIndex }) {
  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: "8px",
        alignItems: "center",
        marginBottom: "14px",
        padding: "8px 12px",
        borderRadius: "0.75rem",
        background: "rgba(128,128,128,0.04)",
        border: "1px solid rgba(128,128,128,0.15)",
      }}
    >
      <span
        style={{
          fontSize: "0.72rem",
          fontWeight: 600,
          letterSpacing: "0.06em",
          textTransform: "uppercase",
          color: "#888",
          marginRight: "4px",
          userSelect: "none",
        }}
      >
        Filters
      </span>
      {filters.map((f) => (
        <div
          key={f.id}
          style={{
            display: "flex",
            alignItems: "center",
            gap: "6px",
            padding: "3px 10px",
            borderRadius: "1rem",
            border: "1px solid rgba(128,128,128,0.2)",
            background: "rgba(128,128,128,0.06)",
            fontSize: "0.85rem",
            transition: "border-color 150ms ease",
          }}
        >
          <span style={{ color: "#888", fontWeight: 500, fontSize: "0.8rem", whiteSpace: "nowrap" }}>{f.label}</span>
          <span style={{ color: "rgba(128,128,128,0.35)", fontSize: "0.7rem" }}>▸</span>
          {f.type === "dropdown" ? (
            <select
              value={(f.options || []).includes(filterValues[f.id]) ? filterValues[f.id] : (f.options || [])[0] ?? ""}
              onChange={(e) => onFilterChange(f.id, e.target.value)}
              style={{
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
                paddingRight: "2px",
              }}
            >
              {(f.options || []).map((opt) => (
                <option key={opt} value={opt}>{opt}</option>
              ))}
            </select>
          ) : f.indexLabels ? (
            <DateRangeFilter
              filter={f}
              value={filterValues[f.id] ?? f.default}
              onFilterChange={onFilterChange}
              getDateFilterBounds={getDateFilterBounds}
              getDateFilterDisplayValue={getDateFilterDisplayValue}
              dateValueToIndex={dateValueToIndex}
            />
          ) : (
            <RangeFilter filter={f} value={filterValues[f.id] ?? f.default} onFilterChange={onFilterChange} />
          )}
          {editMode && (
            <button
              onClick={() => onRemoveFilter(f.id)}
              style={{
                background: "none",
                border: "none",
                cursor: "pointer",
                fontSize: "0.75rem",
                padding: "0 0 0 2px",
                lineHeight: 1,
                color: "#888",
                display: "flex",
                alignItems: "center",
              }}
            >
              ✕
            </button>
          )}
        </div>
      ))}
    </div>
  );
}

export default FilterBar;
