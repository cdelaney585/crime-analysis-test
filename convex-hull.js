const MAX_SELECTED = 10000;
const MAX_MERCATOR_LATITUDE = Math.atan(Math.sinh(Math.PI)) * 180 / Math.PI;

function safeError(error) {
  return String(error?.message || "Unexpected error")
    .replace(/https?:\/\/[^\s]+/gi, "[URL omitted]")
    .replace(/((?:token|access_token|code)\s*[=:]\s*)[^\s&,]+/gi, "$1[redacted]");
}

function selectedRecords(snapshot, ids) {
  if (snapshot?.status !== "ready" || snapshot.incomplete || !Array.isArray(snapshot.records)) {
    throw new Error("No complete applied working set is available.");
  }
  if (!Array.isArray(ids) || ids.length < 3 || ids.length > MAX_SELECTED) {
    throw new Error("Select 3 to 10,000 incidents in the applied feature table.");
  }
  const records = new Map(snapshot.records.map((record) => [record.OBJECTID, record]));
  if (records.size !== snapshot.records.length || new Set(ids).size !== ids.length ||
      ids.some((id) => !records.has(id))) {
    throw new Error("The selected incidents could not be verified in the applied working set.");
  }
  const selected = ids.map((id) => records.get(id));
  let minLongitude = Infinity;
  let maxLongitude = -Infinity;
  for (const record of selected) {
    if (!Number.isFinite(record.longitude) || record.longitude < -180 || record.longitude > 180 ||
        !Number.isFinite(record.latitude) || Math.abs(record.latitude) > MAX_MERCATOR_LATITUDE) {
      throw new Error("Every selected incident needs a valid point within the map's Web Mercator latitude range.");
    }
    minLongitude = Math.min(minLongitude, record.longitude);
    maxLongitude = Math.max(maxLongitude, record.longitude);
  }
  if (maxLongitude - minLongitude >= 180) {
    throw new Error("Selected longitudes span 180 degrees or more; this planar hull cannot represent that extent.");
  }
  return selected;
}

export async function buildConvexHull(records, loadOperator) {
  const { Multipoint, convexHullOperator } = await loadOperator();
  const points = new Multipoint({
    points: records.map((record) => [record.longitude, record.latitude]),
    spatialReference: { wkid: 4326 }
  });
  const hull = convexHullOperator.execute(points);
  if (hull?.type !== "polygon") {
    throw new Error("ArcGIS did not produce a polygon; locations may be coincident or collinear at its precision.");
  }
  if (hull.spatialReference?.wkid !== 4326 && hull.spatialReference?.latestWkid !== 4326) {
    throw new Error("ArcGIS returned a hull in an unexpected spatial reference.");
  }
  return hull;
}

export function initializeConvexHull({
  getSnapshot, getSelectedIds, selectionTarget, loadOperator, setMapHull,
  runButton, clearButton, status
}) {
  let generation = 0;
  let activeRun = null;
  let hasHull = false;
  const updateControls = () => {
    runButton.disabled = !!activeRun;
    clearButton.disabled = !hasHull;
  };
  const invalidate = (message) => {
    generation++;
    setMapHull(null);
    hasHull = false;
    status.textContent = message;
    updateControls();
  };
  document.addEventListener("working-set-changed", () =>
    invalidate("The working set changed; select incidents and create a new hull."));
  selectionTarget.addEventListener("arcgisSelectionChange", () =>
    invalidate("The selection changed; create a new hull."));
  clearButton.addEventListener("click", () => invalidate("Temporary hull removed."));
  runButton.addEventListener("click", async () => {
    if (activeRun) return;
    invalidate("Preparing the selected incidents...");
    let snapshot;
    let ids;
    let records;
    try {
      snapshot = getSnapshot();
      ids = getSelectedIds();
      records = selectedRecords(snapshot, ids);
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    const run = { revision: snapshot.revision, generation, ids: new Set(ids) };
    const isCurrent = () => {
      const current = getSnapshot();
      const selected = getSelectedIds();
      return current?.status === "ready" && !current.incomplete && current.revision === run.revision &&
        generation === run.generation && Array.isArray(selected) && selected.length === run.ids.size &&
        selected.every((id) => run.ids.has(id));
    };
    activeRun = run;
    updateControls();
    status.textContent = "Creating the planar convex hull locally...";
    try {
      const hull = await buildConvexHull(records, loadOperator);
      if (!isCurrent()) {
        status.textContent = "The selection or working set changed; the hull was discarded.";
        return;
      }
      setMapHull(hull);
      hasHull = true;
      status.textContent = `Temporary hull created from ${records.length.toLocaleString()} selected incidents ` +
        `in ${snapshot.sourceLabel || "the applied working set"}. ` +
        "It is planar in WGS 84 longitude/latitude, not a hot spot, risk area, or forecast.";
    } catch (error) {
      status.textContent = isCurrent()
        ? `Convex hull could not be created: ${safeError(error)}`
        : "The selection or working set changed; the hull was discarded.";
    } finally {
      if (activeRun === run) activeRun = null;
      updateControls();
    }
  });
  invalidate("Select incidents in the feature table to create a temporary hull.");
}
