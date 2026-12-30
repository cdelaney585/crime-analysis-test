import { appConfig } from "./config.js";
import { initializeTemporalWorkflow } from "./temporal-workflow.js";
import { initializeLocalTemporalWorkflow } from "./local-temporal-workflow.js";
import { initializeLocalDailyTrend } from "./local-daily-trend-workflow.js";
import { initializeLocalSyntheticGridWorkflow } from "./local-synthetic-grid-workflow.js";
import { initializeLocalSeriesCandidatesWorkflow } from "./local-series-candidates-workflow.js";
import { initializeBeforeAfterWorkflow } from "./before-after-workflow.js";
import { initializeGroupedBeforeAfter } from "./grouped-before-after.js";
import { initializeAoristicWorkflow } from "./aoristic-workflow.js";
import { initializeConcentrationWorkflow } from "./concentration-80-20-workflow.js";
import { initializeDescriptiveStatisticsWorkflow } from "./descriptive-statistics-workflow.js";
import { initializeLocalCountStatistics } from "./local-count-statistics.js";
import { initializeLocalDataSummary } from "./local-data-summary.js";
import { initializeNarrativeSearchWorkflow } from "./narrative-search-workflow.js";
import { initializeLocalLexiconWorkflow } from "./local-lexicon-workflow.js?v=exclusions-1";
import { initializeLocalRegexWorkflow } from "./local-regex-workflow.js";
import { initializeNearRepeatWorkflow } from "./near-repeat-workflow.js";
import { initializeProximitySearch } from "./proximity-search.js";
import { initializeConvexHull } from "./convex-hull.js";
import { initializeFrequencyTable } from "./frequency-table.js";
import { localTimeRange, matchesLocalTime } from "./local-time-filter.js";
import { localLocationTextProfile, normalizeLocationText } from "./local-location-profile.js";

const $arcgisReady = new Promise((resolve) => {
  if (window.$arcgis) resolve(window.$arcgis);
  else window.addEventListener("load", () => resolve(window.$arcgis));
});

let mapElement;
let view;
let Graphic;
let Point;
let FeatureLayer;
let GraphicsLayer;
let PopupTemplate;
let SimpleMarkerSymbol;
let HeatmapRenderer;
let SimpleRenderer;
let identityManager;
let OAuthInfo;
let syntheticRecords = [];
let syntheticLayer;
let activeFeatureLayer;
let sketchLayer;
let proximityLayer;
let hullLayer;
let selectionRequest = 0;
let signedInCredential = null;
let workingSetRequest = 0;
let workingSet = null;
let sourceRevision = 0;
let mappingState = null;
let appliedRecords = [];
let appliedFilters = null;
let appliedExcludedMissingDate = 0;
let workingStatus = "loading";
let snapshotRevision = 0;
let getTemporalReport = () => null;
let getLocalTemporalReport = () => null;
let getLocalDailyTrendReport = () => null;
let getLocalSyntheticGridReport = () => null;
let getLocalSeriesCandidatesReport = () => null;
let getBeforeAfterReport = () => null;
let getGroupedBeforeAfterReport = () => null;
let getConcentrationReport = () => null;
let getStatisticsReport = () => null;
let getLocalStatisticsReport = () => null;
let getLocalDataSummaryReport = () => null;
let getFrequencyReport = () => null;

function notifyWorkingSet() {
  snapshotRevision++;
  document.dispatchEvent(new CustomEvent("working-set-changed"));
}

function clearWorkingResults(message, status = "error") {
  workingStatus = status;
  appliedRecords = [];
  appliedFilters = null;
  appliedExcludedMissingDate = 0;
  clearFeatureSelection(message);
  if (view && syntheticLayer) view.map.remove(syntheticLayer);
  if (view && activeFeatureLayer) view.map.remove(activeFeatureLayer);
  syntheticLayer = null;
  activeFeatureLayer = null;
  const table = $("working-feature-table");
  table.highlightIds?.removeAll();
  table.layer = null;
  table.hidden = true;
  $("export-pdf").disabled = true;
  updateChartsAndPatterns([]);
  $("feature-table-status").textContent = message;
  notifyWorkingSet();
}
const narrowScreen = window.matchMedia("(max-width: 1100px)");
const compactHeader = window.matchMedia("(max-width: 420px)");

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#039;"
  }[character]));
}

function setPane(shell, paneId, focus = false) {
  const actions = shell.querySelectorAll("calcite-action[data-pane]");
  const current = Array.from(actions).find((action) => action.active);
  if (paneId && narrowScreen.matches) {
    const other = shell.id === "primary-shell" ? $("secondary-shell") : $("primary-shell");
    setPane(other, null);
  }
  shell.querySelectorAll(":scope > calcite-panel").forEach((pane) => {
    pane.hidden = pane.id !== paneId;
  });
  actions.forEach((action) => {
    const active = action.dataset.pane === paneId;
    action.active = active;
    action.aria = { expanded: active, controlsElements: [$(action.dataset.pane)] };
  });
  shell.collapsed = !paneId;
  if (focus) {
    if (paneId) $(paneId).querySelector(".close-pane").setFocus();
    else if (current) current.setFocus();
  }
}

function initializePanes() {
  const shells = [$("primary-shell"), $("secondary-shell")];
  shells.forEach((shell) => {
    shell.querySelectorAll("calcite-action[data-pane]").forEach((action) => {
      action.addEventListener("click", () => {
        setPane(shell, action.active ? null : action.dataset.pane, true);
      });
    });
    shell.querySelectorAll(".close-pane").forEach((action) => {
      action.addEventListener("click", () => setPane(shell, null, true));
    });
  });
  const updateLayout = () => {
    shells.forEach((shell) => { shell.displayMode = narrowScreen.matches ? "overlay" : "dock"; });
    $("app-logo").heading = compactHeader.matches ? "Crime Analysis" : "Crime Analysis Workbench";
    $("app-logo").description = compactHeader.matches ? "" : "Synthetic crime analysis prototype";
    if (narrowScreen.matches && !shells[0].collapsed && !shells[1].collapsed) {
      const focused = shells[0].contains(document.activeElement);
      setPane(shells[0], null, focused);
    }
  };
  updateLayout();
  narrowScreen.addEventListener("change", updateLayout);
  compactHeader.addEventListener("change", updateLayout);
  setPane(shells[0], narrowScreen.matches ? null : "filters-pane");
  setPane(shells[1], null);
}

function showAlert(message, kind = "info") {
  $("app-alert").kind = kind;
  $("alert-message").textContent = message;
  $("app-alert").open = true;
}

