import { appConfig } from "./config.js";

const $arcgisReady = new Promise((resolve) => {
  if (window.$arcgis) resolve(window.$arcgis);
  else window.addEventListener("load", () => resolve(window.$arcgis));
});

let mapElement;
let view;
let GraphicsLayer;
let Graphic;
let Point;
let FeatureLayer;
let PopupTemplate;
let SimpleMarkerSymbol;
let HeatmapRenderer;
let SimpleRenderer;
let ClassBreaksRenderer;
let identityManager;
let OAuthInfo;
let Portal;
let port;
let syntheticRecords = [];
let graphicsLayer;
let activeFeatureLayer;
let signedInCredential = null;

const $ = (id) => document.getElementById(id);

function appBaseUrl() {
  const path = location.pathname.endsWith("/") ? location.pathname : location.pathname.replace(/[^/]*$/, "");
  return `${location.origin}${path}`;
}

function showAlert(message, kind = "info") {
  $("app-alert").kind = kind;
  $("alert-message").textContent = message;
  $("app-alert").open = true;
}

function isoDate(date) {
  return date.toISOString().slice(0, 10);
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
    "@arcgis/core/layers/GraphicsLayer.js",
    "@arcgis/core/layers/FeatureLayer.js",
    "@arcgis/core/PopupTemplate.js",
    "@arcgis/core/symbols/SimpleMarkerSymbol.js",
    "@arcgis/core/renderers/HeatmapRenderer.js",
    "@arcgis/core/renderers/SimpleRenderer.js",
    "@arcgis/core/renderers/ClassBreaksRenderer.js",
    "@arcgis/core/identity/IdentityManager.js",
    "@arcgis/core/identity/OAuthInfo.js",
    "@arcgis/core/portal/Portal.js"
  ]);
  [
    Graphic,
    Point,
    GraphicsLayer,
    FeatureLayer,
    PopupTemplate,
    SimpleMarkerSymbol,
    HeatmapRenderer,
    SimpleRenderer,
    ClassBreaksRenderer,
    identityManager,
    OAuthInfo,
    Portal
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
  graphicsLayer = new GraphicsLayer({ title: "Synthetic incidents" });
  view.map.add(graphicsLayer);

  if (appConfig.appId.startsWith("REPLACE")) {
    $("signin-button").title = "Register OAuth app ID in config.js";
  } else {
    const oauthInfo = new OAuthInfo({
      appId: appConfig.appId,
      portalUrl: appConfig.portalUrl,
      popupCallbackUrl: `${appBaseUrl()}oauth-callback.html`,
      flowType: "auto"
    });
    identityManager.registerOAuthInfos([oauthInfo]);
  }

  port = new Portal({ url: appConfig.portalUrl });
  port.load().catch(() => showAlert("Could not verify the configured ArcGIS organization.", "warning"));

  checkSignIn();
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
  await port.load();
  const credential = signedInCredential;
  if (!credential) return;
  const info = credential.userId ? await port.getUser(credential.userId) : null;
  $("signin-button").hidden = true;
  $("signout-button").hidden = false;
  $("user-status").textContent = credential.userId ? `Signed in: ${credential.userId}` : "Signed in";
  port.credential = credential;
  port.authMode = "immediate";
  if (info?.username) $("user-status").textContent = `Signed in: ${info.username}`;
}

async function portalSignOut() {
  if (signedInCredential) {
    identityManager.destroyCredentials();
  }
  signedInCredential = null;
  setSignedOut();
  showAlert("App credentials cleared. This does not necessarily end another ArcGIS browser session.");
}

function setSignedOut() {
  $("signin-button").hidden = false;
  $("signout-button").hidden = true;
  $("user-status").textContent = "Signed out";
}

function getFilteredRecords() {
  const start = $("start-date").value ? new Date(`${$("start-date").value}T00:00:00`) : daysAgo(14);
  const end = $("end-date").value ? new Date(`${$("end-date").value}T23:59:59`) : new Date();
  const crime = $("crime-filter").value;
  const text = $("text-filter").value.trim().toLowerCase();
  return syntheticRecords.filter((record) => {
    const date = new Date(record.incident_date);
    if (date < start || date > end) return false;
    if (crime !== "all" && record.crime_type !== crime) return false;
    if (text) {
      const haystack = `${record.offense} ${record.mo} ${record.weapon} ${record.location} ${record.district}`.toLowerCase();
      if (!haystack.includes(text)) return false;
    }
    return true;
  });
}

