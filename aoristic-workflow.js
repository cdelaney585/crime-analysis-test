import { runWebTool, validateWebToolUrl } from "./web-tool.js";
import { aoristicParameters, parseAoristicResult } from "./aoristic-client.js";
import { renderWeekdayHourGrid } from "./weekday-hour-grid.js";

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

export function initializeAoristicWorkflow({
  getSnapshot, isSignedIn, loadGeoprocessor, toolUrl, trustedOrigins,
  runButton, cancelButton, offsetInput, status, results
}) {
  let activeRun = null;
  let configurationError = "";
  try {
    validateWebToolUrl(toolUrl, trustedOrigins);
  } catch (error) {
    configurationError = typeof toolUrl === "string" && toolUrl.trim()
      ? `Aoristic web tool configuration is invalid: ${error.message}`
      : "Aoristic analysis is unavailable until its Notebook web tool is published and configured.";
  }
  const configured = !configurationError;
  const updateControls = () => {
    runButton.disabled = !configured || !!activeRun;
    cancelButton.disabled = !activeRun?.job || !!activeRun.cancelRequested;
  };
  const clearResult = () => results.replaceChildren();
  const invalidate = () => {
    clearResult();
    if (activeRun) {
      activeRun.invalidated = true;
      status.textContent = "The working set or UTC offset changed. The previous job may continue, but its result will not be used.";
    } else {
      status.textContent = configured ? "Run a profile of simulated synthetic time windows." : configurationError;
    }
  };
  const currentRun = (run) => {
    const snapshot = getSnapshot();
    return !run.invalidated && !run.cancelRequested && isSignedIn() && snapshot?.status === "ready" &&
      !snapshot.incomplete && snapshot.source === "synthetic" && snapshot.revision === run.revision &&
      offsetInput.value === run.offsetText;
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
    offsetInput.addEventListener(event, invalidate);
  }
  cancelButton.addEventListener("click", async () => {
    const run = activeRun;
    if (!run?.job || run.cancelRequested) return;
    run.cancelRequested = true;
    updateControls();
    try {
      await run.job.cancelJob();
      if (activeRun === run) status.textContent = "Cancellation requested; the job result will not be used.";
    } catch (error) {
      if (activeRun === run) {
        run.cancelRequested = false;
        status.textContent = `The aoristic job could not be cancelled: ${safeError(error)}`;
        updateControls();
      }
    }
  });
  runButton.addEventListener("click", async () => {
    if (activeRun || !configured) return;
    clearResult();
    if (!isSignedIn()) {
      status.textContent = "Sign in before running the aoristic Notebook web tool.";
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
        throw new Error("Aoristic testing accepts only the built-in synthetic dataset; portal records are not sent.");
      }
      const offsetText = String(offsetInput.value ?? "").trim();
      if (!/^-?\d+$/.test(offsetText)) throw new Error("Enter a whole-number UTC offset in minutes.");
      parameters = aoristicParameters(snapshot.records, Number(offsetText));
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    const run = { revision: snapshot.revision, offsetText: offsetInput.value,
      invalidated: false, cancelRequested: false, job: null };
    activeRun = run;
    updateControls();
    status.textContent = "Submitting simulated synthetic time windows...";
    try {
      const geoprocessor = await loadGeoprocessor();
      if (!currentRun(run)) {
        status.textContent = "The working set, UTC offset, or sign-in changed before the job was submitted.";
        return;
      }
      const response = await runWebTool({
        geoprocessor, url: toolUrl, trustedOrigins, parameters, outputNames: ["profile_json"],
        onSubmitted: (job) => { run.job = job; updateControls(); },
        onStatus: (job) => {
          if (!run.invalidated && !run.cancelRequested) status.textContent = `Aoristic job: ${job.jobStatus}.`;
        }
      });
      if (run.cancelRequested) {
        status.textContent = "The aoristic job was cancelled or cancellation was requested; no result was used.";
        return;
      }
      if (!currentRun(run)) {
        status.textContent = "The working set, UTC offset, or sign-in changed; the previous result was discarded.";
        return;
      }
      const profile = parseAoristicResult(response.outputs.profile_json, parameters);
      const summary = document.createElement("p");
      summary.className = "help-text";
      summary.textContent = `${profile.summary.valid_records.toLocaleString()} simulated synthetic windows; ` +
        `fixed UTC offset ${parameters.timezone_offset_minutes} minutes. ` +
        "Each window contributes one unit distributed uniformly over its duration. " +
        "Values are rounded for display and may not sum exactly; the unrounded weights were checked against the submitted windows. " +
        "These invented windows are not real incident intervals, a forecast, or a verified vendor-equivalent method.";
      const grid = document.createElement("div");
      grid.className = "temporal-grid-container";
      renderWeekdayHourGrid(grid, profile.weights,
        "Simulated aoristic weights by weekday and hour, using a fixed UTC offset", (bin) => {
          if (bin.weight > 0 && bin.weight < 0.0001) return "<0.0001";
          return bin.weight.toLocaleString(undefined, { maximumFractionDigits: 4 });
        });
      results.replaceChildren(summary, grid);
      status.textContent = `Aoristic profile completed for ${snapshot.sourceLabel}.`;
    } catch (error) {
      clearResult();
      status.textContent = run.invalidated
        ? "The working set or UTC offset changed; the previous result was discarded."
        : run.cancelRequested
          ? "The aoristic job was cancelled or cancellation was requested; no result was used."
          : `Aoristic analysis failed: ${safeError(error)}`;
    } finally {
      if (activeRun === run) activeRun = null;
      updateControls();
    }
  });
  invalidate();
  updateControls();
}
