import { rejectDuplicateJsonKeys } from "./web-tool.js";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const HOUR_MS = 3600000;
const METHOD = "Each valid [start, end) interval contributes one unit, proportional to elapsed microseconds in each fixed-offset weekday/hour bin. No daylight-saving adjustment or date filter.";

function exactKeys(value, keys) {
  return value && typeof value === "object" && !Array.isArray(value) &&
    Object.keys(value).length === keys.length &&
    keys.every((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function timestamp(value) {
  if (typeof value !== "string" ||
      !/^(?!0000)\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(value)) {
    throw new Error("Every synthetic interval must have a canonical UTC timestamp.");
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime()) || date.toISOString() !== value) {
    throw new Error("Every synthetic interval must have a valid UTC timestamp.");
  }
  return date.getTime();
}

function validOffset(offset) {
  return Number.isInteger(offset) && offset >= -840 && offset <= 840;
}

export function aoristicParameters(records, offset) {
  if (!Array.isArray(records) || records.length > 5000) {
    throw new Error("The applied synthetic working set must contain at most 5,000 records; none are sampled.");
  }
  if (!validOffset(offset)) throw new Error("Enter a whole-number UTC offset from -840 to 840 minutes.");
  const ids = new Set();
  const intervals = records.map((record) => {
    if (!Number.isSafeInteger(record?.OBJECTID) || record.OBJECTID < 1 || ids.has(record.OBJECTID)) {
      throw new Error("Synthetic records must have unique positive working-set IDs.");
    }
    ids.add(record.OBJECTID);
    const start = timestamp(record.incident_date);
    const end = new Date(start + (30 + ((record.OBJECTID - 1) % 8) * 30) * 60000);
    const endText = end.toISOString();
    timestamp(endText);
    return { start: record.incident_date, end: endText };
  });
  const intervalsJson = JSON.stringify(intervals);
  if (intervalsJson.length > 2_000_000) throw new Error("The synthetic interval input exceeds the Notebook limit.");
  const parameters = { intervals_json: intervalsJson, timezone_offset_minutes: offset };
  expectedProfile(parameters);
  return parameters;
}

function expectedProfile(parameters) {
  if (!parameters || !validOffset(parameters.timezone_offset_minutes) ||
      typeof parameters.intervals_json !== "string" || parameters.intervals_json.length > 2_000_000) {
    throw new Error("The submitted aoristic parameters are invalid.");
  }
  let intervals;
  try {
    intervals = JSON.parse(parameters.intervals_json);
    rejectDuplicateJsonKeys(parameters.intervals_json);
  } catch {
    throw new Error("The submitted interval JSON is invalid or ambiguous.");
  }
  if (!Array.isArray(intervals) || intervals.length > 5000) {
    throw new Error("The submitted interval array is invalid.");
  }
  const expected = Array(168).fill(0);
  let segments = 0;
  for (const interval of intervals) {
    if (!exactKeys(interval, ["start", "end"])) throw new Error("A submitted interval has unexpected fields.");
    const start = timestamp(interval.start);
    const end = timestamp(interval.end);
    const duration = end - start;
    if (duration <= 0 || duration > 366 * 24 * HOUR_MS) {
      throw new Error("A submitted interval has an invalid duration.");
    }
    let cursor = start;
    while (cursor < end) {
      if (++segments > 200000) throw new Error("The submitted intervals exceed the Notebook work limit.");
      const local = cursor + parameters.timezone_offset_minutes * 60000;
      const localDate = new Date(local);
      if (localDate.getUTCFullYear() < 1 || localDate.getUTCFullYear() > 9999) {
        throw new Error("An interval is outside the representable fixed-offset date range.");
      }
      const boundary = (Math.floor(local / HOUR_MS) + 1) * HOUR_MS;
      const piece = Math.min(end - cursor, boundary - local);
      expected[((localDate.getUTCDay() + 6) % 7) * 24 + localDate.getUTCHours()] += piece / duration;
      cursor += piece;
    }
    const localEnd = new Date(end + parameters.timezone_offset_minutes * 60000);
    if (localEnd.getUTCFullYear() < 1 || localEnd.getUTCFullYear() > 9999) {
      throw new Error("An interval is outside the representable fixed-offset date range.");
    }
  }
  return { expected, segments, total: intervals.length };
}

export function parseAoristicResult(raw, parameters) {
  if (typeof raw !== "string" || raw.length > 1_000_000) {
    throw new Error("The aoristic web tool returned invalid or oversized JSON.");
  }
  let result;
  try {
    result = JSON.parse(raw);
    rejectDuplicateJsonKeys(raw);
  } catch {
    throw new Error("The aoristic web tool returned invalid or ambiguous JSON.");
  }
  const { expected, segments, total } = expectedProfile(parameters);
  const summaryKeys = ["total_records", "valid_records", "missing_intervals", "invalid_intervals",
    "too_long_intervals", "hour_segments"];
  if (!exactKeys(result, ["timezone_offset_minutes", "method", "summary", "weights"]) ||
      result.timezone_offset_minutes !== parameters.timezone_offset_minutes || result.method !== METHOD ||
      !exactKeys(result.summary, summaryKeys) ||
      result.summary.total_records !== total || result.summary.valid_records !== total ||
      result.summary.missing_intervals !== 0 || result.summary.invalid_intervals !== 0 ||
      result.summary.too_long_intervals !== 0 || result.summary.hour_segments !== segments ||
      !Array.isArray(result.weights) || result.weights.length !== 168) {
    throw new Error("The aoristic web tool returned an inconsistent summary.");
  }
  result.weights.forEach((bin, index) => {
    const value = bin?.weight;
    if (!exactKeys(bin, ["weekday", "weekday_index", "hour", "weight"]) ||
        bin.weekday !== DAYS[Math.floor(index / 24)] || bin.weekday_index !== Math.floor(index / 24) ||
        bin.hour !== index % 24 || !Number.isFinite(value) || value < 0 ||
        Math.abs(value - expected[index]) > 1e-10 + Math.abs(expected[index]) * 1e-12) {
      throw new Error("The aoristic web tool returned weights that do not match the submitted intervals.");
    }
  });
  return result;
}