function isoDate(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function daysAgo(days) {
  const date = new Date();
  date.setHours(12, 0, 0, 0);
  date.setDate(date.getDate() - days);
  return date;
}

function setDateControls() {
  const end = isoDate(new Date());
  const start = isoDate(daysAgo(14));
  if ($("start-date").value === undefined) $("start-date").value = start;
  else $("start-date").value = start;
  $("end-date").value = end;
}

function randomFrom(items) {
  return items[Math.floor(Math.random() * items.length)];
}

function createSyntheticRecords(count = appConfig.defaultSampleCount) {
  const crimeTypes = [
    ["ASSAULT", "Aggravated assault", "C210"],
    ["BURGLARY", "Burglary / breaking and entering", "C220"],
    ["ROBBERY", "Robbery", "C120"],
    ["THEFT", "Larceny-theft", "C23"],
    ["VANDALISM", "Destruction of property", "C290"],
    ["WEAPON", "Weapon law violation", "C520"]
  ];
  const locations = [
    ["South Loop", -87.628, 41.862],
    ["West Town", -87.679, 41.893],
    ["Near West", -87.659, 41.871],
    ["Lakeview", -87.654, 41.94],
    ["Englewood", -87.644, 41.779],
    ["Logan Square", -87.707, 41.921],
    ["Hyde Park", -87.597, 41.802],
    ["Bronzeville", -87.622, 41.819]
  ];
  const weapons = ["None", "Knife", "Firearm", "Blunt object", "Unknown"];
  const mos = ["Forced entry", "Unknown suspect approach", "Vehicle-related", "Dispute", "Targeted location", "No force"];

  return Array.from({ length: count }, (_, index) => {
    const [crimeType, offense, nibrsCode] = randomFrom(crimeTypes);
    const [district, baseLon, baseLat] = randomFrom(locations);
    const date = daysAgo(Math.floor(Math.random() * 45));
    date.setHours(Math.floor(Math.random() * 24), Math.floor(Math.random() * 60), 0, 0);
    return {
      OBJECTID: index + 1,
      incident_id: `SYN-${String(index + 1).padStart(5, "0")}`,
      incident_date: date.toISOString(),
      date_text: date.toLocaleString(),
      crime_type: crimeType,
      offense: offense,
      nibrs_code: nibrsCode,
      district: district,
      location: `${district} synthetic block ${100 + (index % 80)}`,
      mo: randomFrom(mos),
      weapon: randomFrom(weapons),
      victim_count: Math.floor(Math.random() * 3) + 1,
      suspect_count: Math.floor(Math.random() * 3),
      longitude: baseLon + (Math.random() - 0.5) * 0.028,
      latitude: baseLat + (Math.random() - 0.5) * 0.028
    };
  });
}

async function initializeArcGIS() {
  await $arcgisReady;
  const modules = await window.$arcgis.import([
    "@arcgis/core/Graphic.js",
    "@arcgis/core/geometry/Point.js",
    "@arcgis/core/layers/FeatureLayer.js",
    "@arcgis/core/layers/GraphicsLayer.js",
    "@arcgis/core/PopupTemplate.js",
    "@arcgis/core/symbols/SimpleMarkerSymbol.js",
    "@arcgis/core/renderers/HeatmapRenderer.js",
    "@arcgis/core/renderers/SimpleRenderer.js",
    "@arcgis/core/identity/IdentityManager.js",
    "@arcgis/core/identity/OAuthInfo.js"
  ]);
  [
    Graphic,
    Point,
    FeatureLayer,
    GraphicsLayer,
    PopupTemplate,
    SimpleMarkerSymbol,
    HeatmapRenderer,
    SimpleRenderer,
    identityManager,
    OAuthInfo
  ] = modules;

  mapElement = $("main-map");
  if (typeof mapElement.viewOnReady === "function") {
    await mapElement.viewOnReady();
  } else if (!mapElement.view) {
    await new Promise((resolve) => {
      mapElement.addEventListener("arcgisViewReady", resolve, { once: true });
    });
  }
  view = mapElement.view;
  if (!view) throw new Error("The ArcGIS map view did not initialize.");

  sketchLayer = new GraphicsLayer({ title: "Temporary sketches" });
  view.map.add(sketchLayer);
  $("map-sketch").layer = sketchLayer;
  proximityLayer = new GraphicsLayer({ title: "Temporary proximity results", listMode: "hide", visible: false });
  view.map.add(proximityLayer);
  hullLayer = new GraphicsLayer({ title: "Temporary convex hull", listMode: "hide", visible: false });
  view.map.add(hullLayer);
  mapElement.addEventListener("arcgisViewClick", selectMapFeatures);

  if (appConfig.appId.startsWith("REPLACE")) {
    $("signin-button").title = "Register OAuth app ID in config.js";
  } else {
    const oauthInfo = new OAuthInfo({
      appId: appConfig.appId,
      portalUrl: appConfig.portalUrl,
      flowType: "auto"
    });
    identityManager.registerOAuthInfos([oauthInfo]);
  }

  checkSignIn();
}

function showProximityGraphics(result) {
  if (!result) {
    proximityLayer.visible = false;
    proximityLayer.removeAll();
    return;
  }
  const marker = (record, origin) => new Graphic({
    geometry: new Point({ longitude: record.longitude, latitude: record.latitude, spatialReference: { wkid: 4326 } }),
    symbol: origin
      ? { type: "simple-marker", style: "square", size: 12, color: "#007ac2", outline: { color: "white", width: 2 } }
      : { type: "simple-marker", style: "circle", size: 16, color: [0, 0, 0, 0], outline: { color: "#e65300", width: 2 } }
  });
  const graphics = [marker(result.origin, true), ...result.matches.map(({ record }) => marker(record, false))];
  proximityLayer.visible = false;
  proximityLayer.removeAll();
  proximityLayer.addMany(graphics);
  view.map.reorder(proximityLayer, view.map.layers.length - 1);
  proximityLayer.visible = true;
}

function showConvexHull(hull) {
  hullLayer.visible = false;
  hullLayer.removeAll();
  if (!hull) return;
  hullLayer.add(new Graphic({
    geometry: hull,
    symbol: {
      type: "simple-fill", color: [0, 122, 194, 0.15],
      outline: { color: "#007ac2", width: 2 }
    }
  }));
  view.map.reorder(hullLayer, view.map.layers.length - 1);
  hullLayer.visible = true;
}

async function checkSignIn() {
  if (appConfig.appId.startsWith("REPLACE")) return;
  try {
    signedInCredential = await identityManager.checkSignInStatus(`${appConfig.portalUrl}/sharing/rest`);
    await handleSignedIn();
  } catch {
    setSignedOut();
  }
}

async function handleSignIn() {
  if (appConfig.appId.startsWith("REPLACE")) {
    showAlert("Add the registered OAuth client ID to config.js before sign-in.", "warning");
    return;
  }
  try {
    signedInCredential = await identityManager.getCredential(`${appConfig.portalUrl}/sharing/rest`);
    await handleSignedIn();
  } catch (error) {
    setSignedOut();
    showAlert(error?.message || "ArcGIS sign-in was cancelled or unavailable.", "warning");
  }
}

async function handleSignedIn() {
  const credential = signedInCredential;
  if (!credential) return;
  $("signin-button").hidden = true;
  $("signout-button").hidden = false;
  $("user-status").textContent = credential.userId ? `Signed in: ${credential.userId}` : "Signed in";
}

async function portalSignOut() {
  sourceRevision++;
  workingSetRequest++;
  clearWorkingResults("Signing out...", "loading");
  if (signedInCredential) {
    identityManager.destroyCredentials();
  }
  signedInCredential = null;
  workingSet = null;
  mappingState = setSyntheticMappings();
  $("apply-filter").disabled = false;
  $("reset-filter").disabled = false;
  if (activeFeatureLayer) {
    view.map.remove(activeFeatureLayer);
    activeFeatureLayer = null;
  }
  if (syntheticLayer) view.map.remove(syntheticLayer);
  syntheticLayer = null;
  refreshCrimeChoices(syntheticRecords);
  applyCurrentDatasetFilters();
  setSignedOut();
  showAlert("App credentials cleared. This does not necessarily end another ArcGIS browser session.");
}

function setSignedOut() {
  $("signin-button").hidden = false;
  $("signout-button").hidden = true;
  $("user-status").textContent = "Signed out";
}

const canonicalFields = [
  { key: "incidentId", label: "Incident ID", required: false, aliases: ["incident_id", "incidentid", "case_number", "casenum", "objectid"], types: ["string", "integer", "oid", "small-integer", "big-integer"] },
  { key: "incidentDate", label: "Incident date/time", required: true, aliases: ["incident_date", "incidentdatetime", "date", "datetime", "event_date", "reported_date", "occurreddate"], types: ["date"] },
  { key: "crimeType", label: "Crime type", required: false, aliases: ["crime_type", "crimetype", "category", "ucr", "nibrs", "offense_code", "primary_type"], types: ["string"] },
  { key: "offense", label: "Offense description", required: false, aliases: ["offense", "offensedescription", "description", "charge", "nibrs_crime"], types: ["string"] },
  { key: "district", label: "District", required: false, aliases: ["district", "district_name", "beat", "sector", "zone", "area"], types: ["string"] },
  { key: "location", label: "Location text", required: false, aliases: ["location", "address", "location_description", "block"], types: ["string"] },
  { key: "mo", label: "M.O.", required: false, aliases: ["mo", "modus_operandi", "method", "modus", "narrative"], types: ["string"] },
  { key: "weapon", label: "Weapon", required: false, aliases: ["weapon", "weapon_type", "weaponused"], types: ["string"] },
  { key: "victimCount", label: "Victim count", required: false, aliases: ["victim_count", "victims", "victimcount"], types: ["integer", "small-integer", "big-integer", "double"] },
  { key: "suspectCount", label: "Suspect count", required: false, aliases: ["suspect_count", "suspects", "suspectcount"], types: ["integer", "small-integer", "big-integer", "double"] }
];

function normalizeFieldName(name) {
  return String(name || "").trim().toLowerCase().replace(/[^a-z0-9]/g, "");
}

function compatibleField(field, definition) {
  return definition.types.includes(field.type);
}

function autoMapFields(fields) {
  const mappings = {};
  const uncertainties = {};
  fields = Array.isArray(fields) ? fields : [];
  canonicalFields.forEach((definition) => {
    const aliases = definition.aliases.map(normalizeFieldName);
    const candidates = fields.filter((field) => compatibleField(field, definition)).map((field) => {
      const name = aliases.indexOf(normalizeFieldName(field.name));
      const alias = aliases.indexOf(normalizeFieldName(field.alias));
      const score = name >= 0 ? 1000 - name : alias >= 0 ? 500 - alias : 0;
      return { field, score };
    }).filter((candidate) => candidate.score > 0)
      .sort((a, b) => b.score - a.score || a.field.name.localeCompare(b.field.name));
    const best = candidates[0]?.field || null;
    mappings[definition.key] = best ? best.name : null;
    uncertainties[definition.key] = candidates.length > 1
      ? `Ambiguous: ${candidates.map(({ field }) => field.name).join(", ")}. Best match: ${best.name}; review this mapping.`
      : best ? "Automatically matched; verify this mapping." : "No compatible named field found; select one if available.";
  });
  return { mappings, uncertainties };
}

function setSyntheticMappings() {
  const fields = [
    { name: "OBJECTID", alias: "Object ID", type: "oid" },
    { name: "incident_id", alias: "Incident ID", type: "string" },
    { name: "incident_date", alias: "Incident date", type: "date" },
    { name: "crime_type", alias: "Crime type", type: "string" },
    { name: "offense", alias: "Offense", type: "string" },
    { name: "district", alias: "District", type: "string" },
    { name: "location", alias: "Location", type: "string" },
    { name: "mo", alias: "M.O.", type: "string" },
    { name: "weapon", alias: "Weapon", type: "string" },
    { name: "victim_count", alias: "Victim count", type: "integer" },
    { name: "suspect_count", alias: "Suspect count", type: "integer" }
  ];
  const result = autoMapFields(fields);
  if (!result.mappings.incidentId) result.mappings.incidentId = "OBJECTID";
  result.fields = fields;
  result.synthetic = true;
  renderFieldMappings(fields, result);
  return result;
}

function renderFieldMappings(fields, mappingResult) {
  const list = $("field-mapping-list");
  list.replaceChildren();
  canonicalFields.forEach((definition) => {
    const row = document.createElement("div");
    row.className = "mapping-row";
    if ((mappingResult.uncertainties[definition.key] || "").startsWith("Ambiguous")) row.classList.add("mapping-uncertain");
    const label = document.createElement("label");
    label.textContent = `${definition.label}${definition.required ? " (required)" : ""}`;
    const select = document.createElement("calcite-select");
    select.dataset.mappingKey = definition.key;
    select.setAttribute("aria-label", definition.label);
    select.disabled = !!mappingResult.synthetic;
    const none = document.createElement("calcite-option");
    none.value = "";
    none.label = "Not mapped";
    select.append(none);
    fields.forEach((field) => {
      const option = document.createElement("calcite-option");
      option.value = field.name;
      option.label = `${field.alias || field.name} (${field.type})`;
      select.append(option);
    });
    select.value = mappingResult.mappings[definition.key] || "";
    select.addEventListener("calciteSelectChange", () => {
      if (mappingState !== mappingResult) return;
      const selectedField = fields.find((field) => field.name === select.value);
      if (select.value && (!selectedField || !compatibleField(selectedField, definition))) {
        mappingResult.mappings[definition.key] = null;
        mappingResult.uncertainties[definition.key] = `Incompatible field type: ${selectedField ? selectedField.type : "unknown"}. Select a compatible field.`;
        select.value = "";
      } else {
        mappingResult.mappings[definition.key] = select.value || null;
        mappingResult.uncertainties[definition.key] = select.value
          ? "Manually corrected."
          : "No field mapped.";
      }
      note.textContent = mappingResult.uncertainties[definition.key];
      row.classList.toggle("mapping-uncertain", note.textContent.startsWith("Ambiguous"));
      const missing = canonicalFields.filter((item) => item.required && !mappingResult.mappings[item.key]);
      $("mapping-status").textContent = missing.length
        ? `Missing required mapping: ${missing.map((item) => item.label).join(", ")}. Affected workflows are disabled.`
        : "Review automatic and uncertain matches before use.";
      applyMappingAndRefresh();
    });
    const note = document.createElement("div");
    note.className = "mapping-note";
    note.textContent = mappingResult.uncertainties[definition.key];
    row.append(label, select, note);
    list.append(row);
  });
  const missing = canonicalFields.filter((definition) => definition.required && !mappingResult.mappings[definition.key]);
  if (missing.length) {
    $("mapping-status").textContent = `Missing required mapping: ${missing.map((item) => item.label).join(", ")}. Affected workflows are disabled.`;
  } else {
    $("mapping-status").textContent = mappingResult.synthetic
      ? "Synthetic field mappings are fixed."
      : "Review automatic and uncertain matches before use.";
  }
}

function getFilteredRecords() {
  const records = workingSet ? workingSet.records : syntheticRecords;
  return filterWorkingRecords(records);
}

function filterWorkingRecords(records) {
  const startValue = $("start-date").value;
  const endValue = $("end-date").value;

  const parseBoundary = (value, endOfDay) => {
    if (!value) return null;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
    const date = new Date(`${value}T${endOfDay ? "23:59:59.999" : "00:00:00.000"}`);
    return Number.isNaN(date.getTime()) || isoDate(date) !== value ? null : date.getTime();
  };
  const start = parseBoundary(startValue, false);
  const end = parseBoundary(endValue, true);
  if (startValue && start === null) throw new Error("The start date is invalid.");
  if (endValue && end === null) throw new Error("The end date is invalid.");
  if (start !== null && end !== null && start > end) throw new Error("The start date must be on or before the end date.");

  const crime = $("crime-filter").value || "all";
  const weekday = $("weekday-filter").value || "all";
  const weekdays = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  if (weekday !== "all" && !weekdays.includes(weekday)) throw new Error("The weekday is invalid.");
  const timeRange = localTimeRange($("start-time").value || "", $("end-time").value || "");
  const text = ($("text-filter").value || "").trim().toLowerCase();
  let excludedMissingDate = 0;
  const filtered = records.filter((record) => {
    if (crime !== "all" && String(record.crime_type || "").toLowerCase() !== String(crime).toLowerCase()) return false;
    if (text) {
      const haystack = [
        record.offense, record.mo, record.weapon, record.location,
        record.district, record.crime_type
      ].map((value) => String(value || "")).join(" ").toLowerCase();
      if (!haystack.includes(text)) return false;
    }
    const rawDate = record.incident_date;
    const timestamp = rawDate == null || rawDate === "" ? NaN : new Date(rawDate).getTime();
    if (Number.isNaN(timestamp)) {
      if (start !== null || end !== null || weekday !== "all" || timeRange !== null) {
        excludedMissingDate++;
        return false;
      }
    } else {
      if (start !== null && timestamp < start) return false;
      if (end !== null && timestamp > end) return false;
      if (weekday !== "all" && weekdays[new Date(timestamp).getDay()] !== weekday) return false;
      if (!matchesLocalTime(timestamp, timeRange)) return false;
    }
    return true;
  });
  return { records: filtered, excludedMissingDate };
}

function createIncidentRenderer() {
  return new SimpleRenderer({
    symbol: new SimpleMarkerSymbol({
      style: "circle",
      size: 7,
      color: "#F2A900",
      outline: { color: "#071824", width: 1 }
    })
  });
}

function createIncidentPopupTemplate() {
  return new PopupTemplate({
      title: "{incident_id} — {offense}",
      content: [{
        type: "fields",
        fieldInfos: [
          { fieldName: "incident_date", label: "Incident date", format: { dateFormat: "short-date-short-time" } },
          { fieldName: "crime_type", label: "Crime type" },
          { fieldName: "nibrs_code", label: "NIBRS code" },
          { fieldName: "district", label: "District" },
          { fieldName: "location", label: "Location" },
          { fieldName: "mo", label: "M.O." },
          { fieldName: "weapon", label: "Weapon" },
          { fieldName: "victim_count", label: "Victim count" },
          { fieldName: "suspect_count", label: "Suspect count" }
        ]
      }]
    });
}

function createSyntheticFeatureLayer(records) {
  const graphics = records.map((record) => new Graphic({
    geometry: new Point({
      longitude: record.longitude,
      latitude: record.latitude,
      spatialReference: { wkid: 4326 }
    }),
    attributes: {
      ...record,
      incident_date: record.incident_date == null || record.incident_date === ""
        ? null : new Date(record.incident_date).getTime()
    },
    popupTemplate: createIncidentPopupTemplate()
  }));
  return new FeatureLayer({
    title: "Synthetic incidents",
    source: graphics,
    objectIdField: "OBJECTID",
    geometryType: "point",
    spatialReference: { wkid: 4326 },
    fields: [
      { name: "OBJECTID", alias: "Object ID", type: "oid" },
      { name: "source_object_id", alias: "Source object ID", type: "double" },
      { name: "incident_id", alias: "Incident ID", type: "string" },
      { name: "incident_date", alias: "Incident date", type: "date" },
      { name: "crime_type", alias: "Crime type", type: "string" },
      { name: "offense", alias: "Offense", type: "string" },
      { name: "nibrs_code", alias: "NIBRS code", type: "string" },
      { name: "district", alias: "District", type: "string" },
      { name: "location", alias: "Location", type: "string" },
      { name: "mo", alias: "M.O.", type: "string" },
      { name: "weapon", alias: "Weapon", type: "string" },
      { name: "victim_count", alias: "Victim count", type: "integer" },
      { name: "suspect_count", alias: "Suspect count", type: "integer" }
    ],
    renderer: createIncidentRenderer(),
    popupTemplate: createIncidentPopupTemplate(),
    outFields: ["*"]
  });
}

function applyViewMode(layer, mode) {
  if (!layer) return;
  if (layer.geometryType !== "point") {
    showAlert("Heat and cluster views require a point feature layer.", "warning");
    return;
  }

  if (mode === "heat") {
    layer.featureReduction = null;
    layer.renderer = new HeatmapRenderer({
      colorStops: [
        { color: "rgba(0,0,0,0)", ratio: 0 },
        { color: "rgba(0,59,92,0.65)", ratio: 0.25 },
        { color: "rgba(242,169,0,0.85)", ratio: 0.6 },
        { color: "rgba(239,78,56,1)", ratio: 1 }
      ],
      radius: 24,
      maxDensity: 0.035,
      minDensity: 0
    });
    return;
  }

  layer.renderer = createIncidentRenderer();
  layer.featureReduction = mode === "clusters"
    ? {
        type: "cluster",
        clusterRadius: "60px",
        clusterMinSize: "24px",
        labelingInfo: [{
          labelExpressionInfo: { expression: "$feature.cluster_count" },
          labelPlacement: "center-center",
          deconflictionStrategy: "none",
          symbol: {
            type: "text",
            color: "#ffffff",
            haloColor: "#0b1f2a",
            haloSize: 1,
            font: { size: 11, weight: "bold" }
          }
        }],
        popupTemplate: new PopupTemplate({
          title: "Incident cluster",
          content: "{cluster_count} incidents in this cluster."
        })
      }
    : null;
}

function applyCurrentViewMode() {
  applyViewMode(activeFeatureLayer || syntheticLayer, $("view-mode").value);
}

function clearFeatureSelection(message = "Select an incident or cluster on the map to see details.") {
  selectionRequest += 1;
  $("selected-features").features = [];
  $("selected-features").open = false;
  $("feature-status").textContent = message;
}

async function selectWorkingIncident(objectId, revision, isCurrent) {
  const table = $("working-feature-table");
  const layer = syntheticLayer;
  const records = appliedRecords.filter((record) => record.OBJECTID === objectId);
  if (!isCurrent()) return false;
  if (workingStatus !== "ready" || revision !== snapshotRevision ||
      !layer || table.layer !== layer || !table.highlightIds ||
      records.length !== 1 || records[0].OBJECTID == null) {
    throw new Error("The incident is no longer available in the applied working set.");
  }
  const request = ++selectionRequest;
  const result = await layer.queryFeatures({ objectIds: [objectId], outFields: ["*"], returnGeometry: true });
  if (!isCurrent() || request !== selectionRequest || revision !== snapshotRevision ||
      workingStatus !== "ready" || layer !== syntheticLayer || table.layer !== layer) return false;
  const feature = result.features?.[0];
  if (result.features?.length !== 1 || feature.getObjectId() !== objectId ||
      feature.attributes.incident_id !== records[0].incident_id) {
    throw new Error("The matching incident could not be verified in the current layer.");
  }
  table.highlightIds.removeAll();
  table.highlightIds.add(objectId);
  $("selected-features").features = [feature];
  $("selected-features").open = true;
  $("feature-status").textContent = "";
  setPane($("secondary-shell"), "features-pane", true);
  return true;
}

async function selectNarrativeIncident(incidentId, revision, isCurrent) {
  if (!isCurrent()) return false;
  const records = appliedRecords.filter((record) => record.incident_id === incidentId);
  if (workingSet || records.length !== 1 || records[0].OBJECTID == null) {
    throw new Error("The incident is no longer available in the applied synthetic working set.");
  }
  return selectWorkingIncident(records[0].OBJECTID, revision, isCurrent);
}

async function selectMapFeatures(event) {
  if ($("map-sketch").activeTool) return;
  clearFeatureSelection("Loading feature details...");
  const request = selectionRequest;
  try {
    const generator = await mapElement.fetchPopupFeatures(event.detail.screenPoint, {
      pointerType: event.detail.pointerType
    });
    const features = [];
    for await (const feature of generator) {
      if (feature.layer === syntheticLayer) features.push(feature);
    }
    if (request !== selectionRequest) return;
    const ids = $("working-feature-table").highlightIds;
    if (ids) {
      ids.removeAll();
      const feature = features.find((item) => item.layer === syntheticLayer && !item.isAggregate);
      const id = feature?.getObjectId();
      if (id != null) ids.add(id);
    }
    $("selected-features").features = features;
    $("selected-features").open = features.length > 0;
    $("feature-status").textContent = features.length ? "" : "No features selected. Select an incident or cluster on the map.";
    if (features.length) setPane($("secondary-shell"), "features-pane");
  } catch (error) {
    if (request !== selectionRequest) return;
    console.error("Could not retrieve map feature details.", error);
    clearFeatureSelection("Feature details could not be loaded. Try selecting again.");
    showAlert("Feature details could not be loaded. Check the browser console for details.", "danger");
  }
}

function updateSyntheticMap({ records, excludedMissingDate }) {
  if (!view) return;
  clearFeatureSelection();
  $("working-feature-table").highlightIds?.removeAll();
  const visible = (syntheticLayer || activeFeatureLayer) ? (syntheticLayer || activeFeatureLayer).visible : true;
  if (activeFeatureLayer) view.map.remove(activeFeatureLayer);
  if (syntheticLayer) view.map.remove(syntheticLayer);
  activeFeatureLayer = null;
  syntheticLayer = createSyntheticFeatureLayer(records);
  syntheticLayer.visible = visible;
  syntheticLayer.title = workingSet ? `${workingSet.sourceLabel} — filtered` : "Synthetic incidents";
  view.map.add(syntheticLayer, 0);
  applyCurrentViewMode();
  updateChartsAndPatterns(records);
  updateFeatureTable(syntheticLayer, records, excludedMissingDate);
  appliedRecords = records.slice();
  appliedExcludedMissingDate = excludedMissingDate;
  appliedFilters = {
    start: $("start-date").value, end: $("end-date").value,
    weekday: $("weekday-filter").value || "all",
    startTime: $("start-time").value || "", endTime: $("end-time").value || "",
    browserTimeZone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Not reported by browser",
    crime: $("crime-filter").value || "all", text: $("text-filter").value || ""
  };
  workingStatus = "ready";
  $("export-pdf").disabled = false;
  notifyWorkingSet();
}

function refreshCrimeChoices(records) {
  const select = $("crime-filter");
  const previous = select.value || "all";
  const choices = [...new Set(records.map((record) => String(record.crime_type || "").trim()).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b));
  if (previous !== "all" && !choices.includes(previous)) choices.push(previous);
  select.replaceChildren();
  const all = document.createElement("calcite-option");
  all.value = "all";
  all.label = "All crime types";
  select.append(all);
  choices.forEach((choice) => {
    const option = document.createElement("calcite-option");
    option.value = choice;
    option.label = choice;
    select.append(option);
  });
  select.value = choices.includes(previous) ? previous : "all";
  const hasCrimeMapping = !workingSet || !!(mappingState && mappingState.mappings.crimeType);
  select.disabled = !hasCrimeMapping;
  if (!hasCrimeMapping) select.value = "all";
  select.title = hasCrimeMapping
    ? "Filter by crime type"
    : "Crime type filtering is unavailable until a compatible crime type field is mapped.";
}

function updateFeatureTable(layer, records, excludedMissingDate) {
  const table = $("working-feature-table");
  table.layer = layer;
  table.hidden = false;
  $("feature-table-status").textContent = `${records.length.toLocaleString()} filtered records. ` +
    (excludedMissingDate ? `${excludedMissingDate.toLocaleString()} records matching the other filters were excluded for missing or invalid dates. ` : "") +
    "Use the table to review and select features.";
  if (!table.dataset.selectionSyncInstalled) {
    table.dataset.selectionSyncInstalled = "true";
    const synchronizeSelection = async () => {
      const selectedLayer = table.layer;
      const ids = table.highlightIds?.toArray() || [];
      const request = ++selectionRequest;
      if (!selectedLayer || !ids.length) {
        clearFeatureSelection();
        return;
      }
      try {
        const result = await selectedLayer.queryFeatures({ objectIds: ids, outFields: ["*"], returnGeometry: true });
        if (request !== selectionRequest || selectedLayer !== table.layer) return;
        $("selected-features").features = result.features;
        $("selected-features").open = result.features.length > 0;
        $("feature-status").textContent = result.features.length ? "" : "No selected features.";
      } catch {
        if (request === selectionRequest) clearFeatureSelection("Selected feature details could not be loaded.");
      }
    };
    table.addEventListener("arcgisSelectionChange", synchronizeSelection);
  }
}

function counted(values) {
  return values.reduce((map, value) => {
    if (value === null || value === undefined || String(value).trim() === "") return map;
    const key = String(value);
    map[key] = (map[key] || 0) + 1;
    return map;
  }, Object.create(null));
}

function renderBars(containerId, counts, maxRows = 6) {
  const container = $(containerId);
  container.replaceChildren();
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, maxRows);
  const max = Math.max(...entries.map(([, count]) => count), 1);
  entries.forEach(([label, count]) => {
    const row = document.createElement("div");
    row.className = "bar-row";
    row.innerHTML = `<span>${escapeHtml(label)}</span><div class="bar-track"><div class="bar-fill" style="width:${(count / max) * 100}%"></div></div><strong>${count}</strong>`;
    container.append(row);
  });
}

