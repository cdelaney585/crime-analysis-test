import { localTemporalIntervals, localTemporalProfile } from "./temporal-profile.js";
import { renderGrid, renderTimeline } from "./temporal-workflow.js";

const MAX_PERIODS_SHOWN = 366;

export function initializeLocalTemporalWorkflow({ getSnapshot, offsetInput, intervalInput, runButton, status, summary, grid, timeline }) {
  let report = null;
  const invalidate = () => {
    report = null;
    summary.textContent = "";
    grid.replaceChildren();
    timeline.replaceChildren();
    status.textContent = "Run a local temporal profile for the applied working set.";
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
    offsetInput.addEventListener(event, invalidate);
  }
  for (const event of ["change", "calciteSelectChange"]) intervalInput.addEventListener(event, invalidate);
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      if (snapshot?.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (!snapshot.mapping?.incidentDate) {
        throw new Error("Incident date has no mapped field. Choose a compatible field in Data source.");
      }
      const offsetText = String(offsetInput.value ?? "").trim();
      if (!/^-?\d+$/.test(offsetText)) throw new Error("Enter a whole-number UTC offset in minutes.");
      const profile = localTemporalProfile(snapshot.records, Number(offsetText));
      const interval = intervalInput.value;
      const periods = localTemporalIntervals(profile, interval);
      renderGrid(grid, profile);
      renderTimeline(timeline, { daily_counts: periods.bins }, MAX_PERIODS_SHOWN, periods.label);
      summary.textContent = `${profile.summary.valid_records.toLocaleString()} valid; ` +
        `${profile.summary.missing_timestamps.toLocaleString()} missing and ` +
        `${profile.summary.invalid_records.toLocaleString()} invalid. ` +
        `Fixed UTC offset: ${profile.timezone_offset_minutes} minutes; daylight-saving changes are not applied. ` +
        `Source: ${snapshot.sourceLabel || "Applied working set"}. Mapped date field: ${snapshot.mapping.incidentDate}.`;
      report = {
        revision: snapshot.revision,
        sourceLabel: snapshot.sourceLabel || "Applied working set",
        mappedField: snapshot.mapping.incidentDate,
        createdAt: new Date().toISOString(),
        interval,
        periods,
        profile
      };
      status.textContent = "Local temporal profile completed for the applied working set.";
    } catch (error) {
      summary.textContent = "";
      grid.replaceChildren();
      timeline.replaceChildren();
      status.textContent = `Local temporal profile failed: ${error.message}`;
    }
  });
  invalidate();
  return {
    getReport() {
      const current = getSnapshot();
      const offsetText = String(offsetInput.value ?? "").trim();
      return report && current?.status === "ready" && !current.incomplete &&
        current.revision === report.revision && /^-?\d+$/.test(offsetText) &&
        Number(offsetText) === report.profile.timezone_offset_minutes &&
        intervalInput.value === report.interval ? report : null;
    }
  };
}
