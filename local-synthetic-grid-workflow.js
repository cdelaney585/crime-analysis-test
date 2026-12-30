import { projectSyntheticCoordinates } from "./synthetic-projection.js";
import { localSyntheticGrid } from "./local-synthetic-grid.js";

const MAX_RECORDS = 10000;
const MAX_DISPLAYED_CELLS = 200;

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]")
    .slice(0, 500);
}

function readCellSize(value) {
  if (typeof value !== "string" ||
      !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(value.trim())) {
    throw new Error("Enter an explicit cell size from 10 to 10,000 meters.");
  }
  const size = Number(value);
  if (!Number.isFinite(size) || size < 10 || size > 10000) {
    throw new Error("Cell size must be from 10 to 10,000 meters.");
  }
  return size;
}

function validateSnapshot(snapshot) {
  if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete !== false) {
    throw new Error("No complete applied working set is ready.");
  }
  if (snapshot.source !== "synthetic") {
    throw new Error("This workflow accepts only a caller-declared synthetic dataset; portal sources are not accepted.");
  }
  if (!Number.isFinite(snapshot.revision)) {
    throw new Error("The applied synthetic working set has no valid revision.");
  }
  if (!Array.isArray(snapshot.records)) {
    throw new Error("The applied synthetic working set has no complete record array.");
  }
  if (snapshot.records.length > MAX_RECORDS) {
    throw new Error("The complete applied snapshot exceeds the 10,000-record projection limit.");
  }
}

function addNote(container, text) {
  const note = document.createElement("p");
  note.className = "help-text";
  note.textContent = text;
  container.append(note);
}

function renderGrid(results, snapshot, cellSize, grid) {
  const ranked = grid.cells.slice().sort((a, b) =>
    b.count - a.count ||
    a.column_index - b.column_index ||
    a.row_index - b.row_index);
  const displayed = ranked.slice(0, MAX_DISPLAYED_CELLS);
  const omitted = ranked.length - displayed.length;

  const summary = document.createElement("p");
  summary.className = "help-text";
  summary.textContent = `Source: ${snapshot.sourceLabel || "Caller-declared synthetic dataset"}. ` +
    `${grid.total_points.toLocaleString()} applied records projected; ${grid.cell_count.toLocaleString()} cells; ` +
    `${cellSize.toLocaleString()}-meter cell size.`;

  const caveats = document.createElement("div");
  addNote(caveats,
    "All applied records were projected using EPSG:32616 (WGS 84 / UTM zone 16N). UTM is a local projected coordinate system; scale and area distortion vary with distance from its central meridian and across the zone.");
  addNote(caveats,
    "Cell membership uses exact decimal arithmetic on the serialized projected-coordinate decimals and the cell-size decimal. Displayed bounds and other numeric output are rounded JavaScript numbers.");
  addNote(caveats,
    "Synthetic status is caller-declared and is not independently verified. Counts do not establish coverage, rates, hot spots, or inferential conclusions, and are not equivalent to results from any vendor.");
  addNote(caveats, "Scroll horizontally to view all grid columns.");

  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `Cells ranked by count: ${displayed.length} shown of ${ranked.length}; ${omitted} omitted.`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Column index", "Row index", "Count", "Min X (m)", "Min Y (m)", "Max X (m)", "Max Y (m)"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const cell of displayed) {
    const row = body.insertRow();
    const column = document.createElement("th");
    column.scope = "row";
    column.textContent = String(cell.column_index);
    row.append(column);
    for (const value of [
      cell.row_index, cell.count, cell.bounds.min_x_m, cell.bounds.min_y_m,
      cell.bounds.max_x_m, cell.bounds.max_y_m
    ]) {
      row.insertCell().textContent = String(value);
    }
  }

  const notes = [
    `Ranked by count descending, then column and row index ascending. ${displayed.length} of ${ranked.length} cells are displayed; ${omitted} are omitted.`
  ];
  if (omitted > 0) {
    const cutoffCount = displayed[displayed.length - 1].count;
    const cutoffCells = ranked.filter((cell) => cell.count === cutoffCount);
    const displayedAtCutoff = displayed.filter((cell) => cell.count === cutoffCount).length;
    if (cutoffCells.length > 1) {
      notes.push(
        `${cutoffCells.length} cells tie at the cutoff count of ${cutoffCount}; ${displayedAtCutoff} are shown and ${cutoffCells.length - displayedAtCutoff} are omitted using the coordinate tie-break above.`
      );
    } else {
      notes.push(
        `There is no tie at the cutoff count of ${cutoffCount}; its cell is shown. The other ${omitted} omitted cells rank below the cutoff.`
      );
    }
  }
  notes.push(
    "EPSG:32616 is WGS 84 / UTM zone 16N. Projected-meter coordinates can have scale and area distortion, particularly farther from the zone's central meridian."
  );
  notes.push(
    "Cell membership is exact on the serialized projected-coordinate decimal values; displayed numeric bounds are rounded JavaScript numbers."
  );
  notes.push(
    "Synthetic status is caller-declared, not independently verified. This output does not establish coverage, rates, hot spots, or inference and is not equivalent to vendor output."
  );

  const reportNotes = document.createElement("div");
  for (const note of notes) addNote(reportNotes, note);
  results.tabIndex = 0;
  results.replaceChildren(summary, caveats, table, reportNotes);
  return {
    columns: ["Column index", "Row index", "Count", "Min X (m)", "Min Y (m)", "Max X (m)", "Max Y (m)"],
    rows: displayed.map((cell) => [
      String(cell.column_index), String(cell.row_index), String(cell.count),
      String(cell.bounds.min_x_m), String(cell.bounds.min_y_m),
      String(cell.bounds.max_x_m), String(cell.bounds.max_y_m)
    ]),
    notes,
    caption: caption.textContent
  };
}

