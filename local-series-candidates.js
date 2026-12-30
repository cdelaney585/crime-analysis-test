import { parseStrictJson } from "./local-strict-json.js";

const MAX_RECORDS = 250;
const MAX_RECORD_ID_CHARACTERS = 128;
const MAX_COORDINATE_MAGNITUDE_METERS = 1_000_000_000;
const MAX_TIME_THRESHOLD_SECONDS = 31_536_000;
const MAX_DISTANCE_THRESHOLD_METERS = 100_000;
const MAX_PAIR_WORK = MAX_RECORDS * (MAX_RECORDS - 1) / 2;
const MAX_INPUT_CHARACTERS = 262_144;
const MAX_OUTPUT_CHARACTERS = 1_000_000;
const TIMESTAMP_PATTERN =
  /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?Z$/;

class NumberToken {
  constructor(text) { this.text = text; }
}

function boundedPositiveNumber(value, name, maximum) {
  if (typeof value !== "number" || !Number.isFinite(value) ||
      value <= 0 || value > maximum) {
    throw new Error(`${name} must be finite, positive, and within its bound`);
  }
  return value;
}

function compareElapsedWithSeconds(elapsedMicroseconds, threshold) {
  const text = String(threshold);
  const match = /^(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/i.exec(text);
  if (!match) throw new Error("invalid time threshold");
  const fraction = match[2] || "";
  const coefficient = BigInt(match[1] + fraction);
  const exponent = Number(match[3] || 0) - fraction.length;
  if (exponent >= 0) {
    return elapsedMicroseconds <= coefficient * 10n ** BigInt(exponent + 6);
  }
  return elapsedMicroseconds * 10n ** BigInt(-exponent) <= coefficient * 1_000_000n;
}

function timestampMicroseconds(value) {
  if (typeof value !== "string") throw new Error("timestamp must be ISO-8601 UTC text ending in Z");
  const match = TIMESTAMP_PATTERN.exec(value);
  if (!match) throw new Error("timestamp must be ISO-8601 UTC text ending in Z");
  const [year, month, day, hour, minute, second] =
    match.slice(1, 7).map(Number);
  if (year === 0) throw new Error("timestamp is not a valid UTC date and time");
  const fraction = (match[7] || "").padEnd(6, "0");
  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  date.setUTCHours(hour, minute, second, Number(fraction.slice(0, 3)));
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 ||
      date.getUTCDate() !== day || date.getUTCHours() !== hour ||
      date.getUTCMinutes() !== minute || date.getUTCSeconds() !== second ||
      date.getUTCMilliseconds() !== Number(fraction.slice(0, 3))) {
    throw new Error("timestamp is not a valid UTC date and time");
  }
  return BigInt(date.getTime()) * 1000n + BigInt(fraction.slice(3));
}

function coordinate(value, name) {
  if (!(value instanceof NumberToken)) throw new Error(`${name} must be a finite JSON number`);
  const number = Number(value.text);
  if (!Number.isFinite(number) || Math.abs(number) > MAX_COORDINATE_MAGNITUDE_METERS) {
    throw new Error(`${name} must be finite and within its coordinate bound`);
  }
  return number;
}

function recordId(value) {
  if (typeof value !== "string" || !value || value.trim() !== value ||
      [...value].length > MAX_RECORD_ID_CHARACTERS ||
      /[\u0000-\u001f\u007f-\u009f]/.test(value)) {
    throw new Error("source_record_id must be nonblank trimmed text of at most 128 characters without control characters");
  }
  return value;
}

function hasExactRecordFields(record) {
  const fields = ["source_record_id", "timestamp", "x", "y"];
  return record !== null && typeof record === "object" &&
    !Array.isArray(record) && !(record instanceof NumberToken) &&
    Object.keys(record).length === fields.length &&
    fields.every((field) => Object.hasOwn(record, field));
}