function getTimeBucket(dateText) {
  if (dateText == null || dateText === "") return null;
  const hour = new Date(dateText).getHours();
  if (!Number.isFinite(hour)) return null;
  if (hour < 6) return "00–05";
  if (hour < 12) return "06–11";
  if (hour < 18) return "12–17";
  return "18–23";
}

const GRID_SIZE_DEGREES = 0.02;

function gridKey(record) {
  if (!Number.isFinite(record.latitude) || !Number.isFinite(record.longitude)) return null;
  const lat = (Math.min(Math.floor(record.latitude / GRID_SIZE_DEGREES), 90 / GRID_SIZE_DEGREES - 1) * GRID_SIZE_DEGREES).toFixed(3);
  const lon = (Math.min(Math.floor(record.longitude / GRID_SIZE_DEGREES), 180 / GRID_SIZE_DEGREES - 1) * GRID_SIZE_DEGREES).toFixed(3);
  return `${lat},${lon}`;
}

function updateChartsAndPatterns(records) {
  $("incident-count").textContent = records.length.toLocaleString();
  renderBars("crime-chart", counted(records.map((r) => r.offense)));
  renderBars("time-chart", counted(records.map((r) => getTimeBucket(r.incident_date))), 4);

  const crimeCounts = counted(records.map((r) => r.crime_type));
  const districtCounts = counted(records.map((r) => r.district));
  const gridCounts = counted(records.map(gridKey));
  const topCrime = Object.entries(crimeCounts).sort((a, b) => b[1] - a[1])[0];
  const topDistrict = Object.entries(districtCounts).sort((a, b) => b[1] - a[1])[0];
  const topGrid = Object.entries(gridCounts).sort((a, b) => b[1] - a[1])[0];
  const patterns = [];

  if (topCrime) patterns.push({
    title: "Most frequent crime type",
    detail: `${topCrime[0]} appears ${topCrime[1]} times in the current scope.`
  });
  if (topDistrict) patterns.push({
    title: "Highest incident district",
    detail: `${topDistrict[0]} contains ${topDistrict[1]} incidents. This is descriptive, not a prediction.`
  });
  if (topGrid) {
    const [lat, lon] = topGrid[0].split(",");
    patterns.push({
      title: "Highest grid-cell count",
      detail: `${topGrid[1]} incidents fall in a ${GRID_SIZE_DEGREES}-degree latitude/longitude cell centered near ${(Number(lat) + GRID_SIZE_DEGREES / 2).toFixed(2)}, ${(Number(lon) + GRID_SIZE_DEGREES / 2).toFixed(2)}. This descriptive count is not a statistical hot spot.`
    });
  }

  const patternList = $("pattern-list");
  patternList.replaceChildren();
  patterns.forEach((pattern) => {
    const card = document.createElement("div");
    card.className = "pattern-card";
    const title = document.createElement("strong");
    title.textContent = pattern.title;
    card.append(title, document.createTextNode(pattern.detail));
    patternList.append(card);
  });
  $("pattern-count").textContent = patterns.length;
}

