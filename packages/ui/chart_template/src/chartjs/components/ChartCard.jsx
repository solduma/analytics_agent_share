import React, { useState } from "react";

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
  DragHandle,
  RemoveButton,
  ChartCanvas,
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

  return (
    <div
      ref={cardRef}
      draggable
      onDragStart={() => onDragStart(chart.id)}
      onDragOver={(e) => {
        e.preventDefault();
        onDragOver(chart.id);
      }}
      onDrop={(e) => {
        e.preventDefault();
        onDrop(chart.id);
      }}
      onDragEnd={() => onDragEnd()}
      onClick={editMode ? () => onCardClick(chart.id) : undefined}
      onMouseEnter={() => setCardHovered(true)}
      onMouseLeave={() => setCardHovered(false)}
      style={{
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
        willChange: "transform",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "4px" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "4px" }}>
          <DragHandle visible={cardHovered} />
          {chart.title && <h3 style={{ margin: 0, fontSize: "1rem", fontWeight: 600 }}>{chart.title}</h3>}
        </div>
        {editMode && <RemoveButton onRemove={() => onRemove(chart.id)} />}
      </div>
      <ChartCanvas config={filteredConfig} />
    </div>
  );
}

export default ChartCard;
