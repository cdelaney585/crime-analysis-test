import { localTimestamp } from "./temporal-profile.js";

function boundary(value) {
  const text = String(value ?? "").trim();
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(text)) return null;
  return localTimestamp(text, 0)?.getTime() ?? null;
}

export function compareBeforeAfter(records, values) {
  if (!Array.isArray(records) || records.length > 10000) {
    throw new Error("Narrow the applied working set to at most 10,000 records; no records are sampled.");
  }
  if (records.some((record) => !record || typeof record !== "object")) {
    throw new Error("An applied record is invalid; no result was used.");
  }
  const [beforeStart, beforeEnd, afterStart, afterEnd] = values.map(boundary);
  if ([beforeStart, beforeEnd, afterStart, afterEnd].some((value) => value === null)) {
    throw new Error("Enter all four valid UTC timestamps as YYYY-MM-DDTHH:MM:SSZ.");
  }
  if (beforeStart >= beforeEnd || afterStart >= afterEnd || beforeEnd > afterStart) {
    throw new Error("Periods must have positive duration and before must end no later than after starts.");
  }
  if (beforeEnd - beforeStart !== afterEnd - afterStart) {
    throw new Error("Before and after periods must have equal duration.");
  }
  const result = {
    total: records.length, before: 0, after: 0, outside: 0, missing: 0, invalid: 0,
    durationSeconds: (beforeEnd - beforeStart) / 1000
  };
  for (const record of records) {
    const value = record.incident_date;
    if (value == null || (typeof value === "string" && !value.trim())) {
      result.missing++;
      continue;
    }
    const time = typeof value === "string" ? localTimestamp(value, 0)?.getTime() : null;
    if (time == null) result.invalid++;
    else if (time >= beforeStart && time < beforeEnd) result.before++;
    else if (time >= afterStart && time < afterEnd) result.after++;
    else result.outside++;
  }
  result.difference = result.after - result.before;
  result.percentChange = result.before ? result.difference / result.before * 100 : null;
  return result;
}

export function initializeBeforeAfterWorkflow({ getSnapshot, beforeStart, beforeEnd, afterStart, afterEnd, runButton, status, results }) {
  const inputs = [beforeStart, beforeEnd, afterStart, afterEnd];
  let report = null;
  const invalidate = () => {
    report = null;
    results.replaceChildren();
    status.textContent = "Enter both UTC periods and compare the applied working set.";
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const input of inputs) {
    for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
      input.addEventListener(event, invalidate);
    }
  }
  runButton.addEventListener("click", () => {
    invalidate();
    try {
      const snapshot = getSnapshot();
      if (snapshot?.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
        throw new Error("No complete applied working set is available.");
      }
      if (!snapshot.mapping?.incidentDate) {
        throw new Error("Incident date has no mapped field. Choose a compatible field in Data source.");
      }
      const values = inputs.map((input) => String(input.value ?? "").trim());
      const counts = compareBeforeAfter(snapshot.records, values);
      const filters = snapshot.filters || {};
      const lines = [
        `Before [${values[0]}, ${values[1]}): ${counts.before.toLocaleString()} incidents.`,
        `After [${values[2]}, ${values[3]}): ${counts.after.toLocaleString()} incidents.`,
        `Equal duration: ${counts.durationSeconds.toLocaleString()} seconds each. Difference (after minus before): ${counts.difference.toLocaleString()}. Percent change: ${counts.percentChange === null ? "undefined (before count is zero)" : `${counts.percentChange.toFixed(1)}%`}.`,
        `Applied records: ${counts.total.toLocaleString()}; valid timestamps outside both periods: ${counts.outside.toLocaleString()}; missing/blank timestamps: ${counts.missing.toLocaleString()}; invalid timestamps: ${counts.invalid.toLocaleString()}.`,
        `Source: ${snapshot.sourceLabel || "Applied working set"}. Mapped date field: ${snapshot.mapping.incidentDate}. Applied filters: dates ${filters.start || "open"} to ${filters.end || "open"}, weekday ${filters.weekday || "all"} (browser-local), crime type ${filters.crime || "all"}, text ${filters.text || "none"}.`,
        `Applied browser-local time: ${filters.startTime && filters.endTime ? `${filters.startTime} to ${filters.endTime} (start inclusive, end exclusive${filters.startTime > filters.endTime ? "; crosses midnight" : ""})` : "all hours"}.`,
        "Weekday applies to each incident's local calendar day, including after midnight.",
        "Descriptive counts only, not rates, causation, impact, or predictions. Source coverage and completeness are not verified; zero does not establish no incidents occurred. Applied filters can exclude records in either period and active date, weekday, or time filters exclude missing or invalid dates. Source normalization can turn invalid dates into blanks, so missing and invalid counts describe normalized applied records, not necessarily original values."
      ];
      for (const line of lines) {
        const paragraph = document.createElement("p");
        paragraph.textContent = line;
        results.append(paragraph);
      }
      report = {
        revision: snapshot.revision, values, counts,
        sourceLabel: snapshot.sourceLabel || "Applied working set",
        mappedField: snapshot.mapping.incidentDate,
        createdAt: new Date().toISOString()
      };
      status.textContent = "Local descriptive comparison complete.";
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Comparison failed: ${error.message}`;
    }
  });
  invalidate();
  return {
    getReport() {
      const current = getSnapshot();
      return report && current?.status === "ready" && !current.incomplete &&
        current.revision === report.revision &&
        inputs.every((input, index) => String(input.value ?? "").trim() === report.values[index])
        ? report : null;
    }
  };
}
