// Synthetic fixtures only. The caller's declaration, coordinate system and units
// are not verified. Counts are not hot spots, rates, geographic coverage, or
// vendor-equivalent results. Inputs are JSON text to preserve decimal tokens.
const SCALE = 10n ** 64n;
const LIMIT = 1000000000n * SCALE;
const MIN_SIZE = SCALE / 1000n;
const MAX_NUMBER_TEXT = 64;
const MAX_DECIMAL_EXPONENT = 64;

function decimal(token) {
  // Bound the entire token before parsing either component or using BigInt.
  if (token.length > MAX_NUMBER_TEXT) throw new Error("number exceeds 64 characters");
  const match = /^(-?)(0|[1-9]\d*)(?:\.(\d+))?(?:[eE]([+-]?\d+))?$/.exec(token);
  if (!match) throw new Error("invalid number");
  const rawDigits = match[2] + (match[3] || "");
  const rawExponent = (match[4] || "0").replace(/^[+-]/, "");
  if (rawDigits.length > MAX_NUMBER_TEXT || rawExponent.length > MAX_NUMBER_TEXT) {
    throw new Error("number exceeds the supported decimal precision or exponent");
  }
  const digits = rawDigits.replace(/^0+/, "") || "0";
  const exponentDigits = rawExponent.replace(/^0+/, "") || "0";
  // At most 64 fractional digits can offset the explicit exponent.
  if (digits.length > MAX_NUMBER_TEXT || exponentDigits.length > 3 ||
      Number(exponentDigits) > 2 * MAX_DECIMAL_EXPONENT) {
    throw new Error("number exceeds the supported decimal precision or exponent");
  }
  const explicitExponent = Number(exponentDigits) * (match[4]?.startsWith("-") ? -1 : 1);
  const exponent = explicitExponent - (match[3] || "").length;
  if (Math.abs(exponent) > MAX_DECIMAL_EXPONENT) {
    throw new Error("number exceeds the supported decimal precision or exponent");
  }
  const coefficient = BigInt(digits) * (match[1] ? -1n : 1n);
  return coefficient * 10n ** BigInt(exponent + MAX_DECIMAL_EXPONENT);
}

// Keep numbers as tagged values: JSON.parse would round boundary coordinates
// and would silently accept duplicate keys before they could be checked.
class ExactNumber {
  constructor(value) { this.value = value; }
}

function parsePoints(text) {
  let pos = 0;
  const whitespace = () => { while (/[ \t\r\n]/.test(text[pos] || "\0")) pos++; };
  function string() {
    const start = pos++;
    while (pos < text.length) {
      const character = text[pos++];
      if (character === '"') return JSON.parse(text.slice(start, pos));
      if (character === "\\") pos++;
    }
    throw new Error("unterminated string");
  }
  function value() {
    whitespace();
    const ch = text[pos];
    if (ch === '"') return string();
    if (ch === "[") {
      pos++;
      const array = [];
      whitespace();
      if (text[pos] === "]") { pos++; return array; }
      while (true) {
        array.push(value());
        whitespace();
        if (text[pos] === "]") { pos++; return array; }
        if (text[pos++] !== ",") throw new Error("invalid array");
      }
    }
    if (ch === "{") {
      pos++;
      const object = Object.create(null);
      const keys = new Set();
      whitespace();
      if (text[pos] === "}") { pos++; return object; }
      while (true) {
        whitespace();
        if (text[pos] !== '"') throw new Error("invalid object key");
        const key = string();
        if (keys.has(key)) throw new Error("duplicate JSON object key");
        keys.add(key);
        whitespace();
        if (text[pos++] !== ":") throw new Error("invalid object");
        object[key] = value();
        whitespace();
        if (text[pos] === "}") { pos++; return object; }
        if (text[pos++] !== ",") throw new Error("invalid object");
      }
    }
    for (const [literal, result] of [["true", true], ["false", false], ["null", null]]) {
      if (text.startsWith(literal, pos)) { pos += literal.length; return result; }
    }
    const match = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(text.slice(pos));
    if (!match) throw new Error("invalid JSON value");
    pos += match[0].length;
    return new ExactNumber(decimal(match[0]));
  }
  const result = value();
  whitespace();
  if (pos !== text.length) throw new Error("trailing JSON");
  return result;
}

function parameter(value, name) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`${name} must be a finite number`);
  }
  return decimal(String(value));
}

