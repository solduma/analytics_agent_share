import React, { useEffect, useRef, useState } from "react";

function RangeFilter({ filter, value, onFilterChange }) {
  const [[lo, hi], setLoHi] = useState(() => value || [filter.min, filter.max]);
  const timerRef = useRef(null);

  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current);
  }, []);

  useEffect(() => {
    setLoHi(([lo, hi]) => [
      Math.max(Number(filter.min), Math.min(Number(lo), Number(filter.max))),
      Math.max(Number(filter.min), Math.min(Number(hi), Number(filter.max))),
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

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "3px" }}>
      <div style={{ display: "flex", gap: "6px", alignItems: "center" }}>
        <input
          type="range"
          min={filter.min}
          max={filter.max}
          step={filter.step || 1}
          value={Number(lo)}
          onChange={handleLoChange}
          style={sliderStyle}
        />
        <input
          type="range"
          min={filter.min}
          max={filter.max}
          step={filter.step || 1}
          value={Number(hi)}
          onChange={handleHiChange}
          style={sliderStyle}
        />
      </div>
      <span style={{ fontSize: "0.72rem", color: "#e91e8c", fontWeight: 500, letterSpacing: "0.01em" }}>{lo} – {hi}</span>
    </div>
  );
}

export default RangeFilter;
