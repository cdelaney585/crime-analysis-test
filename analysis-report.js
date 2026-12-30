export function captureAnalysisResult(container) {
  const table = container.querySelector("table");
  if (!table?.caption || !table.tHead?.rows[0] || !table.tBodies[0]) {
    throw new Error("The analysis result is not available for reporting.");
  }
  return {
    notes: Array.from(container.children)
      .filter((element) => element.tagName === "P")
      .map((element) => element.textContent),
    caption: table.caption.textContent,
    columns: Array.from(table.tHead.rows[0].cells, (cell) => cell.textContent),
    rows: Array.from(table.tBodies[0].rows, (row) =>
      Array.from(row.cells, (cell) => cell.textContent))
  };
}