async function retrieveCompleteFeatures(layer, isCurrent) {
  const oidField = layer.objectIdField;
  if (!oidField || typeof layer.queryObjectIds !== "function") {
    throw new Error("The layer does not support object ID queries required for complete retrieval.");
  }
  const ids = await layer.queryObjectIds({ where: "1=1" });
  if (!isCurrent()) return null;
  const count = await layer.queryFeatureCount({ where: "1=1" });
  if (!isCurrent()) return null;
  if (!Array.isArray(ids) || ids.some((id) => !Number.isSafeInteger(id)) || new Set(ids).size !== ids.length) {
    throw new Error("The service returned invalid or duplicate object IDs.");
  }
  if (!Number.isSafeInteger(count) || count !== ids.length) {
    throw new Error("The service returned an incomplete object ID list.");
  }
  ids.sort((a, b) => a - b);
  const found = new Map();
  const fetchBatch = async (batch) => {
    if (!isCurrent()) return;
    const result = await layer.queryFeatures({
      objectIds: batch, where: "1=1", outFields: ["*"], returnGeometry: true,
      outSpatialReference: { wkid: 4326 }
    });
    if (!isCurrent()) return;
    const features = result.features || [];
    if (features.length < batch.length && batch.length > 1) {
      const middle = Math.floor(batch.length / 2);
      await fetchBatch(batch.slice(0, middle));
      await fetchBatch(batch.slice(middle));
      return;
    }
    if (features.length !== batch.length) {
      throw new Error("The service returned incomplete features for the requested object IDs.");
    }
    const expected = new Set(batch);
    for (const feature of features) {
      const id = feature.attributes?.[oidField];
      if (!expected.has(id) || found.has(id)) throw new Error("The service returned duplicate or unexpected object IDs.");
      const geometry = feature.geometry;
      const sr = geometry?.spatialReference || result.spatialReference;
      if (!geometry || (sr?.wkid !== 4326 && sr?.latestWkid !== 4326) ||
          !Number.isFinite(geometry.x) || !Number.isFinite(geometry.y) ||
          geometry.x < -180 || geometry.x > 180 || geometry.y < -90 || geometry.y > 90) {
        throw new Error("A feature has missing, invalid, or non-WGS84 point geometry.");
      }
      found.set(id, feature);
    }
  };
  const batchSize = Math.max(1, Math.min(2000, layer.capabilities?.query?.maxRecordCount || layer.maxRecordCount || 1000));
  for (let start = 0; start < ids.length && isCurrent(); start += batchSize) {
    await fetchBatch(ids.slice(start, start + batchSize));
  }
  if (!isCurrent()) return null;
  if (found.size !== ids.length) throw new Error("The service returned an incomplete feature set.");
  const finalIds = await layer.queryObjectIds({ where: "1=1" });
  if (!isCurrent()) return null;
  const finalCount = await layer.queryFeatureCount({ where: "1=1" });
  if (!isCurrent()) return null;
  if (!Array.isArray(finalIds) || finalIds.length !== ids.length ||
      finalCount !== ids.length || new Set(finalIds).size !== ids.length || finalIds.some((id) => !found.has(id))) {
    throw new Error("The source changed during retrieval; retry loading the layer.");
  }
  return ids.map((id) => found.get(id));
}

async function loadPortalItem() {
  const itemId = $("item-id").value.trim();
  if (!itemId) {
    showAlert("Enter a hosted feature item ID.", "warning");
    return;
  }
  if (!signedInCredential) {
    showAlert("Sign in before loading private portal content.", "warning");
    return;
  }
  let sublayerIndex = Number($("sublayer-index").value);
  if ($("sublayer-index").value && (!Number.isInteger(sublayerIndex) || sublayerIndex < 0)) {
    showAlert("Sublayer index must be a non-negative integer.", "warning");
    return;
  }
  if (!$("sublayer-index").value) sublayerIndex = 0;
  const requestRevision = ++sourceRevision;
  workingSetRequest++;
  const thisRequest = workingSetRequest;
  const isCurrent = () => requestRevision === sourceRevision && thisRequest === workingSetRequest;
  workingSet = null;
  mappingState = null;
  $("field-mapping-list").replaceChildren();
  clearWorkingResults("Loading portal records...", "loading");
  $("apply-filter").disabled = true;
  $("reset-filter").disabled = true;

  try {
    const layer = new FeatureLayer({ portalItem: { id: itemId }, layerId: sublayerIndex });
    await layer.load();
    if (!isCurrent()) return;
    if (layer.geometryType !== "point") {
      throw new Error("The selected sublayer is not a point feature layer.");
    }
    const queryCaps = layer.capabilities && layer.capabilities.query;
    if (!queryCaps || queryCaps.supported === false) {
      throw new Error("This feature sublayer does not support the required query operations.");
    }
    const features = await retrieveCompleteFeatures(layer, isCurrent);
    if (!isCurrent()) return;
    const nextMapping = autoMapFields(layer.fields || []);
    nextMapping.fields = layer.fields || [];
    mappingState = nextMapping;
    workingSet = {
      source: "portal",
      sourceLabel: `${layer.title || "Portal layer"} (sublayer ${sublayerIndex})`,
      itemId,
      sublayerId: sublayerIndex,
      objectIdField: layer.objectIdField,
      fields: nextMapping.fields,
      mapping: { ...nextMapping.mappings },
      records: [],
      rawFeatures: features,
      revision: requestRevision,
      incomplete: false,
      provenance: {
        sourceUrl: `${appConfig.portalUrl}/sharing/rest/content/items/${itemId}`,
        loadedAt: new Date().toISOString()
      }
    };
    renderFieldMappings(nextMapping.fields, nextMapping);
    $("reset-filter").disabled = false;
    applyMappingAndRefresh();
    if (workingStatus === "ready") {
      const missingDates = workingSet.records.filter((record) => !record.incident_date).length;
      showAlert(`Loaded ${features.length.toLocaleString()} complete records from ${workingSet.sourceLabel}. ${missingDates} records have missing or invalid dates.`);
    }
  } catch (error) {
    if (!isCurrent()) return;
    workingSet = null;
    $("apply-filter").disabled = true;
    $("reset-filter").disabled = true;
    clearWorkingResults("No working records: the portal query failed or is incomplete.");
    showAlert(error?.message || "The portal item could not be loaded.", "danger");
  }
}

