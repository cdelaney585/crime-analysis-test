import { runWebTool, validateWebToolUrl } from "./web-tool.js";
import { descriptiveStatisticsParameters, parseDescriptiveStatisticsResult } from "./descriptive-statistics.js";
import { captureAnalysisResult } from "./analysis-report.js";

const METRICS = [
  ["sum", "Sum"],
  ["minimum", "Minimum"],
  ["maximum", "Maximum"],
  ["range", "Range"],
  ["mean", "Mean"],
  ["median", "Median"],
  ["first_quartile", "First quartile"],
  ["third_quartile", "Third quartile"],
  ["interquartile_range", "Interquartile range"],
  ["sample_variance", "Sample variance"],
  ["sample_standard_deviation", "Sample standard deviation"]
];

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

export function renderResult(container, result, label) {
  const summary = document.createElement("p");
  summary.className = "help-text";
  summary.textContent = `${result.valid_count} of ${result.total_records} records had valid values; ` +
    `${result.missing_count} were missing and ${result.invalid_count} were invalid. ` +
    "Quartiles use linear interpolation; sample variance and standard deviation require at least two values.";
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `Descriptive statistics for ${label}`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const text of ["Statistic", "Value"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = text;
    header.append(th);
  }
  const body = table.createTBody();
  for (const [key, text] of METRICS) {
    const row = body.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = text;
    row.append(name);
    const value = result.metrics[key];
    row.insertCell().textContent = value === null
      ? "Not available" : value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  }
  container.replaceChildren(summary, table);
}

export function initializeDescriptiveStatisticsWorkflow({
  getSnapshot, isSignedIn, loadGeoprocessor, toolUrl, trustedOrigins,
  runButton, cancelButton, attributeInput, status, results
}) {
  let activeRun = null;
  let reportResult = null;
  let configurationError = "";
  try {
    validateWebToolUrl(toolUrl, trustedOrigins);
  } catch (error) {
    configurationError = typeof toolUrl === "string" && toolUrl.trim()
      ? `Descriptive statistics web tool configuration is invalid: ${error.message}`
      : "Configure a trusted HTTPS descriptive statistics Notebook web tool before running this analysis.";
  }
  const configured = !configurationError;
  const updateControls = () => {
    runButton.disabled = !configured || !!activeRun;
    cancelButton.disabled = !activeRun?.job || !!activeRun.cancelRequested;
  };
  const clearResult = () => {
    reportResult = null;
    results.replaceChildren();
  };
  const invalidate = () => {
    clearResult();
    if (activeRun) {
      activeRun.invalidated = true;
      status.textContent = "The applied set or selected attribute changed. The previous job may continue, but its result will not be used.";
    } else {
      status.textContent = configured
        ? "Run descriptive statistics for the applied synthetic working set."
        : configurationError;
    }
  };
  document.addEventListener("working-set-changed", invalidate);
  attributeInput.addEventListener("change", invalidate);
  attributeInput.addEventListener("calciteSelectChange", invalidate);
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
        status.textContent = `The statistics job could not be cancelled: ${safeError(error)}`;
        updateControls();
      }
    }
  });
  runButton.addEventListener("click", async () => {
    if (activeRun || !configured) return;
    clearResult();
    if (!isSignedIn()) {
      status.textContent = "Sign in before running the descriptive statistics Notebook web tool.";
      return;
    }
    let snapshot;
    let parameters;
    const attribute = attributeInput.value;
    try {
      snapshot = getSnapshot();
      if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (snapshot.source !== "synthetic") {
        throw new Error("The statistics prototype accepts only the built-in synthetic dataset; portal records are not sent.");
      }
      parameters = descriptiveStatisticsParameters(snapshot.records, attribute);
    } catch (error) {
      status.textContent = safeError(error);
      return;
    }
    const run = { revision: snapshot.revision, invalidated: false, cancelRequested: false, job: null };
    activeRun = run;
    updateControls();
    status.textContent = "Submitting synthetic numeric values to the descriptive statistics Notebook web tool...";
    try {
      const geoprocessor = await loadGeoprocessor();
      const current = getSnapshot();
      if (run.invalidated || !isSignedIn() || current?.status !== "ready" || current.incomplete ||
          current.source !== "synthetic" || current.revision !== run.revision) {
        status.textContent = "The working set or sign-in changed before the job was submitted.";
        return;
      }
      const response = await runWebTool({
        geoprocessor, url: toolUrl, trustedOrigins, parameters,
        outputNames: ["statistics_json"],
        onSubmitted: (job) => {
          run.job = job;
          updateControls();
        },
        onStatus: (job) => {
          if (!run.invalidated && !run.cancelRequested) status.textContent = `Statistics job: ${job.jobStatus}.`;
        }
      });
      if (run.cancelRequested) {
        status.textContent = "The statistics job was cancelled or cancellation was requested; no result was used.";
        return;
      }
      const latest = getSnapshot();
      if (run.invalidated || !isSignedIn() || latest?.status !== "ready" || latest.incomplete ||
          latest.source !== "synthetic" || latest.revision !== run.revision) {
        status.textContent = "The working set or sign-in changed; the previous result was discarded.";
        return;
      }
      const result = parseDescriptiveStatisticsResult(response.outputs.statistics_json, snapshot.records, attribute);
      renderResult(results, result, attribute === "victim_count" ? "victim count" : "suspect count");
      reportResult = {
        revision: run.revision,
        field: attribute,
        sourceLabel: snapshot.sourceLabel,
        createdAt: new Date().toISOString(),
        content: captureAnalysisResult(results)
      };
      status.textContent = `Descriptive statistics completed for ${snapshot.sourceLabel}.`;
    } catch (error) {
      clearResult();
      if (run.invalidated) {
        status.textContent = "The working set changed; the previous job result was discarded.";
      } else if (run.cancelRequested) {
        status.textContent = "The statistics job was cancelled or cancellation was requested; no result was used.";
      } else {
        status.textContent = `Descriptive statistics failed: ${safeError(error)}`;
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
      return reportResult && isSignedIn() && current?.status === "ready" && !current.incomplete &&
        current.source === "synthetic" && current.revision === reportResult.revision &&
        attributeInput.value === reportResult.field ? reportResult : null;
    }
  };
}
