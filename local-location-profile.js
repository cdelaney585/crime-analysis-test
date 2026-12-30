import { localTimestamp } from "./temporal-profile.js";

const MAX_RECORDS = 10000;
const MAX_VALUE = 50000;
const MAX_OFFENSE_VALUE = 1000;
const MAX_TOTAL = 4000000;
const DISPLAY_LIMIT = 20;

export function normalizeLocationText(value) {
  return typeof value === "string" ? value.trim().replace(/\s+/g, " ").toLowerCase() : "";
}

function mapped(mapping, name) {
  const value = mapping?.[name];
  if (value != null && typeof value !== "string") {
    throw new Error("Mapped field names must be strings or missing.");
  }
  return typeof value === "string" && value.trim() !== "";
}

export function localLocationTextProfile(snapshot, requestedText) {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot) ||
      snapshot.status !== "ready" || snapshot.incomplete !== false ||
      !Number.isSafeInteger(snapshot.revision) || snapshot.revision < 0 ||
      !Array.isArray(snapshot.records)) {
    throw new Error("A complete ready snapshot with a nonnegative safe integer revision and records array is required.");
  }
  if (snapshot.records.length > MAX_RECORDS) {
    throw new Error("At most 10,000 applied records are allowed; none are sampled or truncated.");
  }
  if (typeof requestedText !== "string" || !requestedText.trim() || requestedText.length > 500) {
    throw new Error("The requested location text must be nonblank and at most 500 UTF-16 code units.");
  }
  if (!mapped(snapshot.mapping, "location") || !mapped(snapshot.mapping, "incidentDate")) {
    throw new Error("Location and incident date fields must be mapped.");
  }
  const offenseMapped = mapped(snapshot.mapping, "offense");
  const target = normalizeLocationText(requestedText);
  const groups = new Map();
  const matching = [];
  let missingLocation = 0;
  let locationTextUnits = 0;
  for (const record of snapshot.records) {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      throw new Error("An applied record is invalid; no result was computed.");
    }
    const value = record.location;
    if (value != null && typeof value !== "string") {
      throw new Error("An applied location value is not text.");
    }
    if (typeof value === "string") {
      if (value.length > MAX_VALUE) {
        throw new Error("A location value exceeds 50,000 UTF-16 code units.");
      }
      locationTextUnits += value.length;
      if (locationTextUnits > MAX_TOTAL) {
        throw new Error("Combined location text exceeds 4,000,000 UTF-16 code units.");
      }
    }
    const key = normalizeLocationText(value);
    if (!key) {
      missingLocation++;
      continue;
    }
    groups.set(key, (groups.get(key) || 0) + 1);
    if (key === target) matching.push(record);
  }
  if (!matching.length) {
    throw new Error("No applied records match the requested location text.");
  }

  const hours = Array.from({ length: 24 }, (_, hour) => ({ hour, count: 0 }));
  let validDates = 0;
  let missingDates = 0;
  let invalidDates = 0;
  let offenseTextUnits = 0;
  let missingOffenses = 0;
  const offenseGroups = new Map();
  for (const record of matching) {
    const value = record.incident_date;
    if (value == null || (typeof value === "string" && !value.trim())) {
      missingDates++;
    } else {
      const date = typeof value === "string" ? localTimestamp(value, 0) : null;
      if (date) {
        hours[date.getUTCHours()].count++;
        validDates++;
      } else {
        invalidDates++;
      }
    }
    if (!offenseMapped) continue;
    const offense = record.offense;
    if (offense != null && typeof offense !== "string") {
      throw new Error("A matching offense value is not text.");
    }
    if (typeof offense === "string") {
      if (offense.trim() && offense.length > MAX_OFFENSE_VALUE) {
        throw new Error("A nonblank matching offense value exceeds 1,000 UTF-16 code units.");
      }
      offenseTextUnits += offense.length;
      if (offenseTextUnits > MAX_TOTAL) {
        throw new Error("Combined matching offense text exceeds 4,000,000 UTF-16 code units.");
      }
    }
    const label = typeof offense === "string" ? offense.trim() : "";
    if (!label) {
      missingOffenses++;
    } else {
      offenseGroups.set(label, (offenseGroups.get(label) || 0) + 1);
    }
  }
  const sortedOffenses = Array.from(offenseGroups, ([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count || (a.value < b.value ? -1 : a.value > b.value ? 1 : 0));
  const displayed = sortedOffenses.slice(0, DISPLAY_LIMIT);
  const displayedRecords = displayed.reduce((sum, group) => sum + group.count, 0);
  const nonblankLocations = snapshot.records.length - missingLocation;
  const rank = 1 + Array.from(groups.values()).filter(count => count > matching.length).length;
  const tiedGroups = Array.from(groups.values()).filter(count => count === matching.length).length;
  return {
    revision: snapshot.revision,
    requested_text: requestedText,
    summary: {
      total_records: snapshot.records.length,
      nonblank_locations: nonblankLocations,
      missing_locations: missingLocation,
      matching_records: matching.length,
      share_of_nonblank_locations: matching.length / nonblankLocations,
      rank,
      tied_groups: tiedGroups,
      distinct_groups: groups.size
    },
    incident_hours: {
      timezone: "UTC", bins: hours, valid_records: validDates,
      missing_timestamps: missingDates, invalid_timestamps: invalidDates
    },
    offenses: offenseMapped ? {
      available: true, groups: sortedOffenses, missing_records: missingOffenses,
      nonblank_records: matching.length - missingOffenses,
      display_limit: DISPLAY_LIMIT, displayed_groups: displayed.length,
      other_groups: sortedOffenses.length - displayed.length,
      displayed_records: displayedRecords,
      other_records: matching.length - missingOffenses - displayedRecords,
      cutoff_tie: sortedOffenses.length > DISPLAY_LIMIT &&
        sortedOffenses[DISPLAY_LIMIT - 1].count === sortedOffenses[DISPLAY_LIMIT].count
    } : { available: false },
    method: "Explicitly partial location-text profile of all applied rows, without sampling. " +
      "Location grouping uses JavaScript trim(), replace(/\\s+/g, ' '), and toLowerCase(), not full Unicode case folding; for example, ß and SS remain distinct. " +
      "Location text is not a verified address or physical place. " +
      "Rank is one plus the number of groups with greater counts; the share uses nonblank location rows. " +
      "Matching timestamps use strict ISO timestamps and UTC hours, not local time. " +
      "Matching offense labels are trimmed and case-sensitive, sorted by count descending then value ascending; a later report may display only the first 20 groups. " +
      "Inclusive limits are 10,000 rows, 50,000 UTF-16 units per location value, 1,000 per nonblank matching offense value, and 4,000,000 units separately for all location text and matching offense text.",
    limitations: "This report is incomplete and is not a geographical area or vendor-equivalent result. " +
      "It describes only the applied, normalized records; filters and source coverage may exclude records or obscure missing and invalid timestamps, and coverage is not verified. " +
      "Text matches do not establish identity or a physical location. Counts are not rates, causal explanations, forecasts, or identity claims. " +
      "Each nonblank matching offense string is limited to 1,000 UTF-16 code units before trimming; all matching offense strings, including blanks, are limited to 4,000,000 combined. " +
      "At most 20 offense labels can be displayed within 20,000 UTF-16 code units."
  };
}
