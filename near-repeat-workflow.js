import { runWebTool, validateWebToolUrl } from "./web-tool.js";
import { nearRepeatParameters, parseNearRepeatResult } from "./near-repeat-client.js";

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

export async function projectNearRepeatRecords(records, loadProjection) {
  if (!Array.isArray(records) || records.length < 2 || records.length > 250) {
    throw new Error("Apply filters to select 2 to 250 complete synthetic events; no records are sampled or dropped.");
  }
  for (const record of records) {
    const timestamp = record?.incident_date;
    if (!Number.isFinite(record?.longitude) || record.longitude < -90 || record.longitude >= -84 ||
        !Number.isFinite(record.latitude) || record.latitude < 0 || record.latitude > 84) {
      throw new Error("Every event must have coordinates within WGS 84 / UTM zone 16N.");
    }
    if (typeof timestamp !== "string" ||
        !/^(?!0000)\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(timestamp)) {
      throw new Error("Every event must have a valid UTC timestamp.");
    }
    const date = new Date(timestamp);
    if (Number.isNaN(date.getTime()) || date.toISOString() !== timestamp) {
      throw new Error("Every event must have a valid UTC timestamp.");
    }
  }

  const { Point, SpatialReference, projectOperator } = await loadProjection();
  if (!projectOperator.isLoaded()) await projectOperator.load();
  const target = new SpatialReference({ wkid: 32616 });
  return records.map((record) => {
    const point = new Point({
      longitude: record.longitude,
      latitude: record.latitude,
      spatialReference: { wkid: 4326 }
    });
    const projected = projectOperator.execute(point, target);
    if (!projected || projected.type !== "point" || projected.spatialReference?.wkid !== 32616 ||
        !Number.isFinite(projected.x) || !Number.isFinite(projected.y)) {
      throw new Error("ArcGIS could not project every event to WGS 84 / UTM zone 16N.");
    }
    return { x: projected.x, y: projected.y, timestamp: record.incident_date };
  });
}

function renderResult(container, result) {
  const summary = document.createElement("p");
  summary.className = "help-text";
  summary.textContent = `${result.input_completeness.validated_complete_records} complete events; ` +
    `${result.pair_totals.all_unordered_pairs} unordered pairs, ` +
    `${result.pair_totals.observed_pairs_inside_both_bin_ranges} inside both bin ranges. ` +
    `WGS 84 / UTM zone 16N (meters); ${result.permutations} permutations; seed ${result.random_seed}. ` +
    "Completeness of the underlying event population is not verified.";
  const caveat = document.createElement("p");
  caveat.className = "help-text";
  caveat.textContent = "Conditional time-label permutations assume exchangeability over fixed locations, " +
    "without risk adjustment. Cell p-values are one-sided, Monte Carlo estimates and unadjusted for multiple testing. " +
    "They use (1 + permutation counts at least as large as observed) / (1 + permutations); cells share events. " +
    "Observed pairs and p-value arithmetic are checked; permutation draws are not independently rerun. " +
    "Projected distances have distortion. " +
    "Not a forecast, causal finding, risk score, or verified vendor-equivalent method.";
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = "Near-repeat pair counts and conditional permutation results";
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Distance [m]", "Time lag [seconds]", "Observed pairs", "Permutation mean", "Upper-tail p"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const cell of result.cells) {
    const row = body.insertRow();
    const values = [
      `[${cell.distance_low_inclusive}, ${cell.distance_high_exclusive})`,
      `[${cell.time_low_seconds_inclusive}, ${cell.time_high_seconds_exclusive})`,
      cell.observed_pairs,
      cell.permutation_mean_pairs.toLocaleString(undefined, { maximumFractionDigits: 4 }),
      cell.p_value_upper_tail_plus_one.toLocaleString(undefined, { maximumFractionDigits: 4 })
    ];
    for (const [index, value] of values.entries()) {
      const element = document.createElement(index === 0 ? "th" : "td");
      if (index === 0) element.scope = "row";
      element.textContent = String(value);
      row.append(element);
    }
  }
  container.replaceChildren(summary, caveat, table);
}

