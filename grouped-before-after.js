import { compareBeforeAfter } from "./before-after-workflow.js";
import { calculateFrequencies } from "./frequency-table.js";
import { captureAnalysisResult } from "./analysis-report.js";

const DISPLAY_LIMIT = 200;

export function compareGroupedBeforeAfter(snapshot, field, values) {
  const frequency = calculateFrequencies(snapshot, field);
  if (!snapshot.mapping?.incidentDate) {
    throw new Error("Incident date has no mapped field. Choose a compatible field in Data source.");
  }
  if (!Array.isArray(values) || values.length !== 4) {
    throw new Error("Enter all four valid UTC timestamps as YYYY-MM-DDTHH:MM:SSZ.");
  }
  const counts = compareBeforeAfter(snapshot.records, values);
  const recordsByGroup = new Map(frequency.groups.map(({ value }) => [value, []]));
  const ungroupedRecords = [];
  for (const record of snapshot.records) {
    const value = record[field];
    if (value == null || !value.trim()) ungroupedRecords.push(record);
    else recordsByGroup.get(value.trim()).push(record);
  }
  const ungrouped = compareBeforeAfter(ungroupedRecords, values);
  const groups = Array.from(recordsByGroup, ([value, records]) => {
    const result = compareBeforeAfter(records, values);
    return { value, before: result.before, after: result.after, difference: result.difference };
  }).sort((a, b) => (b.before + b.after) - (a.before + a.after) ||
    (a.value < b.value ? -1 : a.value > b.value ? 1 : 0));
  const shown = groups.slice(0, DISPLAY_LIMIT);
  const other = groups.slice(DISPLAY_LIMIT).reduce((sum, group) => {
    sum.before += group.before;
    sum.after += group.after;
    return sum;
  }, { before: 0, after: 0 });
  const included = shown.reduce((sum, group) => {
    sum.before += group.before;
    sum.after += group.after;
    return sum;
  }, { before: 0, after: 0 });
  const tieAtCutoff = groups.length > DISPLAY_LIMIT &&
    groups[DISPLAY_LIMIT - 1].before + groups[DISPLAY_LIMIT - 1].after ===
    groups[DISPLAY_LIMIT].before + groups[DISPLAY_LIMIT].after;
  return {
    definition: frequency.definition, mappedField: frequency.mappedField,
    mappedDateField: snapshot.mapping.incidentDate, counts, groups, ungrouped,
    included, other, tieAtCutoff
  };
}

