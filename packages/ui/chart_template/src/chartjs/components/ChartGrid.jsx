import React, { useMemo, useRef, useState } from "react";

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
  ChartCard,
  AddZone,
  ColAddZone,
  DragHandle,
  RemoveButton,
  ChartCanvas,
  useFlipAnimation,
  getChartOrderKey,
}) {
  const draggedIdRef = useRef(null);
  const [draggedId, setDraggedId] = useState(null);
  const [dropTargetId, setDropTargetId] = useState(null);
  const cardRefs = useRef({});
  const chartOrderKey = getChartOrderKey(rows);
  const { capturePositions } = useFlipAnimation(cardRefs, chartOrderKey);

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
          if (rows[r].chartIds[c] === sourceId) { sourceRow = r; sourceCol = c; }
          if (rows[r].chartIds[c] === targetId) { targetRow = r; targetCol = c; }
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
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 0 }}>
        <AddZone position={{ type: "new-row", rowIndex: 0 }} onOpenAddDialog={onOpenAddDialog} />
      </div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 0 }}>
      <AddZone position={{ type: "new-row", rowIndex: 0 }} onOpenAddDialog={onOpenAddDialog} />
      {rows.map((row, rowIdx) => (
        <div key={row.id} style={{ display: "flex", flexDirection: "column", gap: 0 }}>
          <div style={{ display: "flex", alignItems: "stretch", gap: 0 }}>
            {row.chartIds.map((chartId, colIdx) => {
              const chart = chartMap[chartId];
              if (!chart) return null;
              return (
                <>
                  <ColAddZone
                    key={`col-add-${row.id}-${colIdx}`}
                    position={{ type: "in-row", rowId: row.id, colIndex: colIdx }}
                    onOpenAddDialog={onOpenAddDialog}
                  />
                  <div key={chartId} style={{ flex: 1, minWidth: 0 }}>
                    <ChartCard
                      chart={chart}
                      filteredConfig={filteredConfigs[chartId]}
                      editMode={editMode}
                      isSelected={selectedChartIds.has(chartId)}
                      isDragging={draggedId === chartId}
                      isDropTarget={dropTargetId === chartId}
                      onCardClick={onCardClick}
                      onRemove={onRemoveCard}
                      onDragStart={handleDragStart}
                      onDragOver={handleDragOver}
                      onDrop={handleDrop}
                      onDragEnd={handleDragEnd}
                      cardRef={(el) => {
                        cardRefs.current[chartId] = el;
                      }}
                      DragHandle={DragHandle}
                      RemoveButton={RemoveButton}
                      ChartCanvas={ChartCanvas}
                    />
                  </div>
                </>
              );
            })}
            <ColAddZone
              position={{ type: "in-row", rowId: row.id, colIndex: row.chartIds.length }}
              onOpenAddDialog={onOpenAddDialog}
            />
          </div>
          <AddZone position={{ type: "new-row", rowIndex: rowIdx + 1 }} onOpenAddDialog={onOpenAddDialog} />
        </div>
      ))}
    </div>
  );
}

export default ChartGrid;
