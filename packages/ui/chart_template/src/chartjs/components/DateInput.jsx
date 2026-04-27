import React, { useRef, useState } from "react";
import CalendarPicker from "./CalendarPicker.jsx";

function DateInput({ value, min, max, onChange }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);

  return (
    <div ref={wrapRef} style={{ position: "relative", display: "inline-block" }}>
      <span
        onClick={() => setOpen((o) => !o)}
        style={{
          fontSize: "0.85rem",
          fontFamily: "inherit",
          fontWeight: 600,
          color: "inherit",
          userSelect: "none",
          whiteSpace: "nowrap",
          cursor: "pointer",
          display: "inline-block",
        }}
      >
        {value || "—"}
      </span>
      {open && (
        <CalendarPicker value={value} min={min} max={max} onSelect={onChange} onClose={() => setOpen(false)} />
      )}
    </div>
  );
}

export default DateInput;
