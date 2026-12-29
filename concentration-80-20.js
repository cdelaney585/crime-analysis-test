const GROUP_FIELDS = Object.freeze({
  crime_type: "Crime type",
  offense: "Offense description",
  district: "District"
});
const MAX_RESULT_CHARACTERS = 1_000_000;

export function concentrationParameters(records, groupAttribute) {
  if (!Array.isArray(records) || !Object.prototype.hasOwnProperty.call(GROUP_FIELDS, groupAttribute)) {
    throw new Error("Choose one of the supported synthetic grouping fields.");
  }
  const projection = records.map((record) => {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      throw new Error("The applied synthetic records are invalid.");
    }
    const value = record[groupAttribute];
    if (value != null && typeof value !== "string") {
      throw new Error("Synthetic group values must be strings or missing.");
    }
    return { [groupAttribute]: value ?? null };
  });
  return {
    records_json: JSON.stringify(projection),
    group_attribute: groupAttribute
  };
}

function expectedResult(records, groupAttribute) {
  const counts = new Map();
  let missing = 0;
  for (const record of records) {
    const group = record[groupAttribute];
    if (group == null || (typeof group === "string" && !group.trim())) {
      missing++;
      continue;
    }
    if (typeof group !== "string") throw new Error("Synthetic group values must be strings or missing.");
    counts.set(group, (counts.get(group) || 0) + 1);
  }

  const groups = Array.from(counts, ([group, count]) => ({ group, count }))
    .sort((left, right) => right.count - left.count || (left.group < right.group ? -1 : left.group > right.group ? 1 : 0));
  const valid = records.length - missing;
  const topGroupCount = Math.ceil(groups.length / 5);
  const result = {
    group_attribute: groupAttribute,
    total_records: records.length,
    missing_count: missing,
    valid_count: valid,
    group_count: groups.length,
    top_group_count: topGroupCount,
    groups,
    cutoff: null,
    top_coverage: null,
    cutoff_coverage_range: null,
    eighty_percent: null
  };
  if (!groups.length) return result;

  const cutoffCount = groups[topGroupCount - 1].count;
  const above = groups.filter((group) => group.count > cutoffCount);
  const tied = groups.filter((group) => group.count === cutoffCount).map((group) => group.group);
  const slots = topGroupCount - above.length;
  const aboveRecords = above.reduce((total, group) => total + group.count, 0);
  const exactRecords = aboveRecords + slots * cutoffCount;
  const upperRecords = aboveRecords + tied.length * cutoffCount;
  result.cutoff = {
    count: cutoffCount,
    groups_above: above.length,
    tied_groups: tied,
    slots_from_tie: slots,
    tie_spans_boundary: slots < tied.length
  };
  result.top_coverage = { records: exactRecords, fraction: exactRecords / valid };
  result.cutoff_coverage_range = {
    lower_records: aboveRecords,
    lower_fraction: aboveRecords / valid,
    upper_records: upperRecords,
    upper_fraction: upperRecords / valid
  };

  const target = Math.ceil(4 * valid / 5);
  let covered = 0;
  let minimum = 0;
  while (covered < target) covered += groups[minimum++].count;
  const threshold = groups[minimum - 1].count;
  const eightyAbove = groups.filter((group) => group.count > threshold).length;
  const eightyTied = groups.filter((group) => group.count === threshold).map((group) => group.group);
  const eightySlots = minimum - eightyAbove;
  result.eighty_percent = {
    target_records: target,
    minimum_group_count: minimum,
    group_fraction: minimum / groups.length,
    covered_records: covered,
    covered_fraction: covered / valid,
    cutoff: {
      count: threshold,
      groups_above: eightyAbove,
      tied_groups: eightyTied,
      slots_from_tie: eightySlots,
      tie_spans_boundary: eightySlots < eightyTied.length
    }
  };
  return result;
}

function assertMatches(actual, expected, path = "result") {
  if (expected === null || typeof expected === "string" || typeof expected === "boolean") {
    if (actual !== expected) throw new Error(`The concentration result does not reconcile at ${path}.`);
    return;
  }
  if (typeof expected === "number") {
    const valid = Number.isInteger(expected)
      ? Number.isSafeInteger(actual) && actual === expected
      : typeof actual === "number" && Number.isFinite(actual) && Math.abs(actual - expected) <= 1e-12;
    if (!valid) throw new Error(`The concentration result does not reconcile at ${path}.`);
    return;
  }
  if (Array.isArray(expected)) {
    if (!Array.isArray(actual) || actual.length !== expected.length) {
      throw new Error(`The concentration result does not reconcile at ${path}.`);
    }
    expected.forEach((value, index) => assertMatches(actual[index], value, `${path}[${index}]`));
    return;
  }
  if (!actual || typeof actual !== "object" || Array.isArray(actual)) {
    throw new Error(`The concentration result does not reconcile at ${path}.`);
  }
  const expectedKeys = Object.keys(expected).sort();
  const actualKeys = Object.keys(actual).sort();
  if (expectedKeys.length !== actualKeys.length ||
      expectedKeys.some((key, index) => key !== actualKeys[index])) {
    throw new Error(`The concentration result has an unexpected structure at ${path}.`);
  }
  for (const key of expectedKeys) assertMatches(actual[key], expected[key], `${path}.${key}`);
}

export function parseConcentrationResult(value, records, groupAttribute) {
  if (typeof value !== "string" || value.length > MAX_RESULT_CHARACTERS) {
    throw new Error("The concentration web tool returned an invalid or oversized result.");
  }
  let result;
  try {
    result = JSON.parse(value);
  } catch {
    throw new Error("The concentration web tool returned invalid JSON.");
  }
  if (!Array.isArray(records) ||
      records.some((record) => !record || typeof record !== "object" || Array.isArray(record)) ||
      !Object.prototype.hasOwnProperty.call(GROUP_FIELDS, groupAttribute)) {
    throw new Error("The submitted synthetic records are not available for reconciliation.");
  }
  assertMatches(result, expectedResult(records, groupAttribute));
  return result;
}