function normalizePortalFeature(feature, mapping, index, objectIdField) {
  const attributes = feature.attributes || {};
  const geometry = feature.geometry;
  const rawId = mapping.incidentId ? attributes[mapping.incidentId] : null;
  const rawDate = mapping.incidentDate ? attributes[mapping.incidentDate] : null;
  const date = rawDate instanceof Date ? rawDate : new Date(typeof rawDate === "number" ? rawDate : String(rawDate || ""));
  return {
    OBJECTID: index + 1,
    source_object_id: attributes[objectIdField],
    incident_id: rawId == null ? `PORTAL-${index + 1}` : String(rawId),
    incident_date: Number.isNaN(date.getTime()) ? "" : date.toISOString(),
    crime_type: mapping.crimeType ? attributes[mapping.crimeType] : "",
    offense: mapping.offense ? attributes[mapping.offense] : "",
    district: mapping.district ? attributes[mapping.district] : "",
    location: mapping.location ? attributes[mapping.location] : "",
    mo: mapping.mo ? attributes[mapping.mo] : "",
    weapon: mapping.weapon ? attributes[mapping.weapon] : "",
    victim_count: mapping.victimCount ? attributes[mapping.victimCount] ?? null : null,
    suspect_count: mapping.suspectCount ? attributes[mapping.suspectCount] ?? null : null,
    longitude: geometry.x,
    latitude: geometry.y
  };
}

function applyMappingAndRefresh() {
  if (!workingSet || workingSet.source !== "portal") {
    return;
  }
  sourceRevision++;
  workingSetRequest++;
  try {
    if (!mappingState.mappings.incidentDate) {
      throw new Error("The incident date/time field is required. Select a compatible date field.");
    }
    const normalized = (workingSet.rawFeatures || []).map((feature, index) =>
      normalizePortalFeature(feature, mappingState.mappings, index, workingSet.objectIdField)
    );
    workingSet.mapping = { ...mappingState.mappings };
    workingSet.records = normalized;
    $("apply-filter").disabled = false;
    refreshCrimeChoices(normalized);
    updateSyntheticMap(getFilteredRecords());
  } catch (error) {
    workingSet.records = [];
    $("apply-filter").disabled = true;
    clearWorkingResults("No working records: correct the field mapping.");
    showAlert(error.message, "danger");
  }
}

function syntheticFeatures() {
  return syntheticRecords.map((record) => ({
    attributes: record,
    geometry: {
      x: record.longitude,
      y: record.latitude,
      spatialReference: { wkid: 4326 }
    }
  }));
}

async function publishSyntheticLayer() {
  if (!signedInCredential) {
    showAlert("Sign in with an authorized account before publishing.", "warning");
    return;
  }
  const credential = signedInCredential;
  const username = credential.userId;
  if (!username) {
    showAlert("ArcGIS user identity is unavailable.", "danger");
    return;
  }

  $("publish-status").textContent = "Creating private hosted feature service...";
  const name = `CrimeAnalysisSynthetic_${Date.now()}`;
  const token = credential.token;
  const features = syntheticFeatures();
  let createdItemId = null;
  const request = async (url, options) => {
    if (signedInCredential !== credential) throw new Error("Sign-in changed during publishing.");
    const response = await fetch(url, options);
    if (!response.ok) throw new Error(`ArcGIS request failed (HTTP ${response.status}).`);
    const result = await response.json();
    if (signedInCredential !== credential) throw new Error("Sign-in changed during publishing.");
    if (!result || typeof result !== "object") throw new Error("ArcGIS returned an invalid response.");
    if (result.error) throw new Error(result.error.message || "ArcGIS rejected the request.");
    return result;
  };
  const post = (url, body) => request(url, { method: "POST", body });
  $("publish-synthetic").disabled = true;
  const fields = [
    { name: "OBJECTID", alias: "OBJECTID", type: "esriFieldTypeOID", nullable: false, editable: false },
    { name: "incident_id", alias: "Incident ID", type: "esriFieldTypeString", length: 20 },
    { name: "incident_date", alias: "Incident date", type: "esriFieldTypeDate", length: 8 },
    { name: "crime_type", alias: "Crime type", type: "esriFieldTypeString", length: 30 },
    { name: "offense", alias: "Offense", type: "esriFieldTypeString", length: 100 },
    { name: "nibrs_code", alias: "NIBRS code", type: "esriFieldTypeString", length: 20 },
    { name: "district", alias: "District", type: "esriFieldTypeString", length: 50 },
    { name: "location", alias: "Location", type: "esriFieldTypeString", length: 100 },
    { name: "mo", alias: "M.O.", type: "esriFieldTypeString", length: 100 },
    { name: "weapon", alias: "Weapon", type: "esriFieldTypeString", length: 50 },
    { name: "victim_count", alias: "Victim count", type: "esriFieldTypeInteger" },
    { name: "suspect_count", alias: "Suspect count", type: "esriFieldTypeInteger" }
  ];
  const createParameters = {
    name,
    description: "Synthetic NIBRS-style crime incidents for the Crime Analysis Workbench prototype.",
    hasStaticData: false,
    maxRecordCount: 2000,
    supportedQueryFormats: "JSON",
    capabilities: "Create,Delete,Query,Update,Editing",
    spatialReference: { wkid: 4326 },
    initialExtent: {
      xmin: -87.75, ymin: 41.70, xmax: -87.55, ymax: 42.02,
      spatialReference: { wkid: 4326 }
    }
  };

  try {
    const createBody = new URLSearchParams({
      name,
      description: createParameters.description,
      tags: "synthetic,crime analysis,NIBRS",
      type: "Feature Service",
      hasStaticData: "false",
      createParameters: JSON.stringify(createParameters),
      f: "json",
      token
    });
    const createResponse = await post(`${appConfig.portalUrl}/sharing/rest/content/users/${encodeURIComponent(username)}/createService`, createBody);
    if (!createResponse.success) throw new Error("Hosted service creation failed.");
    if (typeof createResponse.itemId === "string" && createResponse.itemId) {
      createdItemId = createResponse.itemId;
      $("item-id").value = createdItemId;
    }
    if (!createdItemId || typeof createResponse.encodedServiceURL !== "string" ||
        !createResponse.encodedServiceURL.includes("/rest/services/")) {
      throw new Error("Hosted service creation did not return the required item ID and service URL.");
    }

    let serviceUrl;
    try {
      serviceUrl = new URL(createResponse.encodedServiceURL);
    } catch {
      throw new Error("The hosted service URL is invalid.");
    }
    if (serviceUrl.protocol !== "https:" || !serviceUrl.hostname.endsWith(".arcgis.com") ||
        serviceUrl.username || serviceUrl.password || serviceUrl.search || serviceUrl.hash) {
      throw new Error("The hosted service URL must be an HTTPS ArcGIS Online service.");
    }
    serviceUrl = serviceUrl.href.replace(/\/$/, "");
    const adminUrl = serviceUrl.replace("/rest/services/", "/rest/admin/services/");
    const layerDefinition = {
      name: "Synthetic Incidents",
      geometryType: "esriGeometryPoint",
      spatialReference: { wkid: 4326 },
      fields,
      objectIdField: "OBJECTID",
      drawingInfo: {
        renderer: {
          type: "simple",
          symbol: { type: "esriSMS", style: "esriSMSCircle", size: 7, color: [242, 169, 0, 255], outline: { color: [7, 24, 36, 255], width: 1 } }
        }
      }
    };
    const addDefinitionBody = new URLSearchParams({
      addToDefinition: JSON.stringify({ layers: [layerDefinition] }),
      f: "json",
      token
    });
    const addDefinitionResponse = await post(`${adminUrl}/addToDefinition`, addDefinitionBody);
    if (addDefinitionResponse.success !== true) throw new Error("The hosted layer definition was not confirmed.");

    const featuresBody = new URLSearchParams({
      f: "json",
      token,
      features: JSON.stringify(features)
    });
    const addFeaturesResponse = await post(`${serviceUrl}/0/addFeatures`, featuresBody);
    if (!Array.isArray(addFeaturesResponse.addResults) ||
        addFeaturesResponse.addResults.length !== features.length ||
        addFeaturesResponse.addResults.some((result) => !result || result.success !== true)) {
      throw new Error("ArcGIS did not confirm every synthetic feature was added.");
    }
    const item = await request(`${appConfig.portalUrl}/sharing/rest/content/items/${encodeURIComponent(createdItemId)}?f=json`,
      { headers: { Authorization: `Bearer ${token}` } });
    let itemServiceUrl;
    try {
      itemServiceUrl = new URL(item.url).href.replace(/\/$/, "");
    } catch {
      throw new Error("The published item's service URL could not be verified.");
    }
    if (typeof item.owner !== "string" || item.owner.toLowerCase() !== username.toLowerCase() ||
        item.access !== "private" || item.id !== createdItemId ||
        item.type !== "Feature Service" || itemServiceUrl !== serviceUrl) {
      throw new Error("The item's identity, service, owner, or private access could not be verified.");
    }
    const countResult = await post(`${serviceUrl}/0/query`,
      new URLSearchParams({ f: "json", token, where: "1=1", returnCountOnly: "true" }));
    if (countResult.count !== features.length) {
      throw new Error("The hosted feature count does not match the synthetic dataset.");
    }

    $("publish-status").textContent = `Published item ${createdItemId}; owner, private item access, and ${features.length.toLocaleString()} features verified.`;
    showAlert(`Published synthetic hosted feature layer item ${createdItemId}.`);
  } catch (error) {
    $("publish-status").textContent = createdItemId
      ? `Publishing or verification failed. Item ${createdItemId} may be incomplete; review it in ArcGIS Online. No automatic cleanup was performed.`
      : "Publishing failed; an item may have been created if the response was lost. Review your ArcGIS Online content.";
    showAlert(error?.message || "Hosted feature publishing failed.", "danger");
  } finally {
    $("publish-synthetic").disabled = false;
  }
}

function toggleTheme() {
  const dark = document.documentElement.classList.contains("calcite-mode-dark");
  document.documentElement.classList.toggle("calcite-mode-dark", !dark);
  document.documentElement.classList.toggle("calcite-mode-light", dark);
  localStorage.setItem("crime-app-theme", dark ? "light" : "dark");
  document.querySelector('meta[name="theme-color"]').content = dark ? "#F7F7F7" : "#071824";
}

function applySavedTheme() {
  const mode = localStorage.getItem("crime-app-theme") || "dark";
  document.documentElement.classList.toggle("calcite-mode-dark", mode === "dark");
  document.documentElement.classList.toggle("calcite-mode-light", mode === "light");
  document.querySelector('meta[name="theme-color"]').content = mode === "dark" ? "#071824" : "#F7F7F7";
}

function applyCurrentDatasetFilters() {
  sourceRevision++;
  workingSetRequest++;
  try {
    if (workingStatus !== "ready" && !workingSet && mappingState !== null && !syntheticRecords.length) throw new Error("No dataset is ready.");
    const records = getFilteredRecords();
    updateSyntheticMap(records);
  } catch (error) {
    clearWorkingResults("No working records: correct the filter values.");
    showAlert(error.message, "danger");
  }
}

