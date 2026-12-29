const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function timestampForTool(value) {
  if (value == null || value === "") return null;
  if (typeof value === "number" && Number.isFinite(value)) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toISOString();
  }
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? "Invalid date" : value.toISOString();
  }
  return value;
}

export function temporalParameters(records, getTimestamp, offsetMinutes) {
  if (!Array.isArray(records) || typeof getTimestamp !== "function") {
    throw new Error("The incident records are not available for temporal analysis.");
  }
  if (!Number.isInteger(offsetMinutes) || offsetMinutes < -840 || offsetMinutes > 840) {
    throw new Error("The UTC offset must be a whole number from -840 to 840 minutes.");
  }
  return {
    incidents_json: JSON.stringify(records.map((record) => ({ timestamp: timestampForTool(getTimestamp(record)) }))),
    timezone_offset_minutes: offsetMinutes
  };
}

export function parseTemporalProfile(value, expectedTotal, expectedOffset) {
  let result;
  try {
    result = JSON.parse(value);
  } catch {
    throw new Error("The temporal web tool returned invalid JSON.");
  }
  const summary = result?.summary;
  const counts = result?.counts;
  const whole = (number) => Number.isSafeInteger(number) && number >= 0;
  if (!summary || !Array.isArray(counts) || counts.length !== 168 ||
      result.timezone_offset_minutes !== expectedOffset ||
      !whole(summary.total_records) || summary.total_records !== expectedTotal ||
      !whole(summary.valid_records) || !whole(summary.missing_timestamps) ||
      !whole(summary.invalid_records) ||
      summary.valid_records + summary.missing_timestamps + summary.invalid_records !== expectedTotal) {
    throw new Error("The temporal web tool returned an inconsistent summary.");
  }
  let total = 0;
  counts.forEach((bin, index) => {
    const day = Math.floor(index / 24);
    if (!bin || bin.weekday_index !== day || bin.weekday !== DAYS[day] ||
        bin.hour !== index % 24 || !whole(bin.count)) {
      throw new Error("The temporal web tool returned an invalid hourly grid.");
    }
    total += bin.count;
  });
  if (total !== summary.valid_records) {
    throw new Error("The temporal web tool returned hourly counts that do not match its summary.");
  }
  if (!Array.isArray(result.daily_counts) || result.daily_counts.length > expectedTotal) {
    throw new Error("The temporal web tool returned an invalid daily timeline.");
  }
  let dailyTotal = 0;
  let previousDate = "";
  result.daily_counts.forEach((bin) => {
    const date = bin?.date;
    if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date) ||
        date < "0001-01-01" || date <= previousDate || !whole(bin.count) || bin.count === 0) {
      throw new Error("The temporal web tool returned an invalid daily timeline.");
    }
    const parsed = new Date(`${date}T00:00:00Z`);
    if (Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date) {
      throw new Error("The temporal web tool returned an invalid daily timeline.");
    }
    previousDate = date;
    dailyTotal += bin.count;
  });
  if (dailyTotal !== summary.valid_records) {
    throw new Error("The temporal web tool returned daily counts that do not match its summary.");
  }
  return result;
}