function setHeatMode(enabled) {
  if (!graphicsLayer) return;
  graphicsLayer.renderer = enabled
    ? new HeatmapRenderer({
        colorStops: [
          { color: "rgba(0,0,0,0)", ratio: 0 },
          { color: "#003B5C", ratio: 0.25 },
          { color: "#F2A900", ratio: 0.55 },
          { color: "#FFFFFF", ratio: 1 }
        ],
        radius: 12,
        maxDensity: 0.035,
        minDensity: 0
      })
    : new SimpleRenderer({
        symbol: new SimpleMarkerSymbol({
          style: "circle",
          size: 7,
          color: "#F2A900",
          outline: { color: "#071824", width: 1 }
        })
      });
}

function updateSyntheticMap(records) {
  if (!graphicsLayer) return;
  graphicsLayer.removeAll();

  const graphics = records.map((record) => new Graphic({
    geometry: new Point({ longitude: record.longitude, latitude: record.latitude }),
    attributes: record,
    popupTemplate: new PopupTemplate({
      title: "{incident_id} — {offense}",
      content: [{
        type: "fields",
        fieldInfos: [
          { fieldName: "incident_date", label: "Incident date" },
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
    })
  }));
  graphicsLayer.addMany(graphics);
  setHeatMode($("view-mode").value === "heat");
  updateChartsAndPatterns(records);
}

function counted(values) {
  return values.reduce((map, value) => {
    map[value] = (map[value] || 0) + 1;
    return map;
  }, {});
}

function renderBars(containerId, counts, maxRows = 6) {
  const container = $(containerId);
  container.replaceChildren();
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, maxRows);
  const max = Math.max(...entries.map(([, count]) => count), 1);
  entries.forEach(([label, count]) => {
    const row = document.createElement("div");
    row.className = "bar-row";
    row.innerHTML = `<span>${label}</span><div class="bar-track"><div class="bar-fill" style="width:${(count / max) * 100}%"></div></div><strong>${count}</strong>`;
    container.append(row);
  });
}

function getTimeBucket(dateText) {
  const hour = new Date(dateText).getHours();
  if (hour < 6) return "00–05";
  if (hour < 12) return "06–11";
  if (hour < 18) return "12–17";
  return "18–23";
}

function gridKey(record) {
  const lat = (Math.floor(record.latitude / 0.02) * 0.02).toFixed(3);
  const lon = (Math.floor(record.longitude / 0.02) * 0.02).toFixed(3);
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
      title: "Recurring grid concentration",
      detail: `${topGrid[1]} incidents fall in the grid centered near ${Number(lat).toFixed(2)}, ${Number(lon).toFixed(2)}.`
    });
  }

  const patternList = $("pattern-list");
  patternList.replaceChildren();
  patterns.forEach((pattern) => {
    const card = document.createElement("div");
    card.className = "pattern-card";
    card.innerHTML = `<strong>${pattern.title}</strong>${pattern.detail}`;
    patternList.append(card);
  });
  $("pattern-count").textContent = patterns.length;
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
  try {
    activeFeatureLayer = new FeatureLayer({ portalItem: { id: itemId } });
    await activeFeatureLayer.load();
    view.map.removeAll();
    view.map.add(activeFeatureLayer);
    graphicsLayer = null;
    const count = await activeFeatureLayer.queryFeatureCount();
    $("incident-count").textContent = count.toLocaleString();
    showAlert(`Loaded portal layer: ${activeFeatureLayer.title}`);
  } catch (error) {
    showAlert(error?.message || "The portal item could not be loaded.", "danger");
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
  const username = signedInCredential.userId;
  if (!username) {
    showAlert("ArcGIS user identity is unavailable.", "danger");
    return;
  }

  $("publish-status").textContent = "Creating private hosted feature service...";
  const name = `CrimeAnalysisSynthetic_${Date.now()}`;
  const token = signedInCredential.token;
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
    const createResponse = await fetch(`${appConfig.portalUrl}/sharing/rest/content/users/${encodeURIComponent(username)}/createService`, {
      method: "POST",
      body: createBody
    }).then((r) => r.json());
    if (!createResponse.success) throw new Error(createResponse.error?.message || "Hosted service creation failed.");

    const serviceUrl = createResponse.encodedServiceURL;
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
    const addDefinitionResponse = await fetch(`${adminUrl}/addToDefinition`, {
      method: "POST",
      body: addDefinitionBody
    }).then((r) => r.json());
    if (addDefinitionResponse.error) throw new Error(addDefinitionResponse.error.message);

    const featuresBody = new URLSearchParams({
      f: "json",
      token,
      features: JSON.stringify(syntheticFeatures())
    });
    const addFeaturesResponse = await fetch(`${serviceUrl}/0/addFeatures`, {
      method: "POST",
      body: featuresBody
    }).then((r) => r.json());
    if (addFeaturesResponse.error) throw new Error(addFeaturesResponse.error.message);

    $("item-id").value = createResponse.itemId;
    $("publish-status").textContent = `Published private item ${createResponse.itemId}.`;
    showAlert(`Published hosted feature layer item ${createResponse.itemId}.`);
  } catch (error) {
    $("publish-status").textContent = "Publishing failed.";
    showAlert(error?.message || "Hosted feature publishing failed.", "danger");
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

function exportPdfReport() {
  const start = $("start-date").value;
  const end = $("end-date").value;
  const count = $("incident-count").textContent;
  const patternText = $("pattern-list").innerText || "No patterns detected.";
  const reportWindow = window.open("", "_blank");
  if (!reportWindow) {
    showAlert("Allow popups to export a PDF report.", "warning");
    return;
  }
  reportWindow.document.write(`<!doctype html><html><head><title>Crime Pattern Report</title><style>
    body{font-family:Arial,sans-serif;color:#141414;margin:40px} h1{color:#003B5C}
    .meta{border-bottom:1px solid #ccc;padding-bottom:12px}.caveat{background:#f2f2f2;padding:12px}
  </style></head><body><h1>Crime Analysis Workbench — Pattern Report</h1>
  <div class="meta"><strong>Scope:</strong> ${start} to ${end}<br><strong>Incidents:</strong> ${count}</div>
  <h2>Detected patterns</h2><p>${patternText.replace(/\n/g, "<br>")}</p>
  <p class="caveat"><strong>Caution:</strong> Exploratory synthetic analysis only. Not a prediction or a finding of causation. Independent verification is required.</p>
  <script>window.onload=()=>window.print()<\\/script></body></html>`);
  reportWindow.document.close();
}

async function initializeApp() {
  applySavedTheme();
  $("app-alert").open = false;
  $("help-modal").open = false;
  $("app-alert").removeAttribute("open");
  $("help-modal").removeAttribute("open");
  setDateControls();
  syntheticRecords = createSyntheticRecords();
  await initializeArcGIS();
  updateSyntheticMap(getFilteredRecords());

  $("apply-filter").addEventListener("click", () => {
    if (activeFeatureLayer) {
      showAlert("Portal layer filtering must be submitted through the portal query controls in the next integration pass.");
      return;
    }
    updateSyntheticMap(getFilteredRecords());
  });
  $("reset-filter").addEventListener("click", () => {
    $("start-date").value = isoDate(daysAgo(14));
    $("end-date").value = isoDate(new Date());
    $("crime-filter").value = "all";
    $("text-filter").value = "";
    updateSyntheticMap(getFilteredRecords());
  });
  $("view-mode").addEventListener("calciteSegmentedControlChange", (event) => {
    setHeatMode(event.target.value === "heat");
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
  $("publish-synthetic").addEventListener("click", publishSyntheticLayer);
  $("export-pdf").addEventListener("click", exportPdfReport);
}

initializeApp().catch((error) => {
  console.error(error);
  showAlert("The app could not initialize. Check the browser console and SDK loading.", "danger");
});