function useSyntheticDataset() {
  sourceRevision++;
  workingSetRequest++;
  clearWorkingResults("Switching to synthetic dataset...", "loading");
  workingSet = null;
  mappingState = setSyntheticMappings();
  if (activeFeatureLayer) {
    view.map.remove(activeFeatureLayer);
    activeFeatureLayer = null;
  }
  $("apply-filter").disabled = false;
  $("reset-filter").disabled = false;
  refreshCrimeChoices(syntheticRecords);
  applyCurrentDatasetFilters();
  showAlert("Synthetic dataset restored.");
}

function renderTemporalReport(report, title = "Temporal profile", maxDates = Infinity) {
  if (!report) return `<p>No completed ${escapeHtml(title.toLowerCase())} is included.</p>`;
  const { profile } = report;
  const periods = report.periods || { label: null, bins: profile.daily_counts };
  const header = Array.from({ length: 24 }, (_, hour) =>
    `<th scope="col">${String(hour).padStart(2, "0")}</th>`).join("");
  const rows = Array.from({ length: 7 }, (_, day) => {
    const bins = profile.counts.slice(day * 24, (day + 1) * 24);
    return `<tr><th scope="row">${escapeHtml(bins[0].weekday)}</th>` +
      bins.map((bin) => `<td>${escapeHtml(bin.count)}</td>`).join("") + "</tr>";
  }).join("");
  const dailyRows = periods.bins.slice(0, maxDates).map((bin) =>
    `<tr><th scope="row">${escapeHtml(bin.date)}</th><td>${escapeHtml(bin.count)}</td></tr>`).join("");
  const truncation = periods.bins.length > maxDates
    ? `; showing the first ${maxDates} of ${periods.bins.length} ${periods.label ? "periods" : "dates"}` : "";
  const caption = periods.label
    ? `Counts by ${periods.label}; periods without incidents are omitted`
    : "Daily counts; dates without incidents are omitted";
  const timeline = dailyRows
    ? `<table><caption>${escapeHtml(caption + truncation)}</caption><thead><tr><th scope="col">${periods.label ? "Period" : "Date"}</th><th scope="col">Incidents</th></tr></thead><tbody>${dailyRows}</tbody></table>`
    : "<p>No valid timestamps in the applied working set.</p>";
  const summary = profile.summary;
  return `<section><h2>${escapeHtml(title)}</h2>` +
    `<p>Source: ${escapeHtml(report.sourceLabel)}. Completed: ${escapeHtml(report.createdAt)}. ` +
    `${report.mappedField ? `Mapped date field: ${escapeHtml(report.mappedField)}. ` : ""}` +
    `Fixed UTC offset: ${escapeHtml(profile.timezone_offset_minutes)} minutes; daylight-saving changes are not applied. ` +
    `${escapeHtml(summary.valid_records)} valid, ${escapeHtml(summary.missing_timestamps)} missing, ` +
    `${escapeHtml(summary.invalid_records)} invalid.</p>` +
    `<table class="hourly"><caption>Incident counts by weekday and hour</caption><thead><tr><th scope="col">Weekday</th>${header}</tr></thead><tbody>${rows}</tbody></table>` +
    `${timeline}</section>`;
}

