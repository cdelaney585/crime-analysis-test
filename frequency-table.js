import { captureAnalysisResult } from "./analysis-report.js";

const MAX_RECORDS = 10000;
const MAX_GROUPS_SHOWN = 200;
const FIELDS = {
  crime_type: { mapping: "crimeType", label: "Crime type" },
  offense: { mapping: "offense", label: "Offense description" },
  district: { mapping: "district", label: "District" }
};

export function calculateFrequencies(snapshot, field) {
  if (snapshot?.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
    throw new Error("No complete applied working set is available.");
  }
  if (snapshot.records.length > MAX_RECORDS) {
    throw new Error("Narrow the applied working set to at most 10,000 records; no records are sampled or dropped.");
  }
  if (!Object.hasOwn(FIELDS, field)) throw new Error("Choose a supported frequency field.");
  const definition = FIELDS[field];
  const mappedField = snapshot.mapping?.[definition.mapping];
  if (!mappedField) {
    throw new Error(`${definition.label} has no mapped field. Choose a compatible field in Data source.`);
  }
  const counts = new Map();
  let missing = 0;
  for (const record of snapshot.records) {
    if (!record || typeof record !== "object") throw new Error("An applied record is invalid; no result was used.");
    const raw = record[field];
    if (raw == null || (typeof raw === "string" && !raw.trim())) {
      missing++;
      continue;
    }
    if (typeof raw !== "string") {
      throw new Error(`${definition.label} contains a non-text value; check the field mapping.`);
    }
    const value = raw.trim();
    counts.set(value, (counts.get(value) || 0) + 1);
  }
  const groups = Array.from(counts, ([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count || (a.value < b.value ? -1 : a.value > b.value ? 1 : 0));
  return { definition, mappedField, groups, missing, total: snapshot.records.length,
    valid: snapshot.records.length - missing };
}

function percentage(count, total) {
  const value = count * 100 / total;
  return value > 0 && value < 0.05 ? "<0.1%" :
    `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
}

function renderFrequencies(container, result, sourceLabel) {
  const heading = document.createElement("h3");
  heading.textContent = "Frequency table";
  const summary = document.createElement("p");
  summary.className = "help-text";
  const tieAtCutoff = result.groups.length > MAX_GROUPS_SHOWN &&
    result.groups[MAX_GROUPS_SHOWN - 1].count === result.groups[MAX_GROUPS_SHOWN].count;
  summary.textContent = `Source: ${sourceLabel}. Mapped field: ${result.mappedField}. ` +
    `${result.valid.toLocaleString()} of ${result.total.toLocaleString()} applied records have a value; ` +
    `${result.missing.toLocaleString()} are missing or blank. ` +
    `${result.groups.length.toLocaleString()} distinct values; showing ${Math.min(result.groups.length, MAX_GROUPS_SHOWN).toLocaleString()}, ` +
    "ranked by count then value." +
    (tieAtCutoff ? " A tie spans the display cutoff; some tied values are not shown." : "");
  const method = document.createElement("p");
  method.className = "help-text";
  method.textContent = "Values are trimmed and grouped case-sensitively. Percentages use nonblank records and are rounded. " +
    "Counts are descriptive, not rates, causation, or predictions. Verify the field mapping.";
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `${result.definition.label} frequencies, ranked by count`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Value", "Records", "Percent of nonblank records"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const group of result.groups.slice(0, MAX_GROUPS_SHOWN)) {
    const row = body.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = group.value;
    row.append(name);
    row.insertCell().textContent = group.count.toLocaleString();
    row.insertCell().textContent = percentage(group.count, result.valid);
  }
  container.replaceChildren(heading, summary, method, table);
}

export function initializeFrequencyTable({ getSnapshot, fieldInput, runButton, status, results }) {
  let report = null;
  const invalidate = () => {
    report = null;
    results.replaceChildren();
    status.textContent = "Run a frequency table for the applied working set.";
  };
  document.addEventListener("working-set-changed", invalidate);
  fieldInput.addEventListener("change", invalidate);
  fieldInput.addEventListener("calciteSelectChange", invalidate);
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      const field = fieldInput.value;
      const result = calculateFrequencies(snapshot, field);
      renderFrequencies(results, result, snapshot.sourceLabel || "Applied working set");
      report = {
        revision: snapshot.revision,
        field,
        sourceLabel: snapshot.sourceLabel || "Applied working set",
        createdAt: new Date().toISOString(),
        content: captureAnalysisResult(results)
      };
      status.textContent = "Frequency table completed for the applied working set.";
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Frequency table failed: ${error.message}`;
    }
  });
  invalidate();
  return {
    getReport() {
      const current = getSnapshot();
      return report && current?.status === "ready" && !current.incomplete &&
        current.revision === report.revision && fieldInput.value === report.field ? report : null;
    }
  };
}
