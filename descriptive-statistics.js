const ATTRIBUTES = new Set(["victim_count", "suspect_count"]);
const METRICS = [
  "sum", "minimum", "maximum", "range", "mean", "median",
  "first_quartile", "third_quartile", "interquartile_range",
  "sample_variance", "sample_standard_deviation"
];

function project(records, attribute) {
  if (!Array.isArray(records) || typeof attribute !== "string" || !ATTRIBUTES.has(attribute)) {
    throw new Error("Choose a supported synthetic count attribute and records array.");
  }
  const projection = [];
  for (const record of records) {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      throw new Error("Synthetic records must be objects.");
    }
    const value = record[attribute];
    if (value != null && (!Number.isInteger(value) || value < 0 || value > 3)) {
      throw new Error("Synthetic count values must be integers from 0 to 3 or missing.");
    }
    projection.push({ [attribute]: value == null ? null : value });
  }
  return projection;
}

export function descriptiveStatisticsParameters(records, attribute) {
  return { records_json: JSON.stringify(project(records, attribute)), attribute };
}

function expectedResult(projection, attribute) {
  const frequencies = [0, 0, 0, 0];
  let missing = 0;
  for (const record of projection) {
    const value = record[attribute];
    if (value === null) missing++;
    else frequencies[value]++;
  }
  const n = projection.length - missing;
  const metrics = Object.fromEntries(METRICS.map((name) => [name, null]));
  let zeroVariance = null;
  if (n) {
    const valueAt = (index) => {
      for (let value = 0; value < frequencies.length; value++) {
        index -= frequencies[value];
        if (index < 0) return value;
      }
    };
    const quantile = (numerator) => {
      const position = (n - 1) * numerator;
      const index = Math.floor(position / 4);
      const remainder = position % 4;
      const lower = valueAt(index);
      return remainder ? (lower * (4 - remainder) + valueAt(index + 1) * remainder) / 4 : lower;
    };
    const sum = frequencies.reduce((total, count, value) => total + count * value, 0);
    const minimum = valueAt(0);
    const maximum = valueAt(n - 1);
    const mean = sum / n;
    const firstQuartile = quantile(1);
    const thirdQuartile = quantile(3);
    Object.assign(metrics, {
      sum, minimum, maximum, range: maximum - minimum, mean,
      median: quantile(2), first_quartile: firstQuartile,
      third_quartile: thirdQuartile, interquartile_range: thirdQuartile - firstQuartile
    });
    if (n >= 2) {
      zeroVariance = minimum === maximum;
      const variance = zeroVariance ? 0 : frequencies.reduce(
        (total, count, value) => total + count * (value - mean) ** 2, 0
      ) / (n - 1);
      metrics.sample_variance = variance;
      metrics.sample_standard_deviation = Math.sqrt(variance);
    }
  }
  return {
    attribute, total_records: projection.length, valid_count: n,
    missing_count: missing, invalid_count: 0, zero_variance: zeroVariance,
    metrics, unrepresentable_metrics: []
  };
}

function assertMatches(actual, expected, path = "result") {
  if (typeof expected === "number") {
    const matches = typeof actual === "number" && Number.isFinite(actual) &&
      (Number.isInteger(expected) ? actual === expected :
        Math.abs(actual - expected) <= 1e-12 * Math.max(1, Math.abs(expected)));
    if (matches) return;
  } else if (expected === null || typeof expected !== "object") {
    if (actual === expected) return;
  } else if (Array.isArray(expected)) {
    if (Array.isArray(actual) && actual.length === expected.length) {
      expected.forEach((value, index) => assertMatches(actual[index], value, `${path}[${index}]`));
      return;
    }
  } else if (actual !== null && typeof actual === "object" && !Array.isArray(actual)) {
    const keys = Object.keys(expected);
    if (Object.keys(actual).length === keys.length &&
        keys.every((key) => Object.prototype.hasOwnProperty.call(actual, key))) {
      keys.forEach((key) => assertMatches(actual[key], expected[key], `${path}.${key}`));
      return;
    }
  }
  throw new Error(`The descriptive statistics result does not reconcile at ${path}.`);
}

export function parseDescriptiveStatisticsResult(raw, records, attribute) {
  const projection = project(records, attribute);
  if (typeof raw !== "string") {
    throw new Error("The descriptive statistics web tool returned invalid JSON.");
  }
  let result;
  try {
    result = JSON.parse(raw);
  } catch {
    throw new Error("The descriptive statistics web tool returned invalid JSON.");
  }
  assertMatches(result, expectedResult(projection, attribute));
  return result;
}
