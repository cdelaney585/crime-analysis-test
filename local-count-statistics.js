import { renderResult } from "./descriptive-statistics-workflow.js";
import { captureAnalysisResult } from "./analysis-report.js";

const FIELDS = {
  victim_count: { mapping: "victimCount", label: "victim count" },
  suspect_count: { mapping: "suspectCount", label: "suspect count" }
};
const MAX_RECORDS = 10000;
const MAX_COUNT = 1000000000;
const METRICS = [
  "sum", "minimum", "maximum", "range", "mean", "median",
  "first_quartile", "third_quartile", "interquartile_range",
  "sample_variance", "sample_standard_deviation"
];

export function localCountStatistics(records, field) {
  if (!Object.hasOwn(FIELDS, field)) throw new Error("Choose a supported count field.");
  if (!Array.isArray(records) || records.length > MAX_RECORDS) {
    throw new Error("The applied working set must contain at most 10,000 records.");
  }
  const values = [];
  let missing = 0;
  let invalid = 0;
  for (const record of records) {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      invalid++;
      continue;
    }
    const value = record[field];
    if (value == null || (typeof value === "string" && !value.trim())) missing++;
    else if (typeof value !== "number" || !Number.isInteger(value) || value < 0 || value > MAX_COUNT) invalid++;
    else values.push(value);
  }
  values.sort((a, b) => a - b);
  const count = values.length;
  const metrics = Object.fromEntries(METRICS.map((name) => [name, null]));
  if (count) {
    const quantile = (fraction) => {
      const position = (count - 1) * fraction;
      const lower = Math.floor(position);
      const weight = position - lower;
      return weight ? values[lower] * (1 - weight) + values[lower + 1] * weight : values[lower];
    };
    const sum = values.reduce((total, value) => total + value, 0);
    const mean = sum / count;
    const first = quantile(0.25);
    const third = quantile(0.75);
    Object.assign(metrics, {
      sum, minimum: values[0], maximum: values[count - 1],
      range: values[count - 1] - values[0], mean, median: quantile(0.5),
      first_quartile: first, third_quartile: third, interquartile_range: third - first
    });
    if (count >= 2) {
      // Compensated summation limits rounding of large squared deviations.
      let squaredSum = 0;
      let compensation = 0;
      for (const value of values) {
        const adjusted = (value - mean) ** 2 - compensation;
        const next = squaredSum + adjusted;
        compensation = (next - squaredSum) - adjusted;
        squaredSum = next;
      }
      const variance = squaredSum / (count - 1);
      metrics.sample_variance = variance;
      metrics.sample_standard_deviation = Math.sqrt(variance);
    }
  }
  return {
    attribute: field, total_records: records.length, valid_count: count,
    missing_count: missing, invalid_count: invalid, metrics
  };
}

export function initializeLocalCountStatistics({ getSnapshot, fieldInput, runButton, status, results }) {
  let report = null;
  const invalidate = () => {
    report = null;
    results.replaceChildren();
    status.textContent = "Run local count statistics for the applied working set.";
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const event of ["change", "calciteSelectChange"]) fieldInput.addEventListener(event, invalidate);
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      if (snapshot?.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      const field = fieldInput.value;
      if (!Object.hasOwn(FIELDS, field)) throw new Error("Choose a supported count field.");
      const mappedField = snapshot.mapping?.[FIELDS[field].mapping];
      if (!mappedField) throw new Error("The selected count field is not mapped. Choose a compatible field in Data source.");
      const result = localCountStatistics(snapshot.records, field);
      renderResult(results, result, FIELDS[field].label);
      const note = document.createElement("p");
      note.className = "help-text";
      note.textContent = `Source: ${snapshot.sourceLabel || "Applied working set"}. Mapped field: ${mappedField}. ` +
        "Valid values are whole numbers from 0 to 1,000,000,000. These descriptive counts are not rates, causation, or predictions.";
      results.append(note);
      report = {
        revision: snapshot.revision, field, sourceLabel: snapshot.sourceLabel || "Applied working set",
        createdAt: new Date().toISOString(), content: captureAnalysisResult(results)
      };
      status.textContent = "Local count statistics completed for the applied working set.";
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Local count statistics failed: ${error.message}`;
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
