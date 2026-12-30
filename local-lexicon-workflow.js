import { matchLocalLexiconWithExclusions } from "./local-lexicon-exclusions.js";

export function initializeLocalLexiconWorkflow({ getSnapshot, termsInput, excludeInput = null, runButton, status, results, selectIncident }) {
  let selectionAttempt = 0;
  const invalidate = () => {
    selectionAttempt++;
    results.replaceChildren();
    status.textContent = "Enter literal terms to search the applied M.O. field locally.";
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const input of [termsInput, excludeInput].filter(Boolean)) {
    for (const event of ["input", "change", "calciteInputInput", "calciteTextAreaInput", "calciteTextAreaChange"]) {
      input.addEventListener(event, invalidate);
    }
  }
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (!snapshot?.mapping?.mo) {
        throw new Error("M.O. has no mapped field. Choose a compatible field in Data source.");
      }
      const text = termsInput.value;
      const excludeText = excludeInput ? excludeInput.value : "";
      if (typeof text !== "string" || text.length > 2100 ||
          typeof excludeText !== "string" || excludeText.length > 2100) {
        throw new Error("Each term list must contain at most 2,100 characters.");
      }
      const terms = text.split("\n").map((term) => term.trim()).filter(Boolean);
      const excludeTerms = excludeText.split("\n").map((term) => term.trim()).filter(Boolean);
      const result = matchLocalLexiconWithExclusions(snapshot, terms, excludeTerms);
      const records = new Map(result.records.map((record) => [record.OBJECTID, record]));
      const summary = document.createElement("p");
      summary.className = "help-text";
      summary.textContent = `${result.total_records.toLocaleString()} applied records; ` +
        `${result.matched_record_count.toLocaleString()} matched at least one term after exclusions; ` +
        `${result.excluded_record_count.toLocaleString()} matching ${result.excluded_record_count === 1 ? "record was" : "records were"} excluded by a literal exclusion term; ` +
        `${result.missing_count.toLocaleString()} had missing or blank text. ` +
        "Matches are literal, not interpretations of meaning or negation.";
      const table = document.createElement("table");
      table.className = "concentration-results-table";
      const caption = document.createElement("caption");
      caption.textContent = `Local literal matches for ${snapshot.sourceLabel || "the applied working set"}`;
      table.append(caption);
      const header = table.createTHead().insertRow();
      for (const label of ["Term", "Matched records", "Incident links"]) {
        const th = document.createElement("th");
        th.scope = "col";
        th.textContent = label;
        header.append(th);
      }
      const body = table.createTBody();
      let remainingLinks = 200;
      for (const term of result.terms) {
        const row = body.insertRow();
        const heading = document.createElement("th");
        heading.scope = "row";
        heading.textContent = term.term;
        row.append(heading);
        row.insertCell().textContent = term.matched_working_set_ids.length.toLocaleString();
        const links = row.insertCell();
        const shown = term.matched_working_set_ids.slice(0, remainingLinks);
        remainingLinks -= shown.length;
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
            const isCurrent = () => attempt === selectionAttempt && results.contains(button) &&
              termsInput.value === text && (!excludeInput || excludeInput.value === excludeText);
            status.textContent = "Opening incident details...";
            try {
              const opened = await selectIncident(objectId, result.revision, isCurrent);
              if (isCurrent()) status.textContent = opened
                ? "Incident details opened."
                : "Selection changed; incident details were not opened.";
            } catch (error) {
              if (isCurrent()) status.textContent = `Incident details could not be opened: ${error.message}`;
            }
          });
          links.append(button, document.createTextNode(" "));
        }
        if (shown.length < term.matched_working_set_ids.length) {
          links.append(document.createTextNode(`Showing ${shown.length.toLocaleString()} of ${term.matched_working_set_ids.length.toLocaleString()} links; display is limited to 200 links total.`));
        }
      }
      results.replaceChildren(summary, table);
      status.textContent = `Local literal search completed for ${snapshot.sourceLabel || "the applied working set"}.`;
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Local literal search failed: ${error.message}`;
    }
  });
  invalidate();
}
