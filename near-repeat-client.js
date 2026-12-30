const MAX_JSON_CHARS = 262144;
const MAX_EDGE_JSON_CHARS = 4096;
const MAX_EVENTS = 250;
const MAX_PERMUTATIONS = 499;
const MAX_WORK = 12000000;
const MAX_MAGNITUDE = 1e12;
const MAX_SEED = Number.MAX_SAFE_INTEGER;

const RESULT_KEYS = [
  "method", "input_completeness", "coordinate_assumption", "distance_unit",
  "distance_edges", "time_edges_seconds", "pair_counting", "bin_rule",
  "coincident_and_tied_events", "null_model", "permutation_algorithm",
  "permutations", "random_seed", "p_value_convention", "multiple_testing",
  "pair_totals", "cells", "limitations"
];
const CELL_KEYS = [
  "distance_bin_index", "distance_low_inclusive", "distance_high_exclusive",
  "distance_unit", "time_bin_index", "time_low_seconds_inclusive",
  "time_high_seconds_exclusive", "observed_pairs", "permutation_mean_pairs",
  "permutation_counts_at_least_observed", "p_value_upper_tail_plus_one"
];
const FIXED_RESULT_FIELDS = {
  method: "conditional Knox-style unordered event-pair counts with time-label permutation",
  coordinate_assumption: "caller attests x/y are planar projected coordinates in the declared linear unit; CRS is not validated",
  pair_counting: "each unordered pair of distinct rows once; distance and absolute time lag; one cell for each pair within both edge ranges; other pairs outside specified bins",
  bin_rule: "half-open [low, high); first lower edge is 0; exact interior edge enters the bin beginning at that edge; final outer edge is excluded",
  coincident_and_tied_events: "same-place distance 0 and tied-time lag 0 are included in first bins; equal values are retained and permuted as a multiset; duplicate rows remain distinct events",
  null_model: "conditional exchangeability: independently shuffle the observed timestamp multiset over fixed observed locations, preserving both marginal sets; no risk adjustment",
  permutation_algorithm: "Fisher-Yates with SplitMix64 and unbiased rejection-sampled indices; deterministic for this specified algorithm and seed",
  p_value_convention: "one-sided over-representation; (1 + number of generated permutation counts >= observed count)/(permutations + 1); ties count against significance; Monte Carlo minimum 1/(B+1)",
  multiple_testing: "cell p-values are unadjusted; searching multiple bins increases false-positive risk",
  limitations: [
    "The exchangeability null is not a homogeneous-risk correction; spatial/temporal risk heterogeneity, population at risk, reporting, boundaries, and missing events can invalidate its interpretation.",
    "The caller must supply a complete, consistently defined event population, correct timezone-aware timestamps, a projected coordinate plane, and the correct matching linear unit; completeness and CRS cannot be verified from these fields.",
    "Bin widths and edge range are caller-selected; this is a finite-bin test, not a continuous-distance estimator, causal model, forecast, or operational risk score.",
    "The Monte Carlo p-values are not exact enumeration, cells are dependent, and no multiple-comparison correction is applied.",
    "This prototype is not verified for parity with the ArcGIS Near Repeat Calculator or any vendor implementation."
  ]
};

function fail(message) {
  throw new Error(message);
}

function hasExactKeys(value, keys, label) {
  if (!value || typeof value !== "object" || Array.isArray(value) ||
      Reflect.ownKeys(value).length !== keys.length ||
      keys.some(key => !Object.prototype.hasOwnProperty.call(value, key)) ||
      Reflect.ownKeys(value).some(key => typeof key !== "string" || !keys.includes(key))) {
    fail(`${label} has missing or unexpected fields.`);
  }
}

function rejectDuplicateKeys(raw) {
  const stack = [];
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i];
    if (ch === '"') {
      const start = i++;
      while (i < raw.length) {
        if (raw[i] === "\\") i += 2;
        else if (raw[i] === '"') break;
        else i++;
      }
      const parent = stack[stack.length - 1];
      if (parent && parent.keys && parent.expectKey) {
        const key = JSON.parse(raw.slice(start, i + 1));
        if (parent.keys.has(key)) fail("JSON contains a duplicate object key.");
        parent.keys.add(key);
        parent.expectKey = false;
      }
    } else if (ch === "{") {
      stack.push({ keys: new Set(), expectKey: true });
    } else if (ch === "[") {
      stack.push({});
    } else if (ch === "}" || ch === "]") {
      stack.pop();
    } else if (ch === ",") {
      const parent = stack[stack.length - 1];
      if (parent && parent.keys) parent.expectKey = true;
    }
  }
}

