import { runWebTool, validateWebToolUrl } from "./web-tool.js";
import { narrativeSearchParameters, parseNarrativeSearchResult } from "./narrative-search.js";

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

function phraseLines(value) {
  if (typeof value !== "string" || value.length > 2100) {
    throw new Error("Each phrase list must contain at most 2100 characters.");
  }
  return value.split("\n").filter((line) => /[^\x09-\x0d\x1c-\x20]/.test(line));
}

function renderResult(container, result, selectRecord) {
  const summary = document.createElement("p");
  summary.className = "help-text";
  const shown = Math.min(result.match_count, 200);
  summary.textContent = `${result.matched_record_count} records matched; ${result.excluded_count} were excluded, ` +
    `${result.missing_count} were missing text, and ${result.invalid_count} were invalid. ` +
    `Showing ${shown} of ${result.match_count} literal matches.`;
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = "Synthetic incident matches in source order";
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Incident ID", "Matched phrase", "Context"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const match of result.matches.slice(0, shown)) {
    const row = body.insertRow();
    const id = document.createElement("th");
    id.scope = "row";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "narrative-result-link";
    button.textContent = match.record_id;
    button.setAttribute("aria-label", `View incident ${match.record_id} details`);
    button.addEventListener("click", () => selectRecord(match.record_id, button));
    id.append(button);
    row.append(id);
    row.insertCell().textContent = match.term;
    row.insertCell().textContent = match.context;
  }
  container.replaceChildren(summary, table);
}

export function initializeNarrativeSearchWorkflow({
  getSnapshot, isSignedIn, loadGeoprocessor, toolUrl, trustedOrigins,
  runButton, cancelButton, includeInput, excludeInput, wholeWordInput, status, results,
  selectRecord
}) {
  let activeRun = null;
  let selectionAttempt = 0;
  let configurationError = "";
  try {
    validateWebToolUrl(toolUrl, trustedOrigins);
  } catch (error) {
    configurationError = typeof toolUrl === "string" && toolUrl.trim()
      ? `Narrative search web tool configuration is invalid: ${error.message}`
      : "Configure a trusted HTTPS narrative search Notebook web tool before running this analysis.";
  }
  const configured = !configurationError;
  const updateControls = () => {
    runButton.disabled = !configured || !!activeRun;
    cancelButton.disabled = !activeRun?.job || !!activeRun.cancelRequested;
  };
  const invalidate = () => {
    selectionAttempt++;
    results.replaceChildren();
    if (activeRun) {
      activeRun.invalidated = true;
      status.textContent = "The applied set or search options changed. The previous job may continue, but its result will not be used.";
    } else {
      status.textContent = configured
        ? "Search the M.O. field of the applied synthetic working set."
        : configurationError;
    }
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const input of [includeInput, excludeInput]) {
    input.addEventListener("input", invalidate);
    input.addEventListener("calciteInputInput", invalidate);
    input.addEventListener("calciteTextAreaInput", invalidate);
  }
  wholeWordInput.addEventListener("change", invalidate);
  wholeWordInput.addEventListener("calciteCheckboxChange", invalidate);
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
        status.textContent = `The narrative search job could not be cancelled: ${safeError(error)}`;
        updateControls();
      }
    }
  });
  runButton.addEventListener("click", async () => {
    if (activeRun || !configured) return;
    results.replaceChildren();
    if (!isSignedIn()) {
      status.textContent = "Sign in before running the narrative search Notebook web tool.";
      return;
    }
    let snapshot;
    let parameters;
    let include;
    let exclude;
    const wholeWord = wholeWordInput.checked;
    try {
      include = phraseLines(includeInput.value);
      exclude = phraseLines(excludeInput.value);
      snapshot = getSnapshot();
      if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (snapshot.source !== "synthetic") {
        throw new Error("The narrative search prototype accepts only the built-in synthetic dataset; portal records are not sent.");
      }
      parameters = narrativeSearchParameters(snapshot.records, include, exclude, wholeWord);
    } catch (error) {
      status.textContent = safeError(error);
      return;
    }
    const run = { revision: snapshot.revision, invalidated: false, cancelRequested: false, job: null };
    activeRun = run;
    updateControls();
    status.textContent = "Submitting synthetic incident IDs and M.O. text to the narrative search Notebook web tool...";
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
        outputNames: ["search_results_json"],
        onSubmitted: (job) => {
          run.job = job;
          updateControls();
        },
        onStatus: (job) => {
          if (!run.invalidated && !run.cancelRequested) status.textContent = `Narrative search job: ${job.jobStatus}.`;
        }
      });
      if (run.cancelRequested) {
        status.textContent = "The narrative search job was cancelled or cancellation was requested; no result was used.";
        return;
      }
      const latest = getSnapshot();
      if (run.invalidated || !isSignedIn() || latest?.status !== "ready" || latest.incomplete ||
          latest.source !== "synthetic" || latest.revision !== run.revision) {
        status.textContent = "The working set or sign-in changed; the previous result was discarded.";
        return;
      }
      const result = parseNarrativeSearchResult(response.outputs.search_results_json, snapshot.records, include, exclude, wholeWord);
      renderResult(results, result, async (id, button) => {
        const attempt = ++selectionAttempt;
        const isCurrent = () => attempt === selectionAttempt && results.contains(button);
        status.textContent = "Opening incident details...";
        try {
          const opened = await selectRecord(id, run.revision, isCurrent);
          if (isCurrent()) {
            status.textContent = opened
              ? "Incident details opened."
              : "Selection changed; incident details were not opened.";
          }
        } catch (error) {
          if (isCurrent()) {
            status.textContent = `Incident details could not be opened: ${safeError(error)}`;
          }
        }
      });
      status.textContent = `Narrative search completed for ${snapshot.sourceLabel}.`;
    } catch (error) {
      if (run.invalidated) {
        status.textContent = "The working set or search options changed; the previous result was discarded.";
      } else if (run.cancelRequested) {
        status.textContent = "The narrative search job was cancelled or cancellation was requested; no result was used.";
      } else {
        status.textContent = `Narrative search failed: ${safeError(error)}`;
      }
    } finally {
      if (activeRun === run) activeRun = null;
      updateControls();
    }
  });
  invalidate();
  updateControls();
}