export function initializeLocalSyntheticGridWorkflow({
  getSnapshot, loadProjection, sizeInput, runButton, status, results
}) {
  if (!sizeInput || !runButton || !status || !results) {
    if (runButton) runButton.disabled = true;
    if (results) results.replaceChildren();
    if (status) {
      status.textContent = "Local synthetic grid is unavailable because required controls are missing. Refresh the app.";
    }
    return { getReport: () => null };
  }

  results.setAttribute("role", "region");
  results.setAttribute("aria-label", "Synthetic grid results; scroll horizontally to view all columns");
  let report = null;
  let generation = 0;

  const invalidate = (message = "Set a cell size, then run the synthetic grid for the applied working set.") => {
    generation++;
    report = null;
    results.removeAttribute("tabindex");
    results.replaceChildren();
    status.textContent = message;
  };

  document.addEventListener("working-set-changed", () => invalidate());
  for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
    sizeInput.addEventListener(event, () => invalidate());
  }

  runButton.addEventListener("click", async () => {
    const request = ++generation;
    report = null;
    results.removeAttribute("tabindex");
    results.replaceChildren();
    status.textContent = "Projecting the complete applied synthetic snapshot and counting grid cells…";
    try {
      const snapshot = getSnapshot();
      validateSnapshot(snapshot);
      const rawCellSize = sizeInput.value;
      const cellSize = readCellSize(rawCellSize);
      const records = snapshot.records.map((record) => ({ ...record }));
      const isCurrent = () => {
        if (request !== generation) return false;
        if (sizeInput.value !== rawCellSize) {
          invalidate();
          return false;
        }
        const latest = getSnapshot();
        if (!latest || latest.status !== "ready" || latest.incomplete !== false ||
            latest.source !== "synthetic" || latest.revision !== snapshot.revision) {
          invalidate("The applied synthetic snapshot changed during projection; run the grid again.");
          return false;
        }
        return true;
      };

      const coordinates = await projectSyntheticCoordinates(records, loadProjection);
      if (!isCurrent()) return;
      if (!Array.isArray(coordinates) || coordinates.length !== records.length) {
        throw new Error("Projection did not return one coordinate for every applied record.");
      }
      const points = coordinates.map((coordinate, index) => {
        if (!coordinate || !Number.isFinite(coordinate.x) || !Number.isFinite(coordinate.y)) {
          throw new Error(`Projection returned invalid meter coordinates for applied record ${index + 1}.`);
        }
        return { x_m: coordinate.x, y_m: coordinate.y };
      });
      const grid = localSyntheticGrid(JSON.stringify(points), {
        synthetic: true, cellSizeM: cellSize, originXM: 0, originYM: 0
      });
      if (!isCurrent()) return;

      const content = renderGrid(results, snapshot, cellSize, grid);
      report = {
        source: snapshot.source,
        sourceLabel: snapshot.sourceLabel || "Caller-declared synthetic dataset",
        revision: snapshot.revision,
        createdAt: new Date().toISOString(),
        field: "grid",
        cellSizeInput: rawCellSize,
        content
      };
      status.textContent = "Local synthetic grid completed for the complete applied snapshot.";
    } catch (error) {
      if (request !== generation) return;
      report = null;
      results.removeAttribute("tabindex");
      results.replaceChildren();
      status.textContent = `Local synthetic grid failed: ${safeError(error)}`;
    }
  });

  invalidate();
  runButton.disabled = false;
  return {
    getReport() {
      if (!report) return null;
      if (sizeInput.value !== report.cellSizeInput) {
        invalidate();
        return null;
      }
      try {
        const snapshot = getSnapshot();
        if (snapshot && snapshot.status === "ready" && snapshot.incomplete === false &&
            snapshot.source === report.source && snapshot.revision === report.revision) {
          return report;
        }
        invalidate();
        return null;
      } catch {
        invalidate("Local synthetic grid report is unavailable because the applied snapshot could not be checked.");
        return null;
      }
    }
  };
}
