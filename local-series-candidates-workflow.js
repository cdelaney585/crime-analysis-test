import { localSeriesCandidates } from "./local-series-candidates.js";
import { projectSyntheticCoordinates } from "./synthetic-projection.js";

const MAX_RECORDS = 250;
const MAX_TIME_SECONDS = 31_536_000;
const MAX_DISTANCE_METERS = 100_000;
const MAX_GROUP_ROWS = 50;
const MAX_SINGLETON_ROWS = 50;
const MAX_IDS_PER_GROUP = 25;
const INTRO = "Run local synthetic space-time candidates for the complete applied working set.";
const CHANGED = "Inputs or working set changed; previous results were discarded. Run again.";
const LIMITATIONS = [
  "Experimental synthetic-only descriptive candidates, not validated series, identity resolution, " +
    "relationship evidence, statistical significance, risk assessment, or prediction. " +
    "No geographic validity or vendor parity is established.",
  "WGS84 (EPSG:4326) coordinates are projected locally to WGS 84 / UTM zone 16N " +
    "(EPSG:32616, meters). Projected distances have distortion; coordinate bounds do not " +
    "establish geographic validity or planar suitability.",
  "Candidate groups are transitive connected components: two members of a group need not " +
    "directly satisfy either threshold. Qualifying pairs satisfy BOTH inclusive thresholds.",
  "Only the complete applied built-in synthetic working set is accepted; no records are sampled " +
    "or dropped by this workflow. Applied filters may already exclude records; underlying population " +
    "completeness is not verified. Synthetic provenance is a caller assertion, not authentication.",
  "All records remain local; this module has no network submission. The caller must supply local " +
    "projection modules through loadProjection; module loading itself is caller-controlled.",
  "Source IDs below are incident_id values, not inferred identities. Duplicate IDs are rejected; " +
    "valid simultaneous UTC timestamps, including equivalent spellings, are allowed.",
  `Display/report limits: ${MAX_GROUP_ROWS} group rows, ${MAX_IDS_PER_GROUP} source IDs per group, ` +
    `and ${MAX_SINGLETON_ROWS} singleton rows. Display omissions do not alter the calculation.`
];