export function initializeNearRepeatWorkflow({
  getSnapshot, isSignedIn, loadGeoprocessor, loadProjection, toolUrl, trustedOrigins,
  runButton, cancelButton, distanceInput, timeInput, permutationsInput, seedInput, status, results
}) {
  let activeRun = null;
  let configurationError = "";
  try {
    validateWebToolUrl(toolUrl, trustedOrigins);
  } catch (error) {
    configurationError = typeof toolUrl === "string" && toolUrl.trim()
      ? `Near-repeat web tool configuration is invalid: ${error.message}`
      : "Near-repeat is unavailable until its Notebook web tool is published and configured.";
  }
  const configured = !configurationError;
  const inputs = [distanceInput, timeInput, permutationsInput, seedInput];
  const updateControls = () => {
    runButton.disabled = !configured || !!activeRun;
    cancelButton.disabled = !activeRun?.job || !!activeRun.cancelRequested;
  };
  const clearResult = () => results.replaceChildren();
  const invalidate = () => {
    clearResult();
    if (activeRun) {
      activeRun.invalidated = true;
      status.textContent = "The working set or near-repeat parameters changed. The previous job may continue, but its result will not be used.";
    } else {
      status.textContent = configured ? "Run near-repeat analysis for the applied synthetic working set." : configurationError;
    }
  };
  const currentRun = (run) => {
    const current = getSnapshot();
    return !run.invalidated && !run.cancelRequested && isSignedIn() && current?.status === "ready" &&
      !current.incomplete && current.source === "synthetic" && current.revision === run.revision &&
      run.settings.every((value, index) => inputs[index].value === value);
  };

  document.addEventListener("working-set-changed", invalidate);
  for (const input of inputs) {
    for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
      input.addEventListener(event, invalidate);
    }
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
        status.textContent = `The near-repeat job could not be cancelled: ${safeError(error)}`;
        updateControls();
      }
    }
  });
  runButton.addEventListener("click", async () => {
    if (activeRun || !configured) return;
    clearResult();
    if (!isSignedIn()) {
      status.textContent = "Sign in before running the near-repeat Notebook web tool.";
      return;
    }
    const snapshot = getSnapshot();
    if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
      status.textContent = "No complete applied working set is available.";
      return;
    }
    if (snapshot.source !== "synthetic") {
      status.textContent = "Near-repeat testing accepts only the built-in synthetic dataset; portal records are not sent.";
      return;
    }
    const settings = inputs.map((input) => input.value);
    const run = { revision: snapshot.revision, settings, invalidated: false, cancelRequested: false, job: null };
    activeRun = run;
    updateControls();
    status.textContent = "Preparing projected synthetic events for near-repeat analysis...";
    try {
      const projected = await projectNearRepeatRecords(snapshot.records, loadProjection);
      if (!currentRun(run)) {
        status.textContent = "The working set, parameters, or sign-in changed before the job was submitted.";
        return;
      }
      const parameters = nearRepeatParameters(projected, ...settings);
      const geoprocessor = await loadGeoprocessor();
      if (!currentRun(run)) {
        status.textContent = "The working set, parameters, or sign-in changed before the job was submitted.";
        return;
      }
      const response = await runWebTool({
        geoprocessor, url: toolUrl, trustedOrigins, parameters, outputNames: ["analysis_json"],
        onSubmitted: (job) => {
          run.job = job;
          updateControls();
        },
        onStatus: (job) => {
          if (!run.invalidated && !run.cancelRequested) status.textContent = `Near-repeat job: ${job.jobStatus}.`;
        }
      });
      if (run.cancelRequested) {
        status.textContent = "The near-repeat job was cancelled or cancellation was requested; no result was used.";
        return;
      }
      if (!currentRun(run)) {
        status.textContent = "The working set, parameters, or sign-in changed; the previous result was discarded.";
        return;
      }
      const result = parseNearRepeatResult(response.outputs.analysis_json, parameters);
      renderResult(results, result);
      status.textContent = `Near-repeat analysis completed for ${snapshot.sourceLabel}.`;
    } catch (error) {
      clearResult();
      if (run.invalidated) {
        status.textContent = "The working set or parameters changed; the previous job result was discarded.";
      } else if (run.cancelRequested) {
        status.textContent = "The near-repeat job was cancelled or cancellation was requested; no result was used.";
      } else {
        status.textContent = `Near-repeat analysis failed: ${safeError(error)}`;
      }
    } finally {
      if (activeRun === run) activeRun = null;
      updateControls();
    }
  });
  invalidate();
  updateControls();
}
