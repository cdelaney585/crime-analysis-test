import { localDailyTrend } from "./local-daily-trend.js";
import { captureAnalysisResult } from "./analysis-report.js";

export function initializeLocalDailyTrend({ getSnapshot, startInput, endInput, runButton, status, results }) {
  let report = null;
  const invalidate = () => {
    report = null;
    results.replaceChildren();
    status.textContent = "Run a daily trend for the applied working set.";
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const input of [startInput, endInput]) {
    for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
      input.addEventListener(event, invalidate);
    }
  }
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      const start = startInput.value;
      const end = endInput.value;
      const trend = localDailyTrend(snapshot, start, end);
      const summary = document.createElement("p");
      summary.className = "help-text";
      const slope = trend.slope_incidents_per_day_per_day;
      summary.textContent = `Source: ${snapshot.sourceLabel || "Applied working set"}. ` +
        `Mapped date field: ${snapshot.mapping.incidentDate}. ` +
        `${trend.summary.in_range} in range, ${trend.summary.outside_range} outside, ` +
        `${trend.summary.missing_timestamps} missing and ${trend.summary.invalid_timestamps} invalid timestamps. ` +
        `OLS slope: ${slope === null ? "not available for one day" : slope.toLocaleString(undefined, { maximumSignificantDigits: 6 })} incidents per day per day.`;
      const caveat = document.createElement("p");
      caveat.className = "help-text";
      caveat.textContent = trend.interpretation;
      const table = document.createElement("table");
      table.className = "concentration-results-table";
      const caption = document.createElement("caption");
      caption.textContent = "Daily applied incident counts (UTC, including zero-count days)";
      table.append(caption);
      const header = table.createTHead().insertRow();
      for (const label of ["UTC day", "Incidents"]) {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = label;
        header.append(cell);
      }
      const body = table.createTBody();
      for (const bin of trend.bins) {
        const row = body.insertRow();
        const day = document.createElement("th");
        day.scope = "row";
        day.textContent = bin.date;
        row.append(day);
        row.insertCell().textContent = String(bin.count);
      }
      results.replaceChildren(summary, caveat, table);
      report = {
        revision: snapshot.revision, field: "incident_date",
        sourceLabel: snapshot.sourceLabel || "Applied working set",
        start, end, createdAt: new Date().toISOString(), content: captureAnalysisResult(results)
      };
      status.textContent = "Local daily trend completed for the applied working set.";
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Local daily trend failed: ${error.message}`;
    }
  });
  invalidate();
  return {
    getReport() {
      const snapshot = getSnapshot();
      return report && snapshot?.status === "ready" && !snapshot.incomplete &&
        snapshot.revision === report.revision && startInput.value === report.start &&
        endInput.value === report.end ? report : null;
    }
  };
}
