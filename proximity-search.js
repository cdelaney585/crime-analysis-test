const MAX_RECORDS = 10000;
const MAX_RESULTS = 200;
const MAX_DISTANCE_METERS = 20100000;
const MAX_TIME_HOURS = 90000000;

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

function timestampMilliseconds(value) {
  if (typeof value !== "string" ||
      !/^(?!0000)\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(value)) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) || date.toISOString() !== value ? null : date.getTime();
}

function formatDistanceOrHours(value) {
  const options = { maximumFractionDigits: 2 };
  return value > 0 && value < 0.005 ? `<${(0.01).toLocaleString(undefined, options)}` :
    value.toLocaleString(undefined, options);
}

export async function findNearbyRecords(records, originId, radius, maxTimeHours, direction, loadGeodetic, isCurrent) {
  if (!Array.isArray(records) || records.length > MAX_RECORDS) {
    throw new Error("Narrow the applied working set to at most 10,000 records; no records are sampled or dropped.");
  }
  if (!Number.isFinite(radius) || radius < 0 || radius > MAX_DISTANCE_METERS) {
    throw new Error("Enter a decimal distance from 0 to 20,100,000 meters, without an exponent.");
  }
  if (maxTimeHours !== null && (!Number.isFinite(maxTimeHours) || maxTimeHours < 0 ||
      maxTimeHours > MAX_TIME_HOURS)) {
    throw new Error("Enter a time difference from 0 to 90,000,000 hours, or leave it blank.");
  }
  if (!["either", "before", "after"].includes(direction)) {
    throw new Error("Choose a supported time direction.");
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
  const timeFiltered = maxTimeHours !== null || direction !== "either";
  const originTime = timeFiltered ? timestampMilliseconds(origin.incident_date) : null;
  if (timeFiltered && originTime === null) {
    throw new Error("The origin needs a valid timestamp when a time filter is specified.");
  }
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
  let excludedTimestamps = 0;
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
    if (distance > radius) continue;
    let timeDifferenceHours = null;
    if (timeFiltered) {
      const time = timestampMilliseconds(record.incident_date);
      if (time === null) {
        excludedTimestamps++;
        continue;
      }
      const signedDifference = time - originTime;
      if ((direction === "before" && signedDifference > 0) ||
          (direction === "after" && signedDifference < 0)) continue;
      const difference = Math.abs(signedDifference);
      if (maxTimeHours !== null && difference > maxTimeHours * 3600000) continue;
      timeDifferenceHours = difference / 3600000;
    }
    matches.push({ record, distance, timeDifferenceHours });
  }
  matches.sort((a, b) => a.distance - b.distance || a.record.OBJECTID - b.record.OBJECTID);
  return { origin, matches, excludedTimestamps };
}

function renderResults(container, result, radius, maxTimeHours, direction, revision, isCurrent, selectIncident, status) {
  const summary = document.createElement("p");
  summary.className = "help-text";
  const timeFiltered = maxTimeHours !== null || direction !== "either";
  const directionText = direction === "before" ? "At or before the origin; " :
    direction === "after" ? "At or after the origin; " : "";
  summary.textContent = `${result.matches.length.toLocaleString()} other ${result.matches.length === 1 ? "incident" : "incidents"} within ${radius} meters ` +
    `of working-set ID ${result.origin.OBJECTID}. Showing the nearest ${Math.min(result.matches.length, MAX_RESULTS)}. ` +
    "Distances are geodesic; the origin is excluded. Values are rounded for display; filters use unrounded values. " +
    (!timeFiltered ? "No time filter was applied. " :
      directionText + (maxTimeHours === null ? "No maximum UTC time difference; " :
        `Absolute UTC time difference is at most ${maxTimeHours} hours; `) +
      `${result.excludedTimestamps.toLocaleString()} spatial ${result.excludedTimestamps === 1 ? "match was" : "matches were"} ` +
      "excluded for missing or invalid timestamps. ") +
    "Proximity does not establish a relationship or causation.";
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = "Nearby incidents in the applied working set";
  table.append(caption);
  const header = table.createTHead().insertRow();
  const labels = ["Incident ID", "Working-set ID", "Distance (meters)"];
  if (timeFiltered) labels.push("Absolute time difference (hours)");
  for (const label of labels) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    header.append(th);
  }
  const body = table.createTBody();
  for (const { record, distance, timeDifferenceHours } of result.matches.slice(0, MAX_RESULTS)) {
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
    row.insertCell().textContent = formatDistanceOrHours(distance);
    if (timeFiltered) {
      row.insertCell().textContent = formatDistanceOrHours(timeDifferenceHours);
    }
  }
  container.replaceChildren(summary, table);
}

