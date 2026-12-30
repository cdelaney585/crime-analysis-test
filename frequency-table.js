import { captureAnalysisResult } from "./analysis-report.js";

const MAX_RECORDS = 10000;
const MAX_GROUPS_SHOWN = 200;
const FIELDS = {
  crime_type: { mapping: "crimeType", label: "Crime type" },
  offense: { mapping: "offense", label: "Offense description" },
  district: { mapping: "district", label: "District" },
  location: { mapping: "location", label: "Location text" }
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
  if (value > 0 && value < 0.05) return "<0.1%";
  if (value < 100 && value >= 99.95) return ">99.9%";
  return `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
}

function concentrationSummary(result) {
  if (!result.valid) return "No nonblank values; group concentration cannot be calculated.";
  const topCount = Math.ceil(result.groups.length / 5);
  const topRecords = result.groups.slice(0, topCount).reduce((sum, group) => sum + group.count, 0);
  const target = Math.ceil(result.valid * 4 / 5);
  let minimumGroups = 0;
  let covered = 0;
  while (covered < target) {
    covered += result.groups[minimumGroups].count;
    minimumGroups++;
  }
  const tieSpans = (cutoff) => cutoff < result.groups.length &&
    result.groups[cutoff - 1].count === result.groups[cutoff].count;
  const ties = [];
  if (tieSpans(topCount)) ties.push("top-fifth");
  if (tieSpans(minimumGroups)) ties.push("80% coverage");
  return `The top fifth is ${topCount.toLocaleString()} of ${result.groups.length.toLocaleString()} distinct values ` +
    `(rounded up); their counts total ${topRecords.toLocaleString()} records (${percentage(topRecords, result.valid)} of nonblank records). ` +
    `At least 80% of nonblank records requires ${minimumGroups.toLocaleString()} highest-count values ` +
    `covering ${covered.toLocaleString()} records (${percentage(covered, result.valid)}). ` +
    (ties.length ? `A tie spans the ${ties.join(" and ")} cutoff${ties.length > 1 ? "s" : ""}; ` +
      "no tied value is designated as selected. " : "") +
    "These are counts of text values, not verified places, rates, causation, or predictions.";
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
    "Cumulative percentages follow the displayed value order; equal counts have no meaningful rank. " +
    "Counts are descriptive, not rates, causation, or predictions. Verify the field mapping.";
  const concentration = document.createElement("p");
  concentration.className = "help-text";
  concentration.textContent = concentrationSummary(result);
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `${result.definition.label} frequencies, ranked by count`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Value", "Records", "Percent of nonblank records", "Cumulative percent of nonblank records"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  let cumulative = 0;
  for (const group of result.groups.slice(0, MAX_GROUPS_SHOWN)) {
    cumulative += group.count;
    const row = body.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = group.value;
    row.append(name);
    row.insertCell().textContent = group.count.toLocaleString();
    row.insertCell().textContent = percentage(group.count, result.valid);
    row.insertCell().textContent = percentage(cumulative, result.valid);
  }
  container.replaceChildren(heading, summary, method, concentration, table);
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