function renderResults(container, result, snapshot, values) {
  const { counts, groups, ungrouped, included, other } = result;
  const filters = snapshot.filters || {};
  const lines = [
    `Source: ${snapshot.sourceLabel || "Applied working set"}. Group: ${result.definition.label}; mapped group field: ${result.mappedField}. Mapped date field: ${result.mappedDateField}.`,
    `UTC before [${values[0].trim()}, ${values[1].trim()}); after [${values[2].trim()}, ${values[3].trim()}). Each period is ${counts.durationSeconds.toLocaleString()} seconds; starts are inclusive and ends exclusive.`,
    `Applied records: ${counts.total.toLocaleString()}; before: ${counts.before.toLocaleString()}; after: ${counts.after.toLocaleString()}; outside both periods: ${counts.outside.toLocaleString()}; missing or blank dates: ${counts.missing.toLocaleString()}; invalid dates: ${counts.invalid.toLocaleString()}.`,
    `Missing or blank group values: ${ungrouped.total.toLocaleString()} applied records, including ${ungrouped.before.toLocaleString()} before and ${ungrouped.after.toLocaleString()} after. Displayed groups include ${included.before.toLocaleString()} before and ${included.after.toLocaleString()} after; other, undisplayed groups include ${other.before.toLocaleString()} before and ${other.after.toLocaleString()} after.`,
    `${groups.length.toLocaleString()} distinct nonblank groups; showing ${Math.min(groups.length, DISPLAY_LIMIT).toLocaleString()}, ordered by combined before and after counts descending, then group text.` +
      (result.tieAtCutoff ? " A tie spans the display cutoff; some tied groups are not shown." : ""),
    `Applied browser-local date filters: ${filters.start || "open"} to ${filters.end || "open"} (inclusive calendar days); weekday: ${filters.weekday || "all"} (each incident's local calendar day); time: ${filters.startTime && filters.endTime ? `${filters.startTime} to ${filters.endTime} (start inclusive, end exclusive${filters.startTime > filters.endTime ? "; crosses midnight" : ""})` : "all hours"}. Browser time zone at filter application: ${filters.browserTimeZone || "Not reported by browser"}. Crime type: ${filters.crime || "all"}; text: ${filters.text || "none"}.`,
    `Applied filters may exclude records before this analysis. Missing or invalid dates excluded by those filters among otherwise matching records: ${Number.isSafeInteger(snapshot.excludedMissingDate) && snapshot.excludedMissingDate >= 0 ? snapshot.excludedMissingDate.toLocaleString() : "not reported"}.`,
    "Values are trimmed and grouped case-sensitively. Location text is not a verified address. These descriptive counts are not rates, causation, geography, impact, or predictions. Zero counts do not establish that no incidents occurred; source coverage and completeness are not verified. Portal normalization can turn invalid dates into missing values; date exclusions describe the applied records."
  ];
  const heading = document.createElement("h3");
  heading.textContent = "Grouped before/after counts";
  const paragraphs = lines.map((line) => {
    const paragraph = document.createElement("p");
    paragraph.textContent = line;
    return paragraph;
  });
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `${result.definition.label} grouped before/after counts`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Group", "Before", "After", "Difference (after minus before)"]) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const group of groups.slice(0, DISPLAY_LIMIT)) {
    const row = body.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = group.value;
    row.append(name);
    for (const count of [group.before, group.after, group.difference]) {
      row.insertCell().textContent = count.toLocaleString();
    }
  }
  container.replaceChildren(heading, ...paragraphs, table);
}

export function initializeGroupedBeforeAfter({
  getSnapshot, fieldInput, beforeStart, beforeEnd, afterStart, afterEnd, runButton, status, results
}) {
  const inputs = [beforeStart, beforeEnd, afterStart, afterEnd];
  let report = null;
  const invalidate = () => {
    report = null;
    results.replaceChildren();
    status.textContent = "Inputs or applied working set changed; run the grouped comparison.";
  };
  document.addEventListener("working-set-changed", invalidate);
  for (const input of [fieldInput, ...inputs]) {
    for (const event of ["input", "change", "calciteInputInput", "calciteInputChange", "calciteSelectChange"]) {
      input.addEventListener(event, invalidate);
    }
  }
  runButton.addEventListener("click", () => {
    report = null;
    results.replaceChildren();
    try {
      const snapshot = getSnapshot();
      const field = String(fieldInput.value ?? "");
      const values = inputs.map((input) => String(input.value ?? ""));
      if (snapshot?.revision == null) throw new Error("The applied working set has no revision.");
      const result = compareGroupedBeforeAfter(snapshot, field, values);
      renderResults(results, result, snapshot, values);
      report = {
        revision: snapshot.revision, field, values, counts: result.counts,
        sourceLabel: snapshot.sourceLabel || "Applied working set",
        createdAt: new Date().toISOString(), content: captureAnalysisResult(results)
      };
      status.textContent = "Grouped before/after comparison completed for the applied working set.";
    } catch (error) {
      results.replaceChildren();
      status.textContent = `Grouped comparison failed: ${error.message}`;
    }
  });
  invalidate();
  return {
    getReport() {
      const current = getSnapshot();
      return report && current?.status === "ready" && !current.incomplete &&
        Array.isArray(current.records) && current.revision === report.revision &&
        String(fieldInput.value ?? "") === report.field &&
        inputs.every((input, index) => String(input.value ?? "") === report.values[index])
        ? report : null;
    }
  };
}