function parseJsonText(text, name, limit) {
  if (typeof text !== "string" || !text.length || text.length > limit) {
    fail(`${name} must be nonempty JSON text within the ${limit}-character limit.`);
  }
  try {
    rejectDuplicateKeys(text);
    return JSON.parse(text);
  } catch {
    fail(`${name} must be valid unambiguous JSON.`);
  }
}

function boundedNumber(value, name) {
  if (typeof value !== "number" || !Number.isFinite(value) ||
      Math.abs(value) > MAX_MAGNITUDE) {
    fail(`${name} must be a finite number with absolute value at most 1e12.`);
  }
  return value;
}

function parseEdges(text, name) {
  const edges = parseJsonText(text, name, MAX_EDGE_JSON_CHARS);
  if (!Array.isArray(edges) || edges.length < 2 || edges.length > 11) {
    fail(`${name} must contain 2 to 11 edges.`);
  }
  edges.forEach((value, index) => boundedNumber(value, `${name}[${index}]`));
  if (edges[0] !== 0 || edges.some((value, index) => index > 0 && value <= edges[index - 1])) {
    fail(`${name} must start at 0 and increase strictly.`);
  }
  return edges;
}

function canonicalTimestamp(value, name) {
  if (typeof value !== "string" ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(value) ||
      value.startsWith("0000-")) {
    fail(`${name} must be canonical UTC YYYY-MM-DDTHH:mm:ss.sssZ.`);
  }
  const milliseconds = Date.parse(value);
  if (!Number.isFinite(milliseconds) || new Date(milliseconds).toISOString() !== value) {
    fail(`${name} must be a valid calendar date and time.`);
  }
  return milliseconds;
}

function prepareEvents(projectedEvents) {
  if (!Array.isArray(projectedEvents) ||
      projectedEvents.length < 2 || projectedEvents.length > MAX_EVENTS) {
    fail("projectedEvents must contain 2 to 250 projected events.");
  }
  const events = projectedEvents.map((event, index) => {
    const name = `projectedEvents[${index}]`;
    hasExactKeys(event, ["x", "y", "timestamp"], name);
    return {
      x: boundedNumber(event.x, `${name}.x`),
      y: boundedNumber(event.y, `${name}.y`),
      timestamp: event.timestamp
    };
  });
  const times = events.map((event, index) =>
    canonicalTimestamp(event.timestamp, `projectedEvents[${index}].timestamp`)
  );
  const recordsJson = JSON.stringify(events);
  if (recordsJson.length > MAX_JSON_CHARS) {
    fail(`records_json exceeds the ${MAX_JSON_CHARS}-character Notebook limit.`);
  }
  return { events, times, recordsJson };
}

function parseIntegerText(text, name, minimum, maximum) {
  if (typeof text !== "string" || !/^\d+$/.test(text)) {
    fail(`${name} must be a base-10 nonnegative integer without whitespace.`);
  }
  const value = Number(text);
  if (!Number.isSafeInteger(value) || value < minimum || value > maximum) {
    fail(`${name} must be from ${minimum} to ${maximum}.`);
  }
  return value;
}