function message(error) {
  return String(error?.message || "Unexpected error").slice(0, 1000)
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

function threshold(value, name, maximum) {
  if (typeof value !== "string" || value.length > 64 ||
      !/^(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())) {
    throw new Error(`${name} must be a positive finite decimal number, at most ${maximum}.`);
  }
  const number = Number(value);
  if (!Number.isFinite(number) || number <= 0 || number > maximum) {
    throw new Error(`${name} must be positive and at most ${maximum}.`);
  }
  return number;
}

function validateUtcTimestamp(value) {
  const match = typeof value === "string" &&
    /^(?!0000)(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?Z$/.exec(value);
  if (!match) throw new Error("Every event requires a valid UTC timestamp with seconds and at most six fractional digits.");
  const fraction = (match[7] || "").padEnd(6, "0");
  const milliseconds = `${value.slice(0, 19)}.${fraction.slice(0, 3)}Z`;
  const date = new Date(milliseconds);
  if (!Number.isFinite(date.getTime()) || date.toISOString() !== milliseconds) {
    throw new Error("Every event requires a valid UTC calendar date and time.");
  }
}

function readSnapshot(getSnapshot) {
  const snapshot = getSnapshot();
  if (!snapshot || snapshot.status !== "ready" || snapshot.incomplete !== false ||
      !Array.isArray(snapshot.records)) {
    throw new Error("No complete ready applied working set is available (incomplete must be false).");
  }
  if (snapshot.source !== "synthetic" || snapshot.itemId != null ||
      snapshot.sublayerId != null || snapshot.provenance != null) {
    throw new Error("Only the built-in synthetic dataset is accepted; portal data is not processed or sent.");
  }
  if (!Number.isSafeInteger(snapshot.revision) || snapshot.revision < 0) {
    throw new Error("The applied working set requires a nonnegative safe-integer revision.");
  }
  if (snapshot.records.length > MAX_RECORDS) {
    throw new Error("Apply filters to reduce the complete synthetic working set to 250 records or fewer; no records are sampled or dropped.");
  }
  const ids = new Set();
  const objectIds = new Set();
  // Copy only validated calculator/provenance inputs before the first asynchronous step.
  const records = Array.from(snapshot.records, record => {
    const id = record?.incident_id;
    if (typeof id !== "string" || !id || id.trim() !== id ||
        [...id].length > 128 || /[\u0000-\u001f\u007f-\u009f]/.test(id) || ids.has(id)) {
      throw new Error("Every incident_id must be unique, trimmed nonblank text of at most 128 characters without controls.");
    }
    if (!Number.isSafeInteger(record.OBJECTID) || record.OBJECTID <= 0 ||
        objectIds.has(record.OBJECTID)) {
      throw new Error("Every working-set OBJECTID must be a unique positive safe integer.");
    }
    if (record.source_object_id != null) {
      throw new Error("Portal source object IDs are not accepted as built-in synthetic records.");
    }
    validateUtcTimestamp(record.incident_date);
    if (!Number.isFinite(record.longitude) || record.longitude < -90 || record.longitude >= -84 ||
        !Number.isFinite(record.latitude) || record.latitude < 0 || record.latitude > 84) {
      throw new Error("Every event requires WGS84 coordinates within zone 16N bounds: -90 <= longitude < -84, 0 <= latitude <= 84.");
    }
    ids.add(id);
    objectIds.add(record.OBJECTID);
    return {
      OBJECTID: record.OBJECTID, incident_id: id, incident_date: record.incident_date,
      longitude: record.longitude, latitude: record.latitude
    };
  });
  return {
    revision: snapshot.revision, records,
    fingerprint: JSON.stringify([snapshot.revision, records])
  };
}

function reportContent(result, revision) {
  const groups = result.candidate_groups.slice(0, MAX_GROUP_ROWS);
  const singletons = result.unmatched_singletons.slice(0, MAX_SINGLETON_ROWS);
  const shownGroupIds = groups.reduce(
    (total, group) => total + Math.min(group.member_count, MAX_IDS_PER_GROUP), 0
  );
  const groupedRecords = result.input_counts.records - result.input_counts.unmatched_singletons;
  const counts = result.input_counts;
  return {
    caption: "Local synthetic transitive candidate groups (EPSG:32616 meters) and unmatched singletons",
    columns: ["Row type", "Transitive group (1-based)", "Members", "Qualifying pairs",
      "Source incident IDs (JSON list)", "Omitted source IDs in row"],
    rows: [
      ...groups.map(group => [
        "Candidate group", String(group.candidate_group_index + 1), String(group.member_count),
        String(group.qualifying_pair_count),
        JSON.stringify(group.source_record_ids.slice(0, MAX_IDS_PER_GROUP)),
        String(Math.max(0, group.member_count - MAX_IDS_PER_GROUP))
      ]),
      ...singletons.map(id => ["Unmatched singleton", "—", "1", "0", JSON.stringify([id]), "0"])
    ],
    notes: [
      `Built-in synthetic applied revision ${revision}: ${counts.records} complete records; ` +
        `${counts.qualifying_pairs} qualifying unordered pairs; ${counts.candidate_groups} candidate groups; ` +
        `${counts.unmatched_singletons} unmatched singletons. No sampling or record dropping.`,
      `Inclusive thresholds: absolute elapsed UTC seconds <= ${result.parameters.max_time_seconds}; ` +
        `projected planar Euclidean meters <= ${result.parameters.max_distance_meters}. ` +
        `Calculator bounds: 250 records, 31125 unordered pair checks, ${MAX_TIME_SECONDS} seconds, ` +
        `${MAX_DISTANCE_METERS} meters, 262144 input JSON UTF-16 code units and 1000000 output UTF-16 code units; ` +
        "exceeding a calculator cap fails without a partial result.",
      `Display omissions: ${counts.candidate_groups - groups.length} group rows; ` +
        `${groupedRecords - shownGroupIds} grouped source IDs (including omitted groups); ` +
        `${counts.unmatched_singletons - singletons.length} singleton rows/source IDs. ` +
        "Qualifying pair detail rows are not displayed or exported.",
      ...(counts.records === 0 ? ["Empty applied working set; no candidate groups or singletons."] :
        counts.candidate_groups === 0 ? ["No candidate groups; all applied records are unmatched singletons."] : []),
      ...LIMITATIONS,
      result.numeric_precision
    ]
  };
}

function renderContent(results, content, onSelect) {
  const document = results.ownerDocument;
  const paragraph = note => {
    const paragraph = document.createElement("p");
    paragraph.className = "help-text";
    paragraph.textContent = note;
    return paragraph;
  };
  const nodes = [...content.notes.slice(0, 3), LIMITATIONS[0]].map(paragraph);
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = content.caption;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const [index, label] of content.columns.entries()) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = index === 4 && onSelect ? "Source incident IDs (select to view incident)" : label;
    header.append(cell);
  }
  const body = table.createTBody();
  for (const values of content.rows) {
    const row = body.insertRow();
    values.forEach((value, index) => {
      const cell = document.createElement(index === 0 ? "th" : "td");
      if (index === 0) cell.scope = "row";
      if (index === 4 && onSelect) {
        JSON.parse(value).forEach((id, idIndex) => {
          if (idIndex) cell.append(document.createTextNode(", "));
          const button = document.createElement("button");
          button.type = "button";
          button.className = "narrative-result-link";
          button.textContent = id;
          button.setAttribute("aria-label", `View incident ${id}`);
          button.addEventListener("click", () => onSelect(id, button));
          cell.append(button);
        });
      } else {
        cell.textContent = value;
      }
      row.append(cell);
    });
  }
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "Method and limitations";
  details.append(summary, ...content.notes.slice(3)
    .filter(note => note !== LIMITATIONS[0]).map(paragraph));
  results.replaceChildren(...nodes, table, details);
}

