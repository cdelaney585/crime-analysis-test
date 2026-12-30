import { localTimestamp } from "./temporal-profile.js";
import { captureAnalysisResult } from "./analysis-report.js";

const MAX_RECORDS = 10000;
const MAX_TEXT_LENGTH = 50000;
const MAX_TOTAL_TEXT = 4000000;
const FIELDS = [
  { field: "incident_date", mapping: "incidentDate", label: "Incident date/time", type: "date" },
  { field: "crime_type", mapping: "crimeType", label: "Crime type", type: "text" },
  { field: "offense", mapping: "offense", label: "Offense description", type: "text" },
  { field: "district", mapping: "district", label: "District", type: "text" },
  { field: "location", mapping: "location", label: "Location text", type: "text" },
  { field: "mo", mapping: "mo", label: "M.O.", type: "text" },
  { field: "weapon", mapping: "weapon", label: "Weapon", type: "text" },
  { field: "victim_count", mapping: "victimCount", label: "Victim count", type: "number" },
  { field: "suspect_count", mapping: "suspectCount", label: "Suspect count", type: "number" }
];

export function summarizeLocalFields(snapshot) {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot) ||
      snapshot.status !== "ready" || snapshot.incomplete !== false ||
      !Number.isSafeInteger(snapshot.revision) || snapshot.revision < 0 ||
      !Array.isArray(snapshot.records)) {
    throw new Error("A complete ready snapshot with a nonnegative integer revision and records array is required.");
  }
  if (snapshot.records.length > MAX_RECORDS) {
    throw new Error("At most 10,000 applied records are allowed; no records are sampled or dropped.");
  }
  const fields = FIELDS.map(definition => {
    const source = snapshot.mapping?.[definition.mapping];
    if (source != null && typeof source !== "string") {
      throw new Error("Mapped field names must be strings or missing.");
    }
    const mapped = typeof source === "string" && source.trim() !== "";
    const uncertainty = snapshot.uncertainties?.[definition.mapping];
    return {
      field: definition.field, label: definition.label, mapped,
      source: mapped ? source : null,
      uncertainty: mapped && typeof uncertainty === "string" ? uncertainty : null,
      valid: mapped ? 0 : null, missing: mapped ? 0 : null,
      invalid: mapped ? 0 : null, unique: mapped ? 0 : null,
      validPercent: null
    };
  });
  const distinct = fields.map(() => new Set());
  let totalText = 0;
  for (const record of snapshot.records) {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      throw new Error("An applied record is invalid; no result was used.");
    }
    for (let i = 0; i < FIELDS.length; i++) {
      const result = fields[i];
      if (!result.mapped) continue;
      const value = record[FIELDS[i].field];
      if (typeof value === "string") {
        if (value.length > MAX_TEXT_LENGTH) {
          throw new Error("A mapped string value exceeds the inclusive limit of 50,000 UTF-16 code units per value.");
        }
        totalText += value.length;
        if (totalText > MAX_TOTAL_TEXT) {
          throw new Error("Combined mapped string values exceed the inclusive limit of 4,000,000 UTF-16 code units.");
        }
      }
      if (value == null || (typeof value === "string" && value.trim() === "")) {
        result.missing++;
        continue;
      }
      let normalized = null;
      if (FIELDS[i].type === "text" && typeof value === "string") {
        normalized = value.trim();
      } else if (FIELDS[i].type === "number" && typeof value === "number" &&
                 Number.isInteger(value) && value >= 0 && value <= 1000000000) {
        normalized = value;
      } else if (FIELDS[i].type === "date" && typeof value === "string") {
        const date = localTimestamp(value, 0);
        if (date) normalized = date.getTime();
      }
      if (normalized === null) {
        result.invalid++;
      } else {
        result.valid++;
        distinct[i].add(normalized);
      }
    }
  }
  fields.forEach((field, i) => {
    if (!field.mapped) return;
    field.unique = distinct[i].size;
    field.validPercent = snapshot.records.length ? field.valid * 100 / snapshot.records.length : null;
  });
  return { revision: snapshot.revision, total: snapshot.records.length, fields };
}

function renderSummary(results, summary, snapshot, sourceLabel) {
  const notes = [
    `Source: ${sourceLabel}. ${summary.total.toLocaleString()} applied rows; no sampling. ` +
      `Missing or invalid dates excluded by applied filters: ${Number.isSafeInteger(snapshot.excludedMissingDate) && snapshot.excludedMissingDate >= 0 ? snapshot.excludedMissingDate.toLocaleString() : "not reported"}.`,
    "Results describe applied rows, not case IDs, rates, or causal conclusions. Source coverage is not verified. " +
      "Source/date normalization can turn invalid dates into blanks; mapped fields may be uncertain and should be verified.",
    "Valid text is trimmed and case-sensitive; valid dates require strict ISO timestamps and are compared as milliseconds. " +
      "Valid counts are integers from 0 to 1,000,000,000 inclusive. Valid percentages use all applied rows and are unavailable for zero rows. " +
      "Limits are inclusive: 10,000 rows, 50,000 UTF-16 code units per mapped string value, and 4,000,000 combined UTF-16 code units across mapped string values, including date and count strings and whitespace."
  ].map(text => {
    const p = document.createElement("p");
    p.className = "help-text";
    p.textContent = text;
    return p;
  });
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = "Local data-quality summary of applied rows";
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Field", "Mapped source field", "Mapping uncertainty", "Valid", "Missing or blank", "Invalid", "Unique valid", "Valid % of applied rows"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const field of summary.fields) {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = field.label;
    row.append(heading);
    const values = field.mapped
      ? [field.source, field.uncertainty || "Not reported", field.valid.toLocaleString(),
        field.missing.toLocaleString(), field.invalid.toLocaleString(), field.unique.toLocaleString(),
        field.validPercent === null ? "Unavailable" :
          field.validPercent > 0 && field.validPercent < 0.05 ? "<0.1%" :
            field.validPercent < 100 && field.validPercent >= 99.95 ? ">99.9%" :
              `${field.validPercent.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`]
      : Array(7).fill("Not mapped");
    values.forEach(value => { row.insertCell().textContent = value; });
  }
  results.replaceChildren(...notes, table);
}

export function initializeLocalDataSummary({ getSnapshot, runButton, status, results }) {
  let report = null;
  const invalidate = () => {
    report = null;
    results.replaceChildren();
    status.textContent = "Run a local data-quality summary for the applied working set.";
  };
  document.addEventListener("working-set-changed", invalidate);
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      const summary = summarizeLocalFields(snapshot);
      const sourceLabel = snapshot.sourceLabel || "Applied working set";
      renderSummary(results, summary, snapshot, sourceLabel);
      report = {
        revision: snapshot.revision, field: "fields", sourceLabel,
        createdAt: new Date().toISOString(), content: captureAnalysisResult(results)
      };
      status.textContent = "Local data-quality summary completed for the applied working set.";
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Local data-quality summary failed: ${error.message}`;
    }
  });
  invalidate();
  return {
    getReport() {
      const current = getSnapshot();
      return report && current?.status === "ready" && current.incomplete === false &&
        Array.isArray(current.records) && current.revision === report.revision ? report : null;
    }
  };
}