function validateJob(params) {
  const keys = [
    "records_json", "distance_edges_json", "time_edges_seconds_json",
    "distance_unit", "permutations", "random_seed"
  ];
  hasExactKeys(params, keys, "Near-repeat parameters");
  if (params.distance_unit !== "meters") {
    fail("distance_unit must be meters for caller-projected EPSG:32616 coordinates.");
  }
  if (!Number.isInteger(params.permutations) ||
      params.permutations < 1 || params.permutations > MAX_PERMUTATIONS) {
    fail("permutations must be an integer from 1 to 499.");
  }
  if (!Number.isSafeInteger(params.random_seed) || params.random_seed < 0 ||
      params.random_seed > MAX_SEED) {
    fail("random_seed must be a nonnegative JavaScript safe integer.");
  }

  const records = parseJsonText(params.records_json, "records_json", MAX_JSON_CHARS);
  if (!Array.isArray(records) || records.length < 2 || records.length > MAX_EVENTS) {
    fail("records_json must contain 2 to 250 projected events.");
  }
  const events = records.map((event, index) => {
    const name = `records_json[${index}]`;
    hasExactKeys(event, ["x", "y", "timestamp"], name);
    return {
      x: boundedNumber(event.x, `${name}.x`),
      y: boundedNumber(event.y, `${name}.y`),
      timestamp: event.timestamp
    };
  });
  const times = events.map((event, index) =>
    canonicalTimestamp(event.timestamp, `records_json[${index}].timestamp`)
  );
  const distanceEdges = parseEdges(params.distance_edges_json, "distance_edges_json");
  const timeEdges = parseEdges(params.time_edges_seconds_json, "time_edges_seconds_json");
  const pairCount = events.length * (events.length - 1) / 2;
  if (pairCount * (params.permutations + 1) > MAX_WORK) {
    fail("event/permutation combination exceeds the 12,000,000 pair-work limit.");
  }
  return { events, times, distanceEdges, timeEdges, pairCount };
}

export function nearRepeatParameters(
  projectedEvents, distanceEdgesText, timeEdgesText, permutationsText, seedText
) {
  const { recordsJson } = prepareEvents(projectedEvents);
  const distanceEdges = parseEdges(distanceEdgesText, "distance edges");
  const timeEdges = parseEdges(timeEdgesText, "time edges");
  const permutations = parseIntegerText(permutationsText, "permutations", 1, MAX_PERMUTATIONS);
  const randomSeed = parseIntegerText(seedText, "random seed", 0, MAX_SEED);
  const pairCount = projectedEvents.length * (projectedEvents.length - 1) / 2;
  if (pairCount * (permutations + 1) > MAX_WORK) {
    fail("event/permutation combination exceeds the 12,000,000 pair-work limit.");
  }
  return {
    records_json: recordsJson,
    distance_edges_json: JSON.stringify(distanceEdges),
    time_edges_seconds_json: JSON.stringify(timeEdges),
    distance_unit: "meters",
    permutations,
    random_seed: randomSeed
  };
}

function binIndex(value, edges) {
  let low = 0, high = edges.length;
  while (low < high) {
    const middle = low + Math.floor((high - low) / 2);
    if (edges[middle] <= value) low = middle + 1;
    else high = middle;
  }
  return low - 1;
}

function sameValue(actual, expected) {
  if (expected === null || typeof expected !== "object") return actual === expected;
  if (Array.isArray(expected)) {
    return Array.isArray(actual) && actual.length === expected.length &&
      expected.every((value, index) => sameValue(actual[index], value));
  }
  if (!actual || typeof actual !== "object" || Array.isArray(actual)) return false;
  const keys = Object.keys(expected);
  return Object.keys(actual).length === keys.length &&
    keys.every(key => Object.prototype.hasOwnProperty.call(actual, key) &&
      sameValue(actual[key], expected[key]));
}

function expectedObserved(job) {
  const distanceBins = job.distanceEdges.length - 1;
  const timeBins = job.timeEdges.length - 1;
  const observed = Array(distanceBins * timeBins).fill(0);
  for (let left = 0; left < job.events.length - 1; left++) {
    for (let right = left + 1; right < job.events.length; right++) {
      const a = job.events[left], b = job.events[right];
      const distanceBin = binIndex(Math.hypot(a.x - b.x, a.y - b.y), job.distanceEdges);
      const timeBin = binIndex(Math.abs(job.times[left] - job.times[right]) / 1000, job.timeEdges);
      if (distanceBin >= 0 && distanceBin < distanceBins &&
          timeBin >= 0 && timeBin < timeBins) {
        observed[distanceBin * timeBins + timeBin]++;
      }
    }
  }
  return observed;
}