/**
 * No record-submitting network API.
 * initializeLocalSeriesCandidatesWorkflow({
 *   getSnapshot, loadProjection, timeInput, distanceInput, runButton, status, results,
 *   selectIncident // optional (objectId, revision, isCurrent) => boolean | Promise<boolean>
 * }) -> { getReport() }.
 * Inputs are decimal seconds/meters within the calculator's positive bounds.
 * getSnapshot follows the app's ready synthetic snapshot contract (incomplete:
 * false, safe revision, incident_id, positive OBJECTID, incident_date, longitude,
 * latitude; no portal metadata). Caller must advance revision on working-set changes.
 * Valid simultaneous UTC instants are allowed. At most 250 applied records,
 * including empty/singleton sets; earlier filter exclusions are not sampling here.
 * loadProjection supplies local { Point, SpatialReference, projectOperator }.
 * getReport returns a detached generic renderSummaryReport-compatible report or
 * null; field is "space_time", with fieldLabel for the caller's field-label map.
 * Reads revalidate inputs, provenance and records
 * even without change events, clearing stale UI as well as the report.
 * Missing controls from older cached markup return an inert getReport; invalid
 * non-null controls/options throw. Valid initialization enables both inputs and
 * the run button, which may be shipped disabled in the markup.
 * Optional selection links pass only the validated OBJECTID, applied revision and
 * a freshness predicate to the caller's existing selection contract. The caller
 * must check isCurrent before applying asynchronous selection side effects.
 * Only a true return reports success; the generic report remains text-only.
 */
