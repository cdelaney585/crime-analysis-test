import { runWebTool, validateWebToolUrl } from "./web-tool.js";
import { concentrationParameters, parseConcentrationResult } from "./concentration-80-20.js";
import { captureAnalysisResult } from "./analysis-report.js";

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

function percent(fraction) {
  return `${(fraction * 100).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
}

function renderResult(container, result) {
  const heading = document.createElement("h3");
  heading.textContent = "80/20 concentration results";
  const summary = document.createElement("p");
  summary.className = "help-text";
  summary.textContent = result.valid_count
    ? `${result.valid_count.toLocaleString()} of ${result.total_records.toLocaleString()} records had a group value; ` +
      `${result.missing_count.toLocaleString()} were missing. The top ${result.top_group_count} of ` +
      `${result.group_count} observed groups account for ${result.top_coverage.records.toLocaleString()} records ` +
      `(${percent(result.top_coverage.fraction)} of grouped records).`
    : `${result.total_records.toLocaleString()} records were submitted; none had a nonblank group value.`;

  const notes = document.createElement("p");
  notes.className = "help-text";
  if (result.cutoff?.tie_spans_boundary) {
    notes.textContent = `Tie ambiguity: ${result.cutoff.tied_groups.join(", ")} are tied at the top-fifth cutoff; ` +
      `only ${result.cutoff.slots_from_tie} of these groups fit the cutoff, and no tied group is selected.`;
  } else {
    notes.textContent = "No tie spans the top-fifth cutoff.";
  }
  if (result.cutoff_coverage_range) {
    notes.textContent += ` The cutoff tie-inclusive/exclusive envelope is ` +
      `${result.cutoff_coverage_range.lower_records} to ${result.cutoff_coverage_range.upper_records} records ` +
      `(${percent(result.cutoff_coverage_range.lower_fraction)} to ` +
      `${percent(result.cutoff_coverage_range.upper_fraction)}); this is not variation in exact top-fifth coverage.`;
  }
  let eighty = null;
  if (result.eighty_percent) {
    eighty = document.createElement("p");
    eighty.className = "help-text";
    eighty.textContent = `Reaching at least 80% requires ${result.eighty_percent.minimum_group_count} of ` +
      `${result.group_count} groups (${percent(result.eighty_percent.group_fraction)}); the highest-count groups ` +
      `cover ${result.eighty_percent.covered_records} records (${percent(result.eighty_percent.covered_fraction)}).`;
    if (result.eighty_percent.cutoff.tie_spans_boundary) {
      eighty.textContent += ` Tie ambiguity at this cutoff: ${result.eighty_percent.cutoff.tied_groups.join(", ")}; ` +
        `no tied group is selected.`;
    }
  }

  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `Observed ${result.group_count} groups ranked by record count`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Group", "Records"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const group of result.groups) {
    const row = body.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = group.group;
    row.append(name);
    row.insertCell().textContent = group.count.toLocaleString();
  }
  container.replaceChildren(heading, summary, notes, ...(eighty ? [eighty] : []), table);
}

export function initializeConcentrationWorkflow({
  getSnapshot, isSignedIn, loadGeoprocessor, toolUrl, trustedOrigins,
  runButton, cancelButton, groupInput, status, results
}) {
  let activeRun = null;
  let reportResult = null;
  let configurationError = "";
  try {
    validateWebToolUrl(toolUrl, trustedOrigins);
  } catch (error) {
    configurationError = typeof toolUrl === "string" && toolUrl.trim()
      ? `80/20 web tool configuration is invalid: ${error.message}`
      : "Configure a trusted HTTPS 80/20 Notebook web tool before running this analysis.";
  }
  const configured = !configurationError;
  const clearResult = () => {
    reportResult = null;
    results.replaceChildren();
  };
  const updateControls = () => {
    runButton.disabled = !configured || !!activeRun;
    cancelButton.disabled = !activeRun?.job;
  };
  const invalidate = () => {
    clearResult();
    if (activeRun) {
      activeRun.invalidated = true;
      status.textContent = "The applied set or selected group field changed. The previous job may continue, but its result will not be used.";
    } else {
      status.textContent = configured
        ? "Run 80/20 concentration for the applied synthetic working set."
        : configurationError;
    }
  };

  document.addEventListener("working-set-changed", invalidate);
  groupInput.addEventListener("change", invalidate);
  groupInput.addEventListener("calciteSelectChange", invalidate);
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
        status.textContent = `The 80/20 job could not be cancelled: ${safeError(error)}`;
        updateControls();
      }
    }
  });
  runButton.addEventListener("click", async () => {
    if (activeRun || !configured) return;
    clearResult();
    if (!isSignedIn()) {
      status.textContent = "Sign in before running the 80/20 Notebook web tool.";
      return;
    }

    let snapshot;
    let parameters;
    const groupAttribute = groupInput.value;
    try {
      snapshot = getSnapshot();
      if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete ||
          !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (snapshot.source !== "synthetic") {
        throw new Error("The 80/20 prototype accepts only the built-in synthetic dataset; portal records are not sent.");
      }
      parameters = concentrationParameters(snapshot.records, groupAttribute);
    } catch (error) {
      status.textContent = error.message;
      return;
    }

    const run = { revision: snapshot.revision, invalidated: false, cancelRequested: false, job: null };
    activeRun = run;
    updateControls();
    status.textContent = "Submitting synthetic group values to the configured 80/20 Notebook web tool...";
    try {
      const geoprocessor = await loadGeoprocessor();
      const current = getSnapshot();
      if (run.invalidated || !isSignedIn() || current?.status !== "ready" || current.incomplete ||
          current.source !== "synthetic" || current.revision !== run.revision) {
        status.textContent = "The working set or sign-in changed before the job was submitted.";
        return;
      }
      const result = await runWebTool({
        geoprocessor, url: toolUrl, trustedOrigins, parameters,
        outputNames: ["concentration_json"],
        onSubmitted: (job) => {
          run.job = job;
          updateControls();
        },
        onStatus: (job) => {
          if (!run.invalidated) status.textContent = `80/20 job: ${job.jobStatus}.`;
        }
      });
      if (run.cancelRequested) {
        status.textContent = "The 80/20 job was cancelled or cancellation was requested; no result was used.";
        return;
      }
      const latest = getSnapshot();
      if (run.invalidated || !isSignedIn() || latest?.status !== "ready" || latest.incomplete ||
          latest.source !== "synthetic" || latest.revision !== run.revision) {
        status.textContent = "The working set or sign-in changed; the previous result was discarded.";
        return;
      }
      const parsed = parseConcentrationResult(
        result.outputs.concentration_json, snapshot.records, groupAttribute
      );
      renderResult(results, parsed);
      reportResult = {
        revision: run.revision,
        field: groupAttribute,
        sourceLabel: snapshot.sourceLabel,
        createdAt: new Date().toISOString(),
        content: captureAnalysisResult(results)
      };
      status.textContent = `80/20 concentration completed for ${snapshot.sourceLabel}. ` +
        "This is a descriptive summary of the submitted synthetic groups only.";
    } catch (error) {
      clearResult();
      if (run.invalidated) {
        status.textContent = "The working set changed; the previous job result was discarded.";
      } else if (run.cancelRequested) {
        status.textContent = "The 80/20 job was cancelled or cancellation was requested; no result was used.";
      } else {
        status.textContent = `80/20 analysis failed: ${safeError(error)}`;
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
        groupInput.value === reportResult.field ? reportResult : null;
    }
  };
}
