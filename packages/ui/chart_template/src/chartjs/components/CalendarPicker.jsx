import React, { useEffect, useRef, useState } from "react";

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
  "December",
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
  const init = _parseDate(value) || _parseDate(min) || { y: new Date().getFullYear(), m: new Date().getMonth(), d: 1 };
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
  const today = new Date();

  const navBtn = {
    background: "rgba(255,255,255,0.08)",
    border: "1px solid rgba(255,255,255,0.18)",
    borderRadius: "6px",
    color: "rgba(255,255,255,0.9)",
    cursor: "pointer",
    fontSize: "1rem",
    fontWeight: 700,
    lineHeight: 1,
    padding: "5px 11px",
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
    padding: "4px 6px",
  };

  return (
    <div
      ref={ref}
      style={{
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
        WebkitBackdropFilter: "blur(16px)",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: "6px", marginBottom: "10px" }}>
        <button onClick={prevMonth} style={navBtn}>‹</button>
        <select value={vm} onChange={(e) => setVm(Number(e.target.value))} style={{ ...ctrlSelect, flex: 1 }}>
          {_MONTH_NAMES.map((n, i) => <option key={i} value={i}>{n}</option>)}
        </select>
        <select value={vy} onChange={(e) => setVy(Number(e.target.value))} style={ctrlSelect}>
          {years.map((y) => <option key={y} value={y}>{y}</option>)}
        </select>
        <button onClick={nextMonth} style={navBtn}>›</button>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(7,1fr)", gap: "2px", marginBottom: "4px" }}>
        {_DOW.map((d) => (
          <div
            key={d}
            style={{
              textAlign: "center",
              fontSize: "0.68rem",
              fontWeight: 600,
              color: "rgba(255,255,255,0.35)",
              padding: "2px 0",
            }}
          >
            {d}
          </div>
        ))}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(7,1fr)", gap: "2px" }}>
        {cells.map((d, i) => {
          if (!d) return <div key={i} />;
          const ds = _toDateStr(vy, vm, d);
          const disabled = (min && ds < min) || (max && ds > max);
          const selected = ds === value;
          const isToday = vy === today.getFullYear() && vm === today.getMonth() && d === today.getDate();
          return (
            <div
              key={i}
              onClick={() => !disabled && (onSelect(ds), onClose())}
              style={{
                textAlign: "center",
                borderRadius: "6px",
                padding: "5px 0",
                fontSize: "0.82rem",
                fontWeight: selected ? 700 : 400,
                cursor: disabled ? "default" : "pointer",
                background: selected ? "#e91e8c" : isToday ? "rgba(233,30,140,0.18)" : "transparent",
                color: disabled ? "rgba(255,255,255,0.2)" : selected ? "#fff" : "rgba(255,255,255,0.85)",
                outline: isToday && !selected ? "1px solid rgba(233,30,140,0.5)" : "none",
                transition: "background 100ms ease",
              }}
            >
              {d}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default CalendarPicker;