export function initializeProximitySearch({
  getSnapshot, isSnapshotCurrent, getSelectedIds, selectIncident, loadGeodetic,
  setMapResults, originButton, runButton, mapButton, distanceInput, timeInput, directionInput, originStatus, status, results
}) {
  let origin = null;
  let generation = 0;
  let activeRun = null;
  let completed = null;
  let mapVisible = false;
  const updateControls = () => {
    runButton.disabled = !origin || !!activeRun;
    mapButton.disabled = !completed || !!activeRun;
  };
  const clearResults = () => {
    generation++;
    completed = null;
    mapVisible = false;
    setMapResults(null);
    mapButton.textContent = "Show results on map";
    results.replaceChildren();
    updateControls();
  };
  const invalidateWorkingSet = () => {
    origin = null;
    clearResults();
    originStatus.textContent = "Select one incident in the map or feature table, then use it as the origin.";
    status.textContent = "Search uses only the applied working set.";
    updateControls();
  };
  document.addEventListener("working-set-changed", invalidateWorkingSet);
  for (const input of [distanceInput, timeInput, directionInput]) {
    for (const event of ["input", "change", "calciteInputInput", "calciteInputChange", "calciteSelectChange"]) {
      input.addEventListener(event, () => {
        clearResults();
        status.textContent = "Search options changed; run the search again.";
      });
    }
  }
  mapButton.addEventListener("click", () => {
    if (!completed || !completed.isCurrent()) {
      clearResults();
      status.textContent = "The search is no longer current; run it again.";
      return;
    }
    try {
      if (mapVisible) {
        setMapResults(null);
        mapVisible = false;
        mapButton.textContent = "Show results on map";
        status.textContent = "Temporary proximity markers removed.";
      } else {
        setMapResults({
          origin: completed.result.origin,
          matches: completed.result.matches.slice(0, MAX_RESULTS)
        });
        mapVisible = true;
        mapButton.textContent = "Hide results on map";
        status.textContent = "Showing the origin and displayed matches on the map. Zoom to the search area if needed.";
      }
    } catch (error) {
      status.textContent = `Proximity markers could not be updated: ${safeError(error)}`;
    }
  });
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
    const timeText = String(timeInput.value ?? "").trim();
    if (timeText && !/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(timeText)) {
      status.textContent = "Enter a decimal time difference from 0 to 90,000,000 hours, or leave it blank.";
      return;
    }
    const maxTimeHours = timeText ? Number(timeText) : null;
    const direction = directionInput.value;
    const run = {
      revision: snapshot.revision, generation,
      distanceText: distanceInput.value, timeText: timeInput.value, direction
    };
    const isCurrent = () => isSnapshotCurrent(run.revision) &&
      generation === run.generation && distanceInput.value === run.distanceText &&
      timeInput.value === run.timeText && directionInput.value === run.direction;
    activeRun = run;
    updateControls();
    status.textContent = "Calculating geodesic distances locally...";
    try {
      const result = await findNearbyRecords(snapshot.records, origin.id, radius, maxTimeHours, direction, loadGeodetic, isCurrent);
      if (!isCurrent() || !result) return;
      renderResults(results, result, radius, maxTimeHours, direction, run.revision, isCurrent, selectIncident, status);
      completed = { result, isCurrent };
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