function renderSummaryReport(report, title, fieldLabels, method) {
  if (!report) return `<p>No completed result for ${escapeHtml(title)} is included.</p>`;
  const { content } = report;
  const headers = content.columns.map((column) => `<th scope="col">${escapeHtml(column)}</th>`).join("");
  const rows = content.rows.map((row) => `<tr>${row.map((cell, index) => index === 0
    ? `<th scope="row">${escapeHtml(cell)}</th>` : `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("");
  return `<section><h2>${escapeHtml(title)}</h2>` +
    `<p>Source: ${escapeHtml(report.sourceLabel)}. Field: ${escapeHtml(fieldLabels[report.field])}. ` +
    `Completed: ${escapeHtml(report.createdAt)}.</p><p>${escapeHtml(method)}</p>` +
    content.notes.map((note) => `<p>${escapeHtml(note)}</p>`).join("") +
    `<table><caption>${escapeHtml(content.caption)}</caption><thead><tr>${headers}</tr></thead><tbody>${rows}</tbody></table></section>`;
}

function renderBeforeAfterReport(report) {
  if (!report) return "<p>No completed local before/after comparison is included.</p>";
  const { values, counts } = report;
  const percent = counts.percentChange === null
    ? "undefined (before count is zero)" : `${counts.percentChange.toFixed(1)}%`;
  return `<section><h2>Before/after incident counts (local descriptive)</h2>` +
    `<p>Source: ${escapeHtml(report.sourceLabel)}. Mapped date field: ${escapeHtml(report.mappedField)}. ` +
    `Completed: ${escapeHtml(report.createdAt)}.</p>` +
    `<p>Before [${escapeHtml(values[0])}, ${escapeHtml(values[1])}): ${escapeHtml(counts.before)} incidents. ` +
    `After [${escapeHtml(values[2])}, ${escapeHtml(values[3])}): ${escapeHtml(counts.after)} incidents. ` +
    `Equal duration: ${escapeHtml(counts.durationSeconds)} seconds each. ` +
    `Difference (after minus before): ${escapeHtml(counts.difference)}. Percent change: ${escapeHtml(percent)}.</p>` +
    `<p>Applied records: ${escapeHtml(counts.total)}; valid timestamps outside both periods: ${escapeHtml(counts.outside)}; ` +
    `missing/blank timestamps: ${escapeHtml(counts.missing)}; invalid timestamps: ${escapeHtml(counts.invalid)}.</p>` +
    "<p>Descriptive counts only, not rates, causation, impact, or predictions. Source coverage and completeness are not verified; " +
    "zero does not establish no incidents occurred. Applied filters can exclude records in either period and active date, weekday, or time filters exclude " +
    "missing or invalid dates. Source normalization can turn invalid dates into blanks, so missing and invalid counts describe " +
    "normalized applied records, not necessarily original values.</p></section>";
}

function selectedReportRecords() {
  const ids = $("working-feature-table").highlightIds?.toArray() || [];
  if (!ids.length || ids.length > 100) {
    throw new Error("Select 1 to 100 incidents in the applied feature table before exporting incident summaries.");
  }
  const records = new Map(appliedRecords.map((record) => [record.OBJECTID, record]));
  if (records.size !== appliedRecords.length || new Set(ids).size !== ids.length ||
      ids.some((id) => !records.has(id))) {
    throw new Error("The selected incidents could not be verified in the applied working set.");
  }
  return ids.map((id) => records.get(id));
}

function renderIncidentSummaries(records, scope) {
  const printable = (value) => value == null || String(value).trim() === "" ? "Not available" : String(value);
  const locations = new Map();
  for (const record of scope) {
    const key = normalizeLocationText(record.location);
    if (!key) continue;
    if (!locations.has(key)) locations.set(key, []);
    locations.get(key).push(record);
  }
  return `<p class="caveat">Partial incident summaries: maps, photos, people and vehicle details, ` +
    `other related-record analysis, and fields not listed here are not included. Verify source records independently.</p>` +
    records.map((record, index) => {
      const fields = [
        ["Incident ID", record.incident_id],
        ["Working-set ID", record.OBJECTID],
        ...(workingSet ? [["Source object ID", record.source_object_id]] : []),
        ["Incident timestamp (UTC)", record.incident_date],
        ["Crime type", record.crime_type],
        ["Offense", record.offense],
        ["District", record.district],
        ["Location", record.location],
        ["M.O.", record.mo],
        ["Weapon", record.weapon],
        ["Victim count", record.victim_count],
        ["Suspect count", record.suspect_count]
      ];
      const rows = fields.map(([label, value]) =>
        `<tr><th scope="row">${escapeHtml(label)}</th><td>${escapeHtml(printable(value))}</td></tr>`).join("");
      const key = normalizeLocationText(record.location);
      const matches = key ? locations.get(key) : null;
      let related;
      if (!matches) {
        related = "<p>Location text is unavailable; matching records cannot be determined.</p>";
      } else {
        const otherCount = matches.length - 1;
        const shown = [];
        for (const match of matches) {
          if (match.OBJECTID !== record.OBJECTID) shown.push(match);
          if (shown.length === 10) break;
        }
        related = `<p>${otherCount} other applied records have matching location text. ` +
          `Showing ${shown.length} in working-set order. Matching uses JavaScript lowercase and normalizes whitespace, not full Unicode case folding; ` +
          `it does not verify an address, physical location, or relationship.</p>` +
          (shown.length ? `<table><caption>Other records with matching location text</caption>` +
            `<thead><tr><th scope="col">Incident ID</th><th scope="col">Working-set ID</th>` +
            `${workingSet ? '<th scope="col">Source object ID</th>' : ""}</tr></thead><tbody>` +
            shown.map((match) => `<tr><td>${escapeHtml(printable(match.incident_id))}</td>` +
              `<td>${escapeHtml(match.OBJECTID)}</td>` +
              `${workingSet ? `<td>${escapeHtml(printable(match.source_object_id))}</td>` : ""}</tr>`).join("") +
            `</tbody></table>` : "");
      }
      return `<article class="incident-summary"><h2>Selected incident ${index + 1}</h2>` +
        `<table><caption>Incident fields</caption><tbody>${rows}</tbody></table>` +
        `<section class="matching-location"><h3>Matching location text</h3>${related}</section></article>`;
    }).join("");
}

function renderLocationTextProfile(profile, mapping) {
  const { summary, incident_hours: hours, offenses } = profile;
  const percentage = (summary.share_of_nonblank_locations * 100).toLocaleString(undefined, {
    minimumFractionDigits: 2, maximumFractionDigits: 2
  });
  const hourRows = hours.bins.map(({ hour, count }) =>
    `<tr><th scope="row">${String(hour).padStart(2, "0")}:00</th><td>${escapeHtml(count)}</td></tr>`).join("");
  const offenseSection = offenses.available
    ? `<p>${escapeHtml(offenses.nonblank_records)} matching records have a nonblank offense; ` +
      `${escapeHtml(offenses.missing_records)} are missing. Showing ${escapeHtml(offenses.displayed_groups)} ` +
      `of ${escapeHtml(offenses.groups.length)} groups; undisplayed groups account for ${escapeHtml(offenses.other_records)} records.` +
      `${offenses.cutoff_tie ? " A tie spans the display cutoff." : ""}</p>` +
      `<table class="location-profile-table"><caption>Offense descriptions among matching records</caption>` +
      `<thead><tr><th scope="col">Offense text</th><th scope="col">Records</th></tr></thead><tbody>` +
      offenses.groups.slice(0, offenses.display_limit).map(({ value, count }) =>
        `<tr><th scope="row">${escapeHtml(value)}</th><td>${escapeHtml(count)}</td></tr>`).join("") +
      `</tbody></table>`
    : "<p>Offense descriptions are unavailable because no offense field is mapped.</p>";
  return `<section><h2>Location text profile (partial)</h2>` +
    `<p>Requested location text: ${escapeHtml(profile.requested_text)}. Mapped location field: ${escapeHtml(mapping.location)}; ` +
    `mapped incident date field: ${escapeHtml(mapping.incidentDate)}; mapped offense field: ${escapeHtml(mapping.offense || "Not mapped")}.</p>` +
    `<p>${escapeHtml(summary.matching_records)} of ${escapeHtml(summary.nonblank_locations)} nonblank location-text records match ` +
    `(${escapeHtml(percentage)}%, rounded to two decimals). ${escapeHtml(summary.missing_locations)} of ` +
    `${escapeHtml(summary.total_records)} applied records have missing or blank location text. ` +
    `Rank: ${escapeHtml(summary.rank)} of ${escapeHtml(summary.distinct_groups)} distinct text groups; ` +
    `${escapeHtml(summary.tied_groups)} ${summary.tied_groups === 1 ? "group has" : "groups have"} the same count, including this one.</p>` +
    `<p>UTC timestamps among matching records: ${escapeHtml(hours.valid_records)} valid, ` +
    `${escapeHtml(hours.missing_timestamps)} missing or blank, ${escapeHtml(hours.invalid_timestamps)} invalid.</p>` +
    `<table class="location-profile-table"><caption>Matching incident timestamps by UTC hour</caption>` +
    `<thead><tr><th scope="col">UTC hour</th><th scope="col">Records</th></tr></thead><tbody>${hourRows}</tbody></table>` +
    offenseSection + `<p>${escapeHtml(profile.method)}</p><p>${escapeHtml(profile.limitations)}</p></section>`;
}

function exportPdfReport() {
  if (workingStatus !== "ready" || !appliedFilters) return;
  const reportType = $("report-type").value;
  let selectedRecords = null;
  let locationProfile = null;
  if (reportType === "incidents") {
    try {
      selectedRecords = selectedReportRecords();
    } catch (error) {
      showAlert(error.message, "warning");
      return;
    }
  } else if (reportType === "location-text-profile") {
    try {
      const snapshot = window.crimeAnalysisDataFoundation.getSnapshot();
      locationProfile = {
        profile: localLocationTextProfile(snapshot, $("report-location-text").value),
        mapping: snapshot.mapping
      };
    } catch (error) {
      showAlert(error.message, "warning");
      return;
    }
  } else if (reportType !== "patterns") {
    showAlert("Choose a supported report type.", "warning");
    return;
  }
  const start = appliedFilters.start;
  const end = appliedFilters.end;
  const weekday = appliedFilters.weekday === "all" ? "All days" :
    appliedFilters.weekday[0].toUpperCase() + appliedFilters.weekday.slice(1);
  const time = appliedFilters.startTime
    ? `${appliedFilters.startTime} to ${appliedFilters.endTime} (start inclusive, end exclusive${appliedFilters.startTime > appliedFilters.endTime ? "; crosses midnight" : ""})`
    : "All hours";
  const crime = appliedFilters.crime;
  const text = appliedFilters.text.trim();
  const count = $("incident-count").textContent;
  const patternText = Array.from($("pattern-list").children, (card) =>
    `${card.querySelector("strong").textContent}: ${card.lastChild.textContent}`
  ).join("\n") || "No patterns detected.";
  const title = selectedRecords ? "Selected Incident Summaries (partial)" :
    locationProfile ? "Location Text Profile (partial)" : "Pattern Report";
  const headingFields = [
    ["Agency", $("report-agency").value],
    ["Analyst", $("report-analyst").value],
    ["Handling", $("report-banner").value]
  ].filter(([, value]) => typeof value === "string" && value.trim())
    .map(([label, value]) => `<strong>${escapeHtml(label)}:</strong> ${escapeHtml(value.trim())}<br>`).join("");
  const reportContent = selectedRecords ? renderIncidentSummaries(selectedRecords, appliedRecords) :
    locationProfile ? renderLocationTextProfile(locationProfile.profile, locationProfile.mapping) :
    `<h2>Detected patterns</h2><p>${escapeHtml(patternText).replace(/\n/g, "<br>")}</p>` +
    renderTemporalReport(getTemporalReport()) +
    renderTemporalReport(getLocalTemporalReport(), "Local temporal profile", 366) +
    renderSummaryReport(getLocalDailyTrendReport(), "Local daily trend",
      { incident_date: "Incident date" },
      "Descriptive OLS slope of daily applied counts over inclusive UTC days; not a forecast, significance test, or causal finding.") +
    renderSummaryReport(getLocalSyntheticGridReport(), "Synthetic projected square-grid counts",
      { grid: "Fixed-origin projected grid" },
      "Built-in synthetic records only, projected locally to EPSG:32616. Counts do not establish hot spots, rates, geographic coverage, or operational findings.") +
    renderSummaryReport(getLocalSeriesCandidatesReport(), "Synthetic space-time candidate groups",
      { space_time: "Incident UTC timestamps and EPSG:32616 meter distances (transitive groups)" },
      "Built-in synthetic records only. Transitive threshold groups are not validated series, identity resolution, evidence of relationships, significance, risk, or predictions.") +
    renderBeforeAfterReport(getBeforeAfterReport()) +
    renderSummaryReport(getGroupedBeforeAfterReport(), "Grouped before/after counts",
      { district: "District", crime_type: "Crime type", offense: "Offense description", location: "Location text" },
      "Descriptive counts by text value only; not verified geographic areas, rates, impact, causation, or predictions.") +
    renderSummaryReport(getConcentrationReport(), "80/20 group concentration",
      { district: "District", crime_type: "Crime type", offense: "Offense description" },
      "Descriptive counts of synthetic groups only. Top-fifth size is the ceiling of one fifth of observed groups; missing groups are excluded. This does not infer geography, rates, causation, or future outcomes, and is not vendor-equivalent.") +
    renderSummaryReport(getStatisticsReport(), "Descriptive statistics",
      { victim_count: "Victim count", suspect_count: "Suspect count" },
      "Descriptive summaries of synthetic count values only; not rates, causation, or future outcomes.") +
    renderSummaryReport(getLocalStatisticsReport(), "Local count statistics",
      { victim_count: "Victim count", suspect_count: "Suspect count" },
      "Descriptive summaries of applied count values only; not rates, causation, or predictions.") +
    renderSummaryReport(getLocalDataSummaryReport(), "Local field summary",
      { fields: "Mapped normalized incident fields" },
      "Quality counts describe applied rows and normalized values, not verified source completeness or unique cases.") +
    renderSummaryReport(getFrequencyReport(), "Frequency table",
      { district: "District", crime_type: "Crime type", offense: "Offense description", location: "Location text" },
      "Counts use all applied records, grouped by trimmed, case-sensitive text values. The table displays at most 200 values. Percentages use nonblank records. Location text is not a verified address; these are not rates, causation, or predictions.");
  const reportWindow = window.open("", "_blank");
  if (!reportWindow) {
    showAlert("Allow popups to export a PDF report.", "warning");
    return;
  }
  reportWindow.document.write(`<!doctype html><html><head><title>${escapeHtml(title)}</title><style>
    body{font-family:Arial,sans-serif;color:#141414;margin:40px} h1{color:#003B5C}
    .meta{border-bottom:1px solid #ccc;padding-bottom:12px}.caveat{background:#f2f2f2;padding:12px}
    table{border-collapse:collapse;margin:12px 0} th,td{border:1px solid #999;padding:4px;text-align:right}
    caption{text-align:left;font-weight:bold}.hourly{font-size:8px}.hourly th,.hourly td{padding:2px}
    .incident-summary th,.incident-summary td{text-align:left;white-space:pre-wrap;overflow-wrap:anywhere}
    .location-profile-table th,.location-profile-table td{overflow-wrap:anywhere}
    .location-profile-table th:first-child{text-align:left}
    @media print{.incident-summary:not(:last-of-type){break-after:page}}
  </style></head><body><h1>Crime Analysis Workbench — ${escapeHtml(title)}</h1>
  <div class="meta">${headingFields}<strong>Created (UTC):</strong> ${escapeHtml(new Date().toISOString())}<br><strong>Scope:</strong> ${escapeHtml(start || "Any start")} to ${escapeHtml(end || "Any end")} (browser-local dates)<br><strong>Weekday:</strong> ${escapeHtml(weekday)} (browser-local time, including daylight-saving changes; each incident's local calendar day)<br><strong>Time of day:</strong> ${escapeHtml(time)} (browser-local)<br><strong>Browser time zone at filter application:</strong> ${escapeHtml(appliedFilters.browserTimeZone)}<br><strong>Crime type:</strong> ${escapeHtml(crime)}<br><strong>Text filter:</strong> ${escapeHtml(text || "None")}<br><strong>Incidents:</strong> ${escapeHtml(count)}<br>${selectedRecords ? `<strong>Selected incidents:</strong> ${selectedRecords.length}<br>` : ""}<strong>Excluded for missing or invalid dates:</strong> ${escapeHtml(appliedExcludedMissingDate)} (among records matching other filters)<br><strong>Source:</strong> ${escapeHtml(workingSet ? workingSet.sourceLabel : "Synthetic dataset")}${workingSet ? `<br><strong>Item ID:</strong> ${escapeHtml(workingSet.itemId)}<br><strong>Sublayer:</strong> ${escapeHtml(workingSet.sublayerId)}` : ""}</div>
  ${reportContent}
  <p class="caveat"><strong>Caution:</strong> Exploratory analysis only. Not a prediction or a finding of causation. Independent verification is required.</p>
  <script>window.onload=()=>window.print()</script></body></html>`);
  reportWindow.document.close();
}

async function initializeApp() {
  applySavedTheme();
  initializePanes();
  $("app-alert").open = false;
  $("help-modal").open = false;
  $("app-alert").removeAttribute("open");
  $("help-modal").removeAttribute("open");
  setDateControls();
  syntheticRecords = createSyntheticRecords();
  mappingState = setSyntheticMappings();
  workingSet = null;
  await initializeArcGIS();
  refreshCrimeChoices(syntheticRecords);
  updateSyntheticMap(getFilteredRecords());
  window.crimeAnalysisDataFoundation = Object.freeze({
    getSnapshot: () => ({
      source: workingSet ? workingSet.source : "synthetic",
      sourceLabel: workingSet ? workingSet.sourceLabel : "Synthetic dataset",
      itemId: workingSet ? workingSet.itemId : null,
      sublayerId: workingSet ? workingSet.sublayerId : null,
      provenance: workingSet ? { ...workingSet.provenance } : null,
      revision: snapshotRevision,
      status: workingStatus,
      mapping: mappingState ? { ...mappingState.mappings } : {},
      uncertainties: mappingState ? { ...mappingState.uncertainties } : {},
      incomplete: !!(workingSet && workingSet.incomplete),
      excludedMissingDate: appliedExcludedMissingDate,
      filters: appliedFilters ? { ...appliedFilters } : null,
      records: appliedRecords.map((record) => ({ ...record }))
    }),
    getFilteredRecords: () => appliedRecords.map((record) => ({ ...record })),
    getMapping: () => (mappingState ? { ...mappingState.mappings } : {})
  });
  if ($("report-location-option") && $("report-location-text")) {
    $("report-location-option").disabled = false;
  }
  const temporalWorkflow = initializeTemporalWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSignedIn: () => !!signedInCredential,
    loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js"),
    toolUrl: appConfig.temporalProfileWebToolUrl,
    trustedOrigins: appConfig.trustedWebToolOrigins,
    runButton: $("temporal-run"),
    cancelButton: $("temporal-cancel"),
    offsetInput: $("temporal-offset"),
    status: $("temporal-status"),
    summary: $("temporal-summary"),
    grid: $("temporal-grid"),
    timeline: $("temporal-timeline")
  });
  getTemporalReport = temporalWorkflow.getReport;
  const localTemporalWorkflow = initializeLocalTemporalWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    offsetInput: $("local-temporal-offset"),
    intervalInput: $("local-temporal-interval"),
    runButton: $("local-temporal-run"),
    status: $("local-temporal-status"),
    summary: $("local-temporal-summary"),
    grid: $("local-temporal-grid"),
    timeline: $("local-temporal-timeline")
  });
  getLocalTemporalReport = localTemporalWorkflow.getReport;
  const loadSyntheticProjection = async () => {
    const [SpatialReference, projectOperator] = await window.$arcgis.import([
      "@arcgis/core/geometry/SpatialReference.js",
      "@arcgis/core/geometry/operators/projectOperator.js"
    ]);
    return { Point, SpatialReference, projectOperator };
  };
  const gridWorkflow = initializeLocalSyntheticGridWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    loadProjection: loadSyntheticProjection,
    sizeInput: $("synthetic-grid-size"),
    runButton: $("synthetic-grid-run"),
    status: $("synthetic-grid-status"),
    results: $("synthetic-grid-results")
  });
  getLocalSyntheticGridReport = gridWorkflow.getReport;
  const seriesWorkflow = initializeLocalSeriesCandidatesWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    loadProjection: loadSyntheticProjection,
    timeInput: $("synthetic-series-time"),
    distanceInput: $("synthetic-series-distance"),
    runButton: $("synthetic-series-run"),
    status: $("synthetic-series-status"),
    results: $("synthetic-series-results"),
    selectIncident: selectWorkingIncident
  });
  getLocalSeriesCandidatesReport = seriesWorkflow.getReport;
  const dailyTrendWorkflow = initializeLocalDailyTrend({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    startInput: $("daily-trend-start"),
    endInput: $("daily-trend-end"),
    runButton: $("daily-trend-run"),
    status: $("daily-trend-status"),
    results: $("daily-trend-results")
  });
  getLocalDailyTrendReport = dailyTrendWorkflow.getReport;
  const beforeAfterWorkflow = initializeBeforeAfterWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    beforeStart: $("before-after-before-start"),
    beforeEnd: $("before-after-before-end"),
    afterStart: $("before-after-after-start"),
    afterEnd: $("before-after-after-end"),
    runButton: $("before-after-run"),
    status: $("before-after-status"),
    results: $("before-after-results")
  });
  getBeforeAfterReport = beforeAfterWorkflow.getReport;
  if ($("grouped-before-after-field")) {
    const groupedBeforeAfter = initializeGroupedBeforeAfter({
      getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
      fieldInput: $("grouped-before-after-field"),
      beforeStart: $("grouped-before-after-before-start"),
      beforeEnd: $("grouped-before-after-before-end"),
      afterStart: $("grouped-before-after-after-start"),
      afterEnd: $("grouped-before-after-after-end"),
      runButton: $("grouped-before-after-run"),
      status: $("grouped-before-after-status"),
      results: $("grouped-before-after-results")
    });
    getGroupedBeforeAfterReport = groupedBeforeAfter.getReport;
    $("grouped-before-after-run").disabled = false;
  }
  initializeAoristicWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSignedIn: () => !!signedInCredential,
    loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js"),
    toolUrl: appConfig.aoristicProfileWebToolUrl,
    trustedOrigins: appConfig.trustedWebToolOrigins,
    runButton: $("aoristic-run"),
    cancelButton: $("aoristic-cancel"),
    offsetInput: $("aoristic-offset"),
    status: $("aoristic-status"),
    results: $("aoristic-results")
  });
  const concentrationWorkflow = initializeConcentrationWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSignedIn: () => !!signedInCredential,
    loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js"),
    toolUrl: appConfig.concentration8020WebToolUrl,
    trustedOrigins: appConfig.trustedWebToolOrigins,
    runButton: $("concentration-run"),
    cancelButton: $("concentration-cancel"),
    groupInput: $("concentration-group"),
    status: $("concentration-status"),
    results: $("concentration-results")
  });
  getConcentrationReport = concentrationWorkflow.getReport;
  const statisticsWorkflow = initializeDescriptiveStatisticsWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSignedIn: () => !!signedInCredential,
    loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js"),
    toolUrl: appConfig.descriptiveStatisticsWebToolUrl,
    trustedOrigins: appConfig.trustedWebToolOrigins,
    runButton: $("statistics-run"),
    cancelButton: $("statistics-cancel"),
    attributeInput: $("statistics-attribute"),
    status: $("statistics-status"),
    results: $("statistics-results")
  });
  getStatisticsReport = statisticsWorkflow.getReport;
  const localStatisticsWorkflow = initializeLocalCountStatistics({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    fieldInput: $("local-statistics-attribute"),
    runButton: $("local-statistics-run"),
    status: $("local-statistics-status"),
    results: $("local-statistics-results")
  });
  getLocalStatisticsReport = localStatisticsWorkflow.getReport;
  if ($("local-data-summary-run")) {
    const dataSummary = initializeLocalDataSummary({
      getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
      runButton: $("local-data-summary-run"),
      status: $("local-data-summary-status"),
      results: $("local-data-summary-results")
    });
    getLocalDataSummaryReport = dataSummary.getReport;
    $("local-data-summary-run").disabled = false;
  }
  const frequencyWorkflow = initializeFrequencyTable({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    fieldInput: $("frequency-field"),
    runButton: $("frequency-run"),
    status: $("frequency-status"),
    results: $("frequency-results")
  });
  getFrequencyReport = frequencyWorkflow.getReport;
  initializeNearRepeatWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSignedIn: () => !!signedInCredential,
    loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js"),
    loadProjection: loadSyntheticProjection,
    toolUrl: appConfig.nearRepeatWebToolUrl,
    trustedOrigins: appConfig.trustedWebToolOrigins,
    runButton: $("near-repeat-run"),
    cancelButton: $("near-repeat-cancel"),
    distanceInput: $("near-repeat-distance"),
    timeInput: $("near-repeat-time"),
    permutationsInput: $("near-repeat-permutations"),
    seedInput: $("near-repeat-seed"),
    status: $("near-repeat-status"),
    results: $("near-repeat-results")
  });
  initializeNarrativeSearchWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSignedIn: () => !!signedInCredential,
    loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js"),
    toolUrl: appConfig.narrativeSearchWebToolUrl,
    trustedOrigins: appConfig.trustedWebToolOrigins,
    runButton: $("narrative-run"),
    cancelButton: $("narrative-cancel"),
    includeInput: $("narrative-include"),
    excludeInput: $("narrative-exclude"),
    wholeWordInput: $("narrative-whole-word"),
    status: $("narrative-status"),
    results: $("narrative-results"),
    selectRecord: selectNarrativeIncident
  });
  // Older cached markup may omit the disclosure attributes.
  for (const id of ["local-lexicon-run", "local-regex-run"]) {
    const block = $(id)?.closest("calcite-block");
    if (block) block.collapsible = true;
  }
  initializeLocalLexiconWorkflow({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    termsInput: $("local-lexicon-terms"),
    excludeInput: $("local-lexicon-exclude"),
    runButton: $("local-lexicon-run"),
    status: $("local-lexicon-status"),
    results: $("local-lexicon-results"),
    selectIncident: selectWorkingIncident
  });
  const regexControls = {
    patternInput: $("local-regex-pattern"),
    ignoreCaseInput: $("local-regex-ignore-case"),
    runButton: $("local-regex-run"),
    cancelButton: $("local-regex-cancel"),
    status: $("local-regex-status"),
    results: $("local-regex-results")
  };
  if (Object.values(regexControls).every(Boolean)) {
    initializeLocalRegexWorkflow({
      ...regexControls,
      getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
      selectIncident: selectWorkingIncident
    });
  } else if (Object.values(regexControls).some(Boolean)) {
    console.error("Local regex search controls are incomplete.");
    showAlert("Local regex search controls are incomplete. Refresh the app.", "warning");
  }
  $("local-lexicon-run").disabled = false;
  initializeProximitySearch({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    isSnapshotCurrent: (revision) => workingStatus === "ready" &&
      !(workingSet && workingSet.incomplete) && snapshotRevision === revision,
    getSelectedIds: () => $("working-feature-table").highlightIds?.toArray() || [],
    selectIncident: selectWorkingIncident,
    loadGeodetic: async () => ({
      Point,
      geodeticDistanceOperator: await window.$arcgis.import("@arcgis/core/geometry/operators/geodeticDistanceOperator.js")
    }),
    setMapResults: showProximityGraphics,
    originButton: $("proximity-origin"),
    runButton: $("proximity-run"),
    mapButton: $("proximity-map"),
    distanceInput: $("proximity-distance"),
    timeInput: $("proximity-time"),
    directionInput: $("proximity-direction"),
    originStatus: $("proximity-origin-status"),
    status: $("proximity-status"),
    results: $("proximity-results")
  });
  initializeConvexHull({
    getSnapshot: () => window.crimeAnalysisDataFoundation.getSnapshot(),
    getSelectedIds: () => $("working-feature-table").highlightIds?.toArray() || [],
    selectionTarget: $("working-feature-table"),
    loadOperator: async () => {
      const [Multipoint, convexHullOperator] = await window.$arcgis.import([
        "@arcgis/core/geometry/Multipoint.js",
        "@arcgis/core/geometry/operators/convexHullOperator.js"
      ]);
      return { Multipoint, convexHullOperator };
    },
    setMapHull: showConvexHull,
    runButton: $("hull-run"),
    clearButton: $("hull-clear"),
    status: $("hull-status")
  });

  $("apply-filter").addEventListener("click", () => {
    applyCurrentDatasetFilters();
  });
  $("reset-filter").addEventListener("click", () => {
    $("start-date").value = isoDate(daysAgo(14));
    $("end-date").value = isoDate(new Date());
    $("weekday-filter").value = "all";
    $("start-time").value = "";
    $("end-time").value = "";
    $("crime-filter").value = "all";
    $("text-filter").value = "";
    applyCurrentDatasetFilters();
  });
  $("view-mode").addEventListener("calciteSegmentedControlChange", (event) => {
    clearFeatureSelection();
    applyViewMode(activeFeatureLayer || syntheticLayer, event.target.value);
  });
  $("finish-sketching").addEventListener("click", () => $("map-sketch").cancel());
  $("clear-sketches").addEventListener("click", () => {
    $("map-sketch").cancel();
    sketchLayer.removeAll();
  });
  $("signin-button").addEventListener("click", handleSignIn);
  $("signout-button").addEventListener("click", portalSignOut);
  $("theme-button").addEventListener("click", toggleTheme);
  $("help-button").addEventListener("click", () => {
    $("help-modal").classList.add("help-open");
    $("help-modal").open = true;
  });
  $("close-help").addEventListener("click", () => {
    $("help-modal").open = false;
    $("help-modal").classList.remove("help-open");
  });
  $("load-item").addEventListener("click", loadPortalItem);
  $("use-synthetic").addEventListener("click", useSyntheticDataset);
  $("publish-synthetic").addEventListener("click", publishSyntheticLayer);
  $("export-pdf").addEventListener("click", exportPdfReport);
}

initializeApp().catch((error) => {
  console.error(error);
  showAlert("The app could not initialize. Check the browser console and SDK loading.", "danger");
});
