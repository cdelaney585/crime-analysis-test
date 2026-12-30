import { startLocalRegexSearch } from "./local-regex-search.js";

/**
 * Wire the local regex controls. Results are text-pattern matches within the
 * applied revision, not identity or semantic determinations. Callers must skip
 * initialization when controls are absent.
 */
export function initializeLocalRegexWorkflow(options) {
  if (!options || typeof options !== "object" || Array.isArray(options)) {
    throw new Error("Local regex workflow requires valid controls, getSnapshot, and selectIncident.");
  }
  const { getSnapshot, patternInput, ignoreCaseInput, runButton, cancelButton,
    status, results, selectIncident } = options;
  const controls = [patternInput, ignoreCaseInput, runButton, cancelButton, status, results];
  if (typeof getSnapshot !== "function" || typeof selectIncident !== "function" ||
      controls.some(control => !control || control.nodeType !== 1 ||
        typeof control.addEventListener !== "function") ||
      !("value" in patternInput) || !("checked" in ignoreCaseInput) ||
      !("disabled" in runButton) || !("disabled" in cancelButton) ||
      typeof results.replaceChildren !== "function" || typeof results.contains !== "function") {
    throw new Error("Local regex workflow requires valid controls, getSnapshot, and selectIncident.");
  }

  let generation = 0;
  let selectionAttempt = 0;
  let pending = null;

  const setBusy = busy => {
    runButton.disabled = busy;
    cancelButton.disabled = !busy;
  };
  const invalidate = message => {
    generation++;
    selectionAttempt++;
    const previous = pending;
    pending = null;
    if (previous) previous.cancel();
    setBusy(false);
    results.replaceChildren();
    status.textContent = message;
  };
  const changed = () => invalidate(pending
    ? "Local regex search cancelled because the inputs or working set changed."
    : "Inputs or working set changed; run the local regex search again.");

  document.addEventListener("working-set-changed", changed);
  for (const event of ["input", "change", "calciteInputInput", "calciteInputChange",
    "calciteTextAreaInput", "calciteTextAreaChange"]) {
    patternInput.addEventListener(event, changed);
  }
  for (const event of ["input", "change", "calciteCheckboxChange"]) {
    ignoreCaseInput.addEventListener(event, changed);
  }
  cancelButton.addEventListener("click", () => {
    if (pending) invalidate("Local regex search cancelled.");
  });
  runButton.addEventListener("click", async () => {
    if (pending) return;
    invalidate("Starting local regex search...");
    const runGeneration = generation;
    let snapshot;
    let pattern;
    let ignoreCase;
    let revision;
    let mapping;
    const isCurrent = () => {
      if (runGeneration !== generation || patternInput.value !== pattern ||
          ignoreCaseInput.checked !== ignoreCase) return false;
      try {
        const current = getSnapshot();
        return !!current && current.status === "ready" && current.incomplete === false &&
          Array.isArray(current.records) && current.revision === revision &&
          !!current.mapping && current.mapping.mo === mapping;
      } catch (error) {
        const detail = error && typeof error.message === "string" ? error.message : "Unknown error.";
        invalidate(`Could not verify the applied working set: ${detail}`);
        return false;
      }
    };
    try {
      snapshot = getSnapshot();
      if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete !== false ||
          !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (!snapshot.mapping || !snapshot.mapping.mo) {
        throw new Error("M.O. has no mapped field. Choose a compatible field in Data source.");
      }
      if (!Number.isSafeInteger(snapshot.revision) || snapshot.revision < 0) {
        throw new Error("The applied working set requires a nonnegative safe-integer revision.");
      }
      pattern = patternInput.value;
      ignoreCase = ignoreCaseInput.checked;
      revision = snapshot.revision;
      mapping = snapshot.mapping.mo;
      pending = startLocalRegexSearch(snapshot, pattern, ignoreCase);
      setBusy(true);
      status.textContent = "Searching the applied M.O. field locally. The worker is stopped after the " +
        "2-second deadline when the browser can run the timer; throttling may delay this.";
      const result = await pending.promise;
      if (!isCurrent() || result.revision !== revision) {
        if (runGeneration === generation) changed();
        return;
      }
      pending = null;
      setBusy(false);
      const records = new Map(result.records.map(record => [record.OBJECTID, record]));
      const summary = document.createElement("p");
      summary.className = "help-text";
      summary.textContent = `${result.total_records.toLocaleString()} applied records; ` +
        `${result.valid_count.toLocaleString()} had text; ` +
        `${result.missing_count.toLocaleString()} had missing or blank text; ` +
        `${result.matched_record_count.toLocaleString()} matched. ` +
        "Regex results are text-pattern matches, not identity or interpretations of meaning.";
      const heading = document.createElement("h3");
      heading.textContent = "Matching incidents";
      const list = document.createElement("div");
      const shown = result.matched_working_set_ids.slice(0, 200);
      for (const objectId of shown) {
        const record = records.get(objectId);
        const button = document.createElement("button");
        button.type = "button";
        button.className = "narrative-result-link";
        const sourceId = record.source_object_id == null ? "" : `, source object ID ${record.source_object_id}`;
        button.textContent = `${record.incident_id || "(missing incident ID)"} (working-set ID ${objectId}${sourceId})`;
        button.setAttribute("aria-label", `View incident ${button.textContent}`);
        button.addEventListener("click", async () => {
          const attempt = ++selectionAttempt;
          const selectionIsCurrent = () => attempt === selectionAttempt &&
            results.contains(button) && isCurrent();
          if (!selectionIsCurrent()) {
            if (runGeneration === generation) changed();
            return;
          }
          status.textContent = "Opening incident details...";
          try {
            const opened = await selectIncident(objectId, result.revision, selectionIsCurrent);
            if (selectionIsCurrent()) status.textContent = opened
              ? "Incident details opened."
              : "Selection changed; incident details were not opened.";
            else if (attempt === selectionAttempt && runGeneration === generation && !isCurrent()) changed();
          } catch (error) {
            if (selectionIsCurrent()) status.textContent = `Incident details could not be opened: ${error.message}`;
            else if (attempt === selectionAttempt && runGeneration === generation && !isCurrent()) changed();
          }
        });
        list.append(button, document.createTextNode(" "));
      }
      if (!shown.length) list.textContent = "No matching incidents.";
      if (shown.length < result.matched_working_set_ids.length) {
        const note = document.createElement("p");
        note.textContent = `Showing ${shown.length.toLocaleString()} of ${result.matched_record_count.toLocaleString()} links; display is limited to 200 links.`;
        list.append(note);
      }
      results.replaceChildren(summary, heading, list);
      status.textContent = "Local regex search completed.";
    } catch (error) {
      if (runGeneration !== generation) return;
      if (pending && !isCurrent()) {
        if (runGeneration === generation) changed();
        return;
      }
      pending = null;
      setBusy(false);
      results.replaceChildren();
      status.textContent = error && error.name === "AbortError"
        ? "Local regex search cancelled."
        : `Local regex search failed: ${error && error.message ? error.message : "Unknown error."}` +
          (error && error.message === "Local regex search timed out after 2 seconds."
            ? " Browser throttling may delay stopping the worker until the timer can run." : "");
    }
  });
  invalidate("Enter a regular expression to search the applied M.O. field locally.");
}