/**
 * Compute local synthetic-only distance/time candidate pairs and transitive
 * connected components. Options must explicitly include synthetic: true,
 * maxTimeSeconds, maxDistanceMeters, and maxRecords (0 through 250).
 * Coordinates are interpreted as caller-supplied planar projected meters.
 */
export function localSeriesCandidates(recordsJson, options) {
  if (!options || options.synthetic !== true) {
    throw new Error("synthetic must be explicitly true");
  }
  if (typeof recordsJson !== "string") {
    throw new Error("records_json must be a JSON string containing an array");
  }
  if (recordsJson.length > MAX_INPUT_CHARACTERS) {
    throw new Error("records_json exceeds the character limit");
  }
  const maxTimeSeconds = boundedPositiveNumber(
    options.maxTimeSeconds, "max_time_seconds", MAX_TIME_THRESHOLD_SECONDS
  );
  const maxDistanceMeters = boundedPositiveNumber(
    options.maxDistanceMeters, "max_distance_meters", MAX_DISTANCE_THRESHOLD_METERS
  );
  const maxRecords = options.maxRecords;
  if (typeof maxRecords !== "number" || !Number.isInteger(maxRecords) ||
      maxRecords < 0 || maxRecords > MAX_RECORDS) {
    throw new Error(`max_records must be an integer from 0 through ${MAX_RECORDS}`);
  }

  let records;
  try { records = parseStrictJson(recordsJson, (token) => new NumberToken(token), 64); }
  catch (_) { throw new Error("records_json must be valid JSON without duplicate keys"); }
  if (!Array.isArray(records)) throw new Error("records_json must contain an array");
  if (records.length > maxRecords) {
    throw new Error("records exceed max_records; no partial result returned");
  }
  const pairWork = records.length * (records.length - 1) / 2;
  if (pairWork > MAX_PAIR_WORK) {
    throw new Error("record pairs exceed the work limit; no partial result returned");
  }

  const ids = [];
  const timestamps = [];
  const coordinates = [];
  const seenIds = new Set();
  for (let index = 0; index < records.length; index++) {
    const record = records[index];
    if (!hasExactRecordFields(record)) {
      throw new Error(`each record must contain exactly source_record_id, timestamp, x, and y (record ${index})`);
    }
    const id = recordId(record.source_record_id);
    if (seenIds.has(id)) throw new Error("source_record_id values must be unique");
    seenIds.add(id);
    ids.push(id);
    timestamps.push(timestampMicroseconds(record.timestamp));
    coordinates.push([
      coordinate(record.x, "x"),
      coordinate(record.y, "y")
    ]);
  }

  const adjacency = records.map(() => []);
  const pairs = [];
  for (let left = 0; left < records.length - 1; left++) {
    for (let right = left + 1; right < records.length; right++) {
      const elapsedMicroseconds = timestamps[left] >= timestamps[right]
        ? timestamps[left] - timestamps[right]
        : timestamps[right] - timestamps[left];
      const dx = coordinates[left][0] - coordinates[right][0];
      const dy = coordinates[left][1] - coordinates[right][1];
      const distanceMeters = Math.hypot(dx, dy);
      if (compareElapsedWithSeconds(elapsedMicroseconds, maxTimeSeconds) &&
          distanceMeters <= maxDistanceMeters) {
        pairs.push({
          left_input_index: left,
          right_input_index: right,
          left_source_record_id: ids[left],
          right_source_record_id: ids[right],
          elapsed_seconds: Number(elapsedMicroseconds) / 1_000_000,
          distance_meters: distanceMeters
        });
        adjacency[left].push(right);
        adjacency[right].push(left);
      }
    }
  }

  const componentFor = new Array(records.length).fill(-1);
  const candidateGroups = [];
  for (let start = 0; start < records.length; start++) {
    if (componentFor[start] !== -1 || adjacency[start].length === 0) continue;
    const componentIndex = candidateGroups.length;
    const stack = [start];
    const members = [];
    componentFor[start] = componentIndex;
    while (stack.length) {
      const current = stack.pop();
      members.push(current);
      for (const neighbor of adjacency[current]) {
        if (componentFor[neighbor] === -1) {
          componentFor[neighbor] = componentIndex;
          stack.push(neighbor);
        }
      }
    }
    members.sort((a, b) => a - b);
    const memberSet = new Set(members);
    candidateGroups.push({
      candidate_group_index: componentIndex,
      source_record_ids: members.map((index) => ids[index]),
      member_count: members.length,
      qualifying_pair_count: pairs.filter(
        (pair) => memberSet.has(pair.left_input_index)
      ).length
    });
  }
  const unmatchedSingletons = ids.filter((_, index) => adjacency[index].length === 0);

  const result = {
    method: "deterministic undirected space-time threshold components",
    pair_rule: "Each unordered pair qualifies exactly when absolute elapsed integer microseconds divided by 1000000 is less than or equal to the decimal value of String(maxTimeSeconds), and planar Euclidean distance from Math.hypot on binary floating-point x/y values is less than or equal to maxDistanceMeters.",
    numeric_precision: "Timestamps must be UTC ISO-8601 text ending in Z with seconds and up to six fractional digits. JavaScript Date has millisecond precision; this implementation retains the first three fractional digits through Date and the remaining three as an integer microsecond remainder. Time inclusion compares exact integer microseconds to the decimal represented by String(maxTimeSeconds); elapsed_seconds is a binary floating-point Number and can round. Coordinates and distance thresholds use binary floating-point Numbers; Math.hypot or arithmetic can round, and runtimes may differ by a last bit from Python math.hypot near the distance boundary.",
    scope: "Synthetic-only descriptive computation over caller-supplied records. The caller-declared synthetic nature is not verified. Coordinates are interpreted as planar projected x/y meters; coordinate system, projection, and units are not verified or transformed.",
    interpretation: "Connected components are transitive and can contain members that do not directly satisfy both pair thresholds. This is not identity resolution, statistical significance, prediction, evidence of relationships, validated series detection, or vendor equivalence.",
    warnings: [
      "Caller-declared synthetic nature is not verified; do not supply real records.",
      "Coordinate system, projection, planar suitability, axis interpretation, and meter units are caller-asserted and are not verified or transformed.",
      "JavaScript Date has millisecond precision; the accepted timestamp fractions are limited to six digits and the sub-millisecond remainder is retained as integer microseconds. Reported elapsed_seconds is a floating-point Number.",
      "Coordinates, thresholds, subtraction, and Math.hypot use binary floating-point; rounding near the distance boundary may change pair inclusion, and last-bit results may differ from Python math.hypot across runtimes.",
      "Transitive components can contain members that are not directly similar under both thresholds.",
      "This is not identity resolution, statistical significance, prediction, evidence of relationships, validated series detection, or vendor equivalence."
    ],
    parameters: {
      max_time_seconds: maxTimeSeconds,
      max_distance_meters: maxDistanceMeters,
      time_comparison: "absolute elapsed seconds <= threshold",
      distance_comparison: "planar Euclidean meters <= threshold",
      max_records: maxRecords,
      max_time_threshold_seconds: MAX_TIME_THRESHOLD_SECONDS,
      max_distance_threshold_meters: MAX_DISTANCE_THRESHOLD_METERS
    },
    input_counts: {
      records: records.length,
      qualifying_pairs: pairs.length,
      candidate_groups: candidateGroups.length,
      unmatched_singletons: unmatchedSingletons.length
    },
    candidate_groups: candidateGroups,
    pairs,
    unmatched_singletons: unmatchedSingletons,
    limits: {
      max_records: maxRecords,
      absolute_max_records: MAX_RECORDS,
      max_pair_work: MAX_PAIR_WORK,
      max_records_json_characters: MAX_INPUT_CHARACTERS,
      max_output_characters: MAX_OUTPUT_CHARACTERS
    }
  };
  if (JSON.stringify(result).length > MAX_OUTPUT_CHARACTERS) {
    throw new Error("output exceeds the character limit; no partial result returned");
  }
  return result;
}