function coordinate(value, name) {
  if (!(value instanceof ExactNumber)) throw new Error(`${name} must be a finite JSON number`);
  if (value.value < -LIMIT || value.value > LIMIT) {
    throw new Error(`${name} exceeds the supported coordinate limit`);
  }
  return value.value;
}

function floorDivide(numerator, denominator) {
  const quotient = numerator / denominator;
  return numerator < 0n && numerator % denominator !== 0n ? quotient - 1n : quotient;
}

function outputNumber(scaled) {
  return Number(`${scaled}e-64`);
}

/**
 * Aggregate synthetic point JSON using projected-meter, fixed-origin squares.
 * Options require {synthetic: true}; cellSizeM, originXM and originYM are
 * finite JavaScript numbers, defaulting to 1000, 0 and 0 respectively.
 * Decimal membership is exact for JSON coordinate tokens and the decimal
 * string representations of the numeric options. Numeric outputs, including
 * bounds, are rounded JavaScript Numbers and may not show exact boundaries.
 */
export function localSyntheticGrid(pointsJson, options) {
  if (!options || options.synthetic !== true) throw new Error("synthetic must be explicitly true");
  if (typeof pointsJson !== "string") throw new Error("points_json must be a JSON string containing an array");
  let characters = 0;
  for (const _ of pointsJson) {
    if (++characters > 1000000) throw new Error("points_json exceeds 1000000 characters");
  }
  const size = parameter(options.cellSizeM === undefined ? 1000 : options.cellSizeM, "cell_size_m");
  if (size < MIN_SIZE || size > LIMIT) throw new Error("cell_size_m must be between 0.001 and 1000000000 meters");
  const originX = parameter(options.originXM === undefined ? 0 : options.originXM, "origin_x_m");
  const originY = parameter(options.originYM === undefined ? 0 : options.originYM, "origin_y_m");
  if (originX < -LIMIT || originX > LIMIT || originY < -LIMIT || originY > LIMIT) {
    throw new Error("origin coordinates exceed the supported coordinate limit");
  }
  let points;
  try { points = parsePoints(pointsJson); }
  catch (_) { throw new Error("points_json must be valid JSON without duplicate keys"); }
  if (!Array.isArray(points)) throw new Error("points_json must contain an array");
  if (points.length > 10000) throw new Error("points_json exceeds 10000 points");
  const counts = new Map();
  for (const point of points) {
    if (point === null || typeof point !== "object" || Array.isArray(point) || point instanceof ExactNumber) {
      throw new Error("every point must be an object with x_m and y_m");
    }
    if (!Object.hasOwn(point, "x_m") || !Object.hasOwn(point, "y_m")) {
      throw new Error("every point must include x_m and y_m");
    }
    const column = floorDivide(coordinate(point.x_m, "x_m") - originX, size);
    const row = floorDivide(coordinate(point.y_m, "y_m") - originY, size);
    const key = `${column},${row}`;
    const cell = counts.get(key);
    if (cell) cell.count++;
    else counts.set(key, { column, row, count: 1 });
  }
  const cells = [...counts.values()]
    .sort((a, b) => a.column < b.column ? -1 : a.column > b.column ? 1 :
      a.row < b.row ? -1 : a.row > b.row ? 1 : 0)
    .map(({ column, row, count }) => {
      const x = originX + column * size, y = originY + row * size;
      return {
        column_index: Number(column), row_index: Number(row), count,
        bounds: {
          min_x_m: outputNumber(x), min_y_m: outputNumber(y),
          max_x_m: outputNumber(x + size), max_y_m: outputNumber(y + size)
        }
      };
    });
  return {
    method: "fixed_origin_square_grid_count",
    coordinate_units: "caller-supplied projected meters",
    cell_edge_convention: "[min_x_m, max_x_m) x [min_y_m, max_y_m)",
    synthetic_only: true,
    limitations: "The synthetic declaration, coordinate system and units are not verified. Cell membership uses exact decimal arithmetic on the supplied JSON coordinates and decimal representations of numeric options; numeric outputs, including bounds, are rounded JavaScript Numbers. Not hot spots, rates, geographic coverage, or vendor-equivalent results.",
    cell_size_m: outputNumber(size), origin_x_m: outputNumber(originX), origin_y_m: outputNumber(originY),
    total_points: points.length, aggregated_points: points.length, cell_count: cells.length, cells
  };
}