function validateResult(result, job, params) {
  hasExactKeys(result, RESULT_KEYS, "Near-repeat result");
  const inputCompleteness = {
    provided_records: job.events.length,
    validated_complete_records: job.events.length,
    missing_or_invalid_records_dropped: 0,
    external_source_completeness_verified: false
  };
  const fixedFields = {
    ...FIXED_RESULT_FIELDS,
    input_completeness: inputCompleteness,
    distance_unit: "meters",
    distance_edges: job.distanceEdges,
    time_edges_seconds: job.timeEdges,
    permutations: params.permutations,
    random_seed: params.random_seed
  };
  for (const [key, expected] of Object.entries(fixedFields)) {
    if (!sameValue(result[key], expected)) {
      fail(`Near-repeat result does not match the submitted job at ${key}.`);
    }
  }

  const expectedCounts = expectedObserved(job);
  const timeBins = job.timeEdges.length - 1;
  const expectedCellCount = (job.distanceEdges.length - 1) * timeBins;
  if (!Array.isArray(result.cells) || result.cells.length !== expectedCellCount) {
    fail("Near-repeat result has missing or fabricated cells.");
  }
  result.cells.forEach((cell, index) => {
    hasExactKeys(cell, CELL_KEYS, `cells[${index}]`);
    const distanceIndex = Math.floor(index / timeBins);
    const timeIndex = index % timeBins;
    const expectedFields = {
      distance_bin_index: distanceIndex,
      distance_low_inclusive: job.distanceEdges[distanceIndex],
      distance_high_exclusive: job.distanceEdges[distanceIndex + 1],
      distance_unit: "meters",
      time_bin_index: timeIndex,
      time_low_seconds_inclusive: job.timeEdges[timeIndex],
      time_high_seconds_exclusive: job.timeEdges[timeIndex + 1],
      observed_pairs: expectedCounts[index]
    };
    for (const [key, expected] of Object.entries(expectedFields)) {
      if (cell[key] !== expected) {
        fail(`Near-repeat result does not reconcile at cells[${index}].${key}.`);
      }
    }
    const mean = cell.permutation_mean_pairs;
    if (typeof mean !== "number" || !Number.isFinite(mean) ||
        mean < 0 || mean > job.pairCount) {
      fail(`cells[${index}].permutation_mean_pairs must be finite and within pair-count bounds.`);
    }
    const meanTotal = mean * params.permutations;
    const meanTolerance = 8 * Number.EPSILON * Math.max(1, Math.abs(meanTotal));
    if (Math.abs(meanTotal - Math.round(meanTotal)) > meanTolerance) {
      fail(`cells[${index}].permutation_mean_pairs is not a possible permutation mean.`);
    }
    const exceedances = cell.permutation_counts_at_least_observed;
    if (!Number.isInteger(exceedances) || exceedances < 0 ||
        exceedances > params.permutations) {
      fail(`cells[${index}].permutation_counts_at_least_observed is out of bounds.`);
    }
    const expectedP = (1 + exceedances) / (params.permutations + 1);
    if (typeof cell.p_value_upper_tail_plus_one !== "number" ||
        !Number.isFinite(cell.p_value_upper_tail_plus_one) ||
        cell.p_value_upper_tail_plus_one !== expectedP) {
      fail(`cells[${index}].p_value_upper_tail_plus_one fails plus-one arithmetic.`);
    }
  });

  const inside = expectedCounts.reduce((total, count) => total + count, 0);
  const totals = {
    all_unordered_pairs: job.pairCount,
    observed_pairs_inside_both_bin_ranges: inside,
    pairs_outside_at_least_one_bin_range: job.pairCount - inside
  };
  if (!sameValue(result.pair_totals, totals)) {
    fail("Near-repeat result pair_totals do not reconcile with the submitted events.");
  }
}

export function parseNearRepeatResult(value, params) {
  const job = validateJob(params);
  if (typeof value !== "string" || !value.length || value.length > MAX_JSON_CHARS) {
    fail(`Near-repeat result must be JSON text within the ${MAX_JSON_CHARS}-character limit.`);
  }
  let result;
  try {
    rejectDuplicateKeys(value);
    result = JSON.parse(value);
  } catch {
    fail("Near-repeat Notebook returned invalid or ambiguous JSON.");
  }
  validateResult(result, job, params);
  return result;
}
