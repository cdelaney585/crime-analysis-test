import { runWebTool, validateWebToolUrl } from "./web-tool.js";
import { parseTemporalProfile, reconcileTemporalProfile, temporalParameters } from "./temporal-profile.js";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

function renderGrid(container, profile) {
  const table = document.createElement("table");
  table.className = "temporal-grid";
  const caption = document.createElement("caption");
  caption.textContent = "Incident counts by weekday and hour, using a fixed UTC offset";
  table.append(caption);
  const header = table.createTHead().insertRow();
  const corner = document.createElement("th");
  corner.scope = "col";
  corner.textContent = "Weekday";
  header.append(corner);
  for (let hour = 0; hour < 24; hour++) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = String(hour).padStart(2, "0");
    header.append(th);
  }
  const body = table.createTBody();
  DAYS.forEach((day, dayIndex) => {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = day;
    row.append(heading);
    for (let hour = 0; hour < 24; hour++) {
      row.insertCell().textContent = String(profile.counts[dayIndex * 24 + hour].count);
    }
  });
  container.replaceChildren(table);
}

function renderTimeline(container, profile) {
  if (!profile.daily_counts.length) {
    container.textContent = "No valid timestamps in the applied working set.";
    return;
  }
  const table = document.createElement("table");
  table.className = "temporal-grid";
  const caption = document.createElement("caption");
  caption.textContent = "Incidents by date, using the fixed UTC offset; dates without incidents are omitted";
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Date", "Incidents"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const bin of profile.daily_counts) {
    const row = body.insertRow();
    const date = document.createElement("th");
    date.scope = "row";
    date.textContent = bin.date;
    row.append(date);
    row.insertCell().textContent = String(bin.count);
  }
  container.replaceChildren(table);
}

export function initializeTemporalWorkflow({
  getSnapshot, isSignedIn, loadGeoprocessor, toolUrl, trustedOrigins,
  runButton, cancelButton, offsetInput, status, summary, grid, timeline
}) {
  let activeRun = null;
  let reportResult = null;
  let configurationError = "";
  try {
    validateWebToolUrl(toolUrl, trustedOrigins);
  } catch (error) {
    configurationError = typeof toolUrl === "string" && toolUrl.trim()
      ? `Temporal web tool configuration is invalid: ${error.message}`
      : "Configure the temporal Notebook web tool before running this analysis.";
  }
  const configured = !configurationError;
  const updateControls = () => {
    runButton.disabled = !configured || !!activeRun;
    cancelButton.disabled = !activeRun?.job;
  };
  const clearResult = () => {
    reportResult = null;
    summary.textContent = "";
    grid.replaceChildren();
    timeline.replaceChildren();
  };
  const invalidate = () => {
    clearResult();
    if (activeRun) {
      activeRun.invalidated = true;
      status.textContent = "The working set or UTC offset changed. The previous job is still running; its result will not be used.";
    } else {
      status.textContent = configured
        ? "Run a temporal profile for the applied working set."
        : configurationError;
    }
  };

  document.addEventListener("working-set-changed", invalidate);
  offsetInput.addEventListener("input", invalidate);
  offsetInput.addEventListener("calciteInputInput", invalidate);
  offsetInput.addEventListener("change", invalidate);
  offsetInput.addEventListener("calciteInputChange", invalidate);
  cancelButton.addEventListener("click", async () => {
    const run = activeRun;
    if (!run?.job) return;
    run.cancelRequested = true;
    cancelButton.disabled = true;
    try {
      await run.job.cancelJob();
      if (activeRun === run) status.textContent = "Cancellation requested; the job result will not be used.";
    } catch (error) {
      if (activeRun === run) {
        run.cancelRequested = false;
        status.textContent = `The job could not be cancelled: ${safeError(error)}`;
        updateControls();
      }
    }
  });
  runButton.addEventListener("click", async () => {
    if (activeRun) return;
    clearResult();
    if (!isSignedIn()) {
      status.textContent = "Sign in before running the temporal Notebook web tool.";
      return;
    }
    let snapshot;
    let parameters;
    try {
      snapshot = getSnapshot();
      if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (snapshot.source !== "synthetic") {
        throw new Error("Temporal web-tool testing currently accepts only the built-in synthetic dataset.");
      }
      const offsetText = String(offsetInput.value ?? "").trim();
      if (!/^-?\d+$/.test(offsetText)) throw new Error("Enter a whole-number UTC offset in minutes.");
      parameters = temporalParameters(snapshot.records, (record) => record.incident_date, Number(offsetText));
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    const run = { revision: snapshot.revision, invalidated: false, cancelRequested: false, job: null };
    activeRun = run;
    updateControls();
    status.textContent = "Submitting temporal profile...";
    try {
      const geoprocessor = await loadGeoprocessor();
      if (run.invalidated || !isSignedIn() || getSnapshot()?.revision !== run.revision) {
        status.textContent = "The working set or UTC offset changed before the job was submitted.";
        return;
      }
      const result = await runWebTool({
        geoprocessor, url: toolUrl, trustedOrigins, parameters, outputNames: ["profile_json"],
        onSubmitted: (job) => {
          run.job = job;
          updateControls();
        },
        onStatus: (job) => {
          if (!run.invalidated && !run.cancelRequested) status.textContent = `Temporal job: ${job.jobStatus}.`;
        }
      });
      if (run.cancelRequested) {
        status.textContent = "The temporal job was cancelled or cancellation was requested; no result was used.";
        return;
      }
      if (run.invalidated || getSnapshot()?.revision !== run.revision) {
        status.textContent = "The working set or UTC offset changed; the previous result was discarded.";
        return;
      }
      const profile = parseTemporalProfile(
        result.outputs.profile_json, snapshot.records.length, parameters.timezone_offset_minutes
      );
      reconcileTemporalProfile(profile, parameters.incidents_json, parameters.timezone_offset_minutes);
      renderGrid(grid, profile);
      renderTimeline(timeline, profile);
      summary.textContent = `${profile.summary.valid_records.toLocaleString()} valid; ` +
        `${profile.summary.missing_timestamps.toLocaleString()} missing and ` +
        `${profile.summary.invalid_records.toLocaleString()} invalid. ` +
        `Fixed UTC offset: ${parameters.timezone_offset_minutes} minutes; daylight-saving changes are not applied.`;
      reportResult = {
        revision: run.revision,
        sourceLabel: snapshot.sourceLabel,
        createdAt: new Date().toISOString(),
        profile
      };
      status.textContent = `Temporal profile completed for ${snapshot.sourceLabel}.`;
    } catch (error) {
      if (run.invalidated) {
        status.textContent = "The working set or UTC offset changed; the previous job result was discarded.";
      } else if (run.cancelRequested) {
        status.textContent = "The temporal job was cancelled or cancellation was requested; no result was used.";
      } else {
        status.textContent = `Temporal analysis failed: ${safeError(error)}`;
      }
    } finally {
      if (activeRun === run) activeRun = null;
      updateControls();
    }
  });
  invalidate();
  updateControls();
  return {
    getReport() {
      const current = getSnapshot();
      const offsetText = String(offsetInput.value ?? "").trim();
      return reportResult && isSignedIn() && current?.status === "ready" && !current.incomplete &&
        current.source === "synthetic" && current.revision === reportResult.revision &&
        /^-?\d+$/.test(offsetText) && Number(offsetText) === reportResult.profile.timezone_offset_minutes
        ? reportResult : null;
    }
  };
}
