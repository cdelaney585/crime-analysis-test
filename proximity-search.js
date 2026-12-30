const MAX_RECORDS = 10000;
const MAX_RESULTS = 200;
const MAX_DISTANCE_METERS = 20100000;

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

function validSnapshot(snapshot) {
  return snapshot?.status === "ready" && !snapshot.incomplete && Array.isArray(snapshot.records);
}

function incidentLabel(record) {
  const label = String(record.incident_id ?? "");
  return label.trim() ? label : "(no incident ID)";
}

export async function findNearbyRecords(records, originId, radius, loadGeodetic, isCurrent) {
  if (!Array.isArray(records) || records.length > MAX_RECORDS) {
    throw new Error("Narrow the applied working set to at most 10,000 records; no records are sampled or dropped.");
  }
  if (!Number.isFinite(radius) || radius < 0 || radius > MAX_DISTANCE_METERS) {
    throw new Error("Enter a decimal distance from 0 to 20,100,000 meters, without an exponent.");
  }
  const ids = new Set();
  for (const record of records) {
    if (!Number.isSafeInteger(record?.OBJECTID) || ids.has(record.OBJECTID) ||
        !Number.isFinite(record.longitude) || record.longitude < -180 || record.longitude > 180 ||
        !Number.isFinite(record.latitude) || record.latitude < -90 || record.latitude > 90) {
      throw new Error("Every applied record must have a unique object ID and valid WGS 84 point coordinates.");
    }
    ids.add(record.OBJECTID);
  }
  const origin = records.find((record) => record.OBJECTID === originId);
  if (!origin) throw new Error("The selected origin is not in the applied working set.");
  const { Point, geodeticDistanceOperator } = await loadGeodetic();
  if (!isCurrent()) return null;
  if (!geodeticDistanceOperator.isLoaded()) await geodeticDistanceOperator.load();
  if (!isCurrent()) return null;
  const makePoint = (record) => new Point({
    longitude: record.longitude,
    latitude: record.latitude,
    spatialReference: { wkid: 4326 }
  });
  const originPoint = makePoint(origin);
  const matches = [];
  for (let index = 0; index < records.length; index++) {
    if (index && index % 100 === 0) {
      await new Promise((resolve) => setTimeout(resolve, 0));
      if (!isCurrent()) return null;
    }
    const record = records[index];
    if (record.OBJECTID === originId) continue;
    const distance = geodeticDistanceOperator.execute(originPoint, makePoint(record),
      { unit: "meters", curveType: "geodesic" });
    if (!Number.isFinite(distance) || distance < 0) {
      throw new Error("ArcGIS could not calculate every distance; no results were used.");
    }
    if (distance <= radius) matches.push({ record, distance });
  }
  matches.sort((a, b) => a.distance - b.distance || a.record.OBJECTID - b.record.OBJECTID);
  return { origin, matches };
}

function renderResults(container, result, radius, revision, isCurrent, selectIncident, status) {
  const summary = document.createElement("p");
  summary.className = "help-text";
  summary.textContent = `${result.matches.length.toLocaleString()} other incidents within ${radius.toLocaleString()} meters ` +
    `of working-set ID ${result.origin.OBJECTID}. Showing the nearest ${Math.min(result.matches.length, MAX_RESULTS)}. ` +
    "Distances are geodesic; the origin is excluded. Proximity does not establish a relationship or causation.";
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = "Nearby incidents in the applied working set";
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const label of ["Incident ID", "Working-set ID", "Distance (meters)"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const { record, distance } of result.matches.slice(0, MAX_RESULTS)) {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    const button = document.createElement("button");
    button.className = "narrative-result-link";
    button.type = "button";
    button.textContent = incidentLabel(record);
    button.setAttribute("aria-label", `Open incident ${button.textContent}, working-set ID ${record.OBJECTID}`);
    button.addEventListener("click", async () => {
      if (!isCurrent()) return;
      try {
        await selectIncident(record.OBJECTID, revision, isCurrent);
      } catch (error) {
        if (isCurrent()) status.textContent = `The incident could not be opened: ${safeError(error)}`;
      }
    });
    heading.append(button);
    row.append(heading);
    row.insertCell().textContent = String(record.OBJECTID);
    row.insertCell().textContent = distance.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  container.replaceChildren(summary, table);
}

export function initializeProximitySearch({
  getSnapshot, isSnapshotCurrent, getSelectedIds, selectIncident, loadGeodetic,
  originButton, runButton, distanceInput, originStatus, status, results
}) {
  let origin = null;
  let generation = 0;
  let activeRun = null;
  const updateControls = () => { runButton.disabled = !origin || !!activeRun; };
  const clearResults = () => {
    generation++;
    results.replaceChildren();
  };
  const invalidateWorkingSet = () => {
    origin = null;
    clearResults();
    originStatus.textContent = "Select one incident in the map or feature table, then use it as the origin.";
    status.textContent = "Search uses only the applied working set.";
    updateControls();
  };
  document.addEventListener("working-set-changed", invalidateWorkingSet);
  for (const event of ["input", "change", "calciteInputInput", "calciteInputChange"]) {
    distanceInput.addEventListener(event, () => {
      clearResults();
      status.textContent = "Distance changed; run the search again.";
    });
  }
  originButton.addEventListener("click", () => {
    origin = null;
    clearResults();
    const snapshot = getSnapshot();
    const ids = getSelectedIds();
    if (!validSnapshot(snapshot)) {
      originStatus.textContent = "No complete applied working set is available.";
    } else if (!Array.isArray(ids) || ids.length !== 1) {
      originStatus.textContent = "Select exactly one incident in the map or feature table.";
    } else {
      const selected = snapshot.records.filter((record) => record.OBJECTID === ids[0]);
      if (selected.length !== 1) {
        originStatus.textContent = "The selected incident is not uniquely available in the applied working set.";
      } else {
        origin = { id: ids[0], revision: snapshot.revision };
        originStatus.textContent = `Origin: ${incidentLabel(selected[0])} (working-set ID ${ids[0]}).`;
      }
    }
    status.textContent = "Search uses only the applied working set.";
    updateControls();
  });
  runButton.addEventListener("click", async () => {
    if (!origin || activeRun) return;
    clearResults();
    const snapshot = getSnapshot();
    if (!validSnapshot(snapshot) || snapshot.revision !== origin.revision) {
      invalidateWorkingSet();
      return;
    }
    const text = String(distanceInput.value ?? "").trim();
    if (!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(text)) {
      status.textContent = "Enter a decimal distance from 0 to 20,100,000 meters, without an exponent.";
      return;
    }
    const radius = Number(text);
    const run = { revision: snapshot.revision, generation, distanceText: distanceInput.value };
    const isCurrent = () => isSnapshotCurrent(run.revision) &&
      generation === run.generation && distanceInput.value === run.distanceText;
    activeRun = run;
    updateControls();
    status.textContent = "Calculating geodesic distances locally...";
    try {
      const result = await findNearbyRecords(snapshot.records, origin.id, radius, loadGeodetic, isCurrent);
      if (!isCurrent() || !result) return;
      renderResults(results, result, radius, run.revision, isCurrent, selectIncident, status);
      status.textContent = "Proximity search completed for the applied working set.";
    } catch (error) {
      if (isCurrent()) {
        results.replaceChildren();
        status.textContent = `Proximity search failed: ${safeError(error)}`;
      }
    } finally {
      if (activeRun === run) activeRun = null;
      updateControls();
    }
  });
  invalidateWorkingSet();
}
