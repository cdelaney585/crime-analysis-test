const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TIMESTAMP = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|([+-])(\d{2}):(\d{2}))$/;
const PYTHON_WHITESPACE = /^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*$/;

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

export function localTimestamp(value, offsetMinutes) {
  const match = TIMESTAMP.exec(value);
  if (!match) return null;
  const [, yearText, monthText, dayText, hourText, minuteText, secondText, fraction,
    zone, sign, zoneHourText, zoneMinuteText] = match;
  const [year, month, day, hour, minute, second] =
    [yearText, monthText, dayText, hourText, minuteText, secondText].map(Number);
  const zoneHour = Number(zoneHourText || 0);
  const zoneMinute = Number(zoneMinuteText || 0);
  if (year < 1 || month < 1 || month > 12 || day < 1 ||
      hour > 23 || minute > 59 || second > 59 ||
      zoneHour > 14 || zoneMinute > 59 || (zoneHour === 14 && zoneMinute)) return null;

  const date = new Date(0);
  date.setUTCFullYear(year, month - 1, day);
  date.setUTCHours(hour, minute, second, Number((fraction || "").padEnd(3, "0").slice(0, 3)));
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 ||
      date.getUTCDate() !== day) return null;
  const zoneMinutes = zone === "Z" ? 0 : (sign === "-" ? -1 : 1) * (zoneHour * 60 + zoneMinute);
  const utcTime = date.getTime() - zoneMinutes * 60000;
  const utcYear = new Date(utcTime).getUTCFullYear();
  const local = new Date(utcTime + offsetMinutes * 60000);
  if (utcYear < 1 || utcYear > 9999 || local.getUTCFullYear() < 1 || local.getUTCFullYear() > 9999) {
    return null;
  }
  return local;
}

function calculateCounts(incidentsJson, offsetMinutes) {
  const records = JSON.parse(incidentsJson);
  const counts = Array(168).fill(0);
  const daily = new Map();
  const hourly = new Map();
  let valid = 0;
  let missing = 0;
  let invalid = 0;
  for (const record of records) {
    const value = record.timestamp;
    if (value == null || (typeof value === "string" && PYTHON_WHITESPACE.test(value))) {
      missing++;
      continue;
    }
    const date = typeof value === "string" ? localTimestamp(value, offsetMinutes) : null;
    if (!date) {
      invalid++;
      continue;
    }
    counts[((date.getUTCDay() + 6) % 7) * 24 + date.getUTCHours()]++;
    const day = date.toISOString().slice(0, 10);
    daily.set(day, (daily.get(day) || 0) + 1);
    const hour = `${day} ${String(date.getUTCHours()).padStart(2, "0")}:00`;
    hourly.set(hour, (hourly.get(hour) || 0) + 1);
    valid++;
  }
  return { counts, daily, hourly, valid, missing, invalid };
}

export function localTemporalProfile(records, offsetMinutes) {
  if (!Array.isArray(records) || records.length > 10000) {
    throw new Error("Narrow the applied working set to at most 10,000 records; no records are sampled or dropped.");
  }
  if (records.some((record) => !record || typeof record !== "object")) {
    throw new Error("An applied record is invalid; no result was used.");
  }
  const parameters = temporalParameters(records, (record) => record.incident_date, offsetMinutes);
  const result = calculateCounts(parameters.incidents_json, offsetMinutes);
  return {
    timezone_offset_minutes: offsetMinutes,
    counts: result.counts.map((count, index) => ({
      weekday_index: Math.floor(index / 24),
      weekday: DAYS[Math.floor(index / 24)],
      hour: index % 24,
      count
    })),
    daily_counts: Array.from(result.daily, ([date, count]) => ({ date, count }))
      .sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0),
    hourly_counts: Array.from(result.hourly, ([date, count]) => ({ date, count }))
      .sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0),
    summary: {
      total_records: records.length,
      valid_records: result.valid,
      missing_timestamps: result.missing,
      invalid_records: result.invalid
    }
  };
}

export function localTemporalIntervals(profile, interval) {
  const labels = {
    hour: "hour", day: "day", week: "week starting Monday",
    month: "month", quarter: "quarter", year: "year"
  };
  if (!Object.hasOwn(labels, interval)) throw new Error("Choose a supported time interval.");
  if (interval === "hour") return { label: labels[interval], bins: profile.hourly_counts };
  if (interval === "day") return { label: labels[interval], bins: profile.daily_counts };
  const grouped = new Map();
  for (const bin of profile.daily_counts) {
    let period;
    if (interval === "week") {
      const date = new Date(`${bin.date}T00:00:00Z`);
      date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7);
      period = date.toISOString().slice(0, 10);
    } else if (interval === "month") {
      period = bin.date.slice(0, 7);
    } else if (interval === "quarter") {
      period = `${bin.date.slice(0, 4)}-Q${Math.ceil(Number(bin.date.slice(5, 7)) / 3)}`;
    } else {
      period = bin.date.slice(0, 4);
    }
    grouped.set(period, (grouped.get(period) || 0) + bin.count);
  }
  return { label: labels[interval], bins: Array.from(grouped, ([date, count]) => ({ date, count })) };
}

export function reconcileTemporalProfile(profile, incidentsJson, offsetMinutes) {
  const { counts, daily, valid, missing, invalid } = calculateCounts(incidentsJson, offsetMinutes);
  const summary = profile.summary;
  if (summary.valid_records !== valid || summary.missing_timestamps !== missing ||
      summary.invalid_records !== invalid ||
      profile.counts.some((bin, index) => bin.count !== counts[index]) ||
      profile.daily_counts.length !== daily.size ||
      profile.daily_counts.some((bin) => daily.get(bin.date) !== bin.count)) {
    throw new Error("The temporal web tool returned results that do not match the submitted timestamps.");
  }
}