export function initializeLocalSeriesCandidatesWorkflow(options) {
  if (!options || typeof options !== "object" || Array.isArray(options)) {
    throw new Error("Local series candidates require a valid options object.");
  }
  const { getSnapshot, loadProjection, timeInput, distanceInput, runButton, status, results,
    selectIncident } = options;
  const controls = [timeInput, distanceInput, runButton, status, results];
  if (typeof getSnapshot !== "function" || typeof loadProjection !== "function" ||
      (selectIncident != null && typeof selectIncident !== "function") ||
      controls.some(control => control != null && (control.nodeType !== 1 ||
        typeof control.addEventListener !== "function")) ||
      (timeInput != null && !("value" in timeInput)) ||
      (distanceInput != null && !("value" in distanceInput)) ||
      (runButton != null && !("disabled" in runButton)) ||
      (results != null && typeof results.replaceChildren !== "function")) {
    throw new Error("Local series candidates require getSnapshot, loadProjection and explicit DOM controls.");
  }
  if (controls.some(control => control == null)) return { getReport: () => null };
  const inputs = [timeInput, distanceInput];
  let generation = 0;
  let activeRun = null;
  let completedRun = null;
  let report = null;
  let selectionAttempt = 0;
  const invalidate = (text = CHANGED) => {
    generation++;
    selectionAttempt++;
    completedRun = null;
    report = null;
    results.replaceChildren();
    status.textContent = text;
  };
  const current = run => {
    if (generation !== run.generation) return false;
    if (!controls.every(control => control.isConnected) ||
        !inputs.every((input, index) => input.value === run.values[index]) ||
        readSnapshot(getSnapshot).fingerprint !== run.fingerprint) {
      invalidate();
      return false;
    }
    return true;
  };
  const selectRecord = async (run, objectId, revision, button) => {
    if (completedRun !== run || generation !== run.generation) return;
    const attempt = ++selectionAttempt;
    const selectionIsCurrent = () => {
      if (attempt !== selectionAttempt || completedRun !== run || generation !== run.generation) return false;
      try {
        if (!current(run)) return false;
        if (!button.isConnected || !results.contains(button)) {
          invalidate("Incident controls changed or were removed; incident details were not opened. Run again.");
          return false;
        }
        return true;
      } catch (error) {
        invalidate(`Could not verify incident selection: ${message(error)}`);
        return false;
      }
    };
    if (!selectionIsCurrent()) return;
    status.textContent = "Opening incident details...";
    try {
      const opened = await selectIncident(objectId, revision, selectionIsCurrent);
      if (selectionIsCurrent()) {
        status.textContent = opened === true
          ? "Incident details opened."
          : "Selection changed or incident unavailable; incident details were not opened.";
      }
    } catch (error) {
      if (selectionIsCurrent()) status.textContent = `Incident details could not be opened: ${message(error)}`;
    }
  };
  const changed = () => invalidate();
  results.ownerDocument.addEventListener("working-set-changed", changed);
  for (const input of inputs) {
    for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
      input.addEventListener(event, changed);
    }
  }
  runButton.addEventListener("click", async event => {
    event.preventDefault();
    if (activeRun) return;
    invalidate("Preparing local projected synthetic candidates...");
    let run = null;
    try {
      const snapshot = readSnapshot(getSnapshot);
      const values = inputs.map(input => input.value);
      const maxTimeSeconds = threshold(values[0], "Time threshold (seconds)", MAX_TIME_SECONDS);
      const maxDistanceMeters = threshold(values[1], "Distance threshold (meters)", MAX_DISTANCE_METERS);
      run = { generation, values, fingerprint: snapshot.fingerprint };
      activeRun = run;
      runButton.disabled = true;
      const projected = await projectSyntheticCoordinates(snapshot.records, loadProjection);
      if (!current(run)) return;
      const records = projected.map((point, index) => ({
        source_record_id: snapshot.records[index].incident_id,
        timestamp: snapshot.records[index].incident_date, x: point.x, y: point.y
      }));
      const result = localSeriesCandidates(JSON.stringify(records), {
        synthetic: true, maxTimeSeconds, maxDistanceMeters, maxRecords: MAX_RECORDS
      });
      if (!current(run)) return;
      const content = reportContent(result, snapshot.revision);
      const objectIds = new Map(snapshot.records.map(record => [record.incident_id, record.OBJECTID]));
      renderContent(results, content, selectIncident
        ? (id, button) => selectRecord(run, objectIds.get(id), snapshot.revision, button)
        : null);
      report = {
        revision: snapshot.revision, field: "space_time",
        fieldLabel: "Incident UTC timestamps and EPSG:32616 meter distances (transitive groups)",
        sourceLabel: "Built-in synthetic dataset", createdAt: new Date().toISOString(), content
      };
      completedRun = run;
      status.textContent = "Local synthetic candidates completed; not validated series.";
    } catch (error) {
      if (!run || run.generation === generation) {
        invalidate(`Local synthetic candidates failed: ${message(error)}`);
      }
    } finally {
      if (activeRun === run) activeRun = null;
      runButton.disabled = !!activeRun;
    }
  });
  invalidate(INTRO);
  for (const control of [timeInput, distanceInput, runButton]) control.disabled = false;
  return {
    getReport() {
      try {
        const run = completedRun || activeRun;
        if (run && !current(run)) return null;
        return report ? JSON.parse(JSON.stringify(report)) : null;
      } catch (error) {
        invalidate(`Could not verify local synthetic candidates: ${message(error)}`);
        return null;
      }
    }
  };
}
