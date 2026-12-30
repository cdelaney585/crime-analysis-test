import { localTimestamp } from "./temporal-profile.js";

const DAY_MS = 86400000;
const MAX_DAYS = 366;
const MAX_RECORDS = 10000;

function utcDay(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  return localTimestamp(`${value}T00:00:00Z`, 0)?.getTime() ?? null;
}

// Accepts the complete applied snapshot, not an arbitrary or partially fetched page.
export function localDailyTrend(snapshot, startDate, endDate) {
  if (snapshot?.status !== "ready" || snapshot.incomplete !== false ||
      !Array.isArray(snapshot.records)) {
    throw new Error("A complete, ready applied working set is required.");
  }
  if (!snapshot.mapping?.incidentDate) {
    throw new Error("The incident date field must be mapped.");
  }
  const records = snapshot.records;
  if (records.length > MAX_RECORDS) {
    throw new Error("The applied working set must contain at most 10,000 records; none are sampled or truncated.");
  }
  for (const record of records) {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      throw new Error("An applied record is invalid; no result was computed.");
    }
  }
  const start = utcDay(startDate);
  const end = utcDay(endDate);
  if (start === null || end === null) {
    throw new Error("Enter valid UTC calendar days in YYYY-MM-DD format.");
  }
  const length = (end - start) / DAY_MS + 1;
  if (length < 1 || length > MAX_DAYS) {
    throw new Error("The inclusive UTC date range must contain 1 to 366 days.");
  }
  const bins = Array.from({ length }, (_, index) => ({
    date: new Date(start + index * DAY_MS).toISOString().slice(0, 10),
    count: 0
  }));
  const summary = { total_records: records.length, in_range: 0, outside_range: 0,
    missing_timestamps: 0, invalid_timestamps: 0 };
  for (const record of records) {
    const value = record.incident_date;
    if (value == null || (typeof value === "string" && !value.trim())) {
      summary.missing_timestamps++;
      continue;
    }
    const time = typeof value === "string" ? localTimestamp(value, 0)?.getTime() : null;
    if (time == null) {
      summary.invalid_timestamps++;
    } else if (time < start || time >= end + DAY_MS) {
      summary.outside_range++;
    } else {
      bins[Math.floor((time - start) / DAY_MS)].count++;
      summary.in_range++;
    }
  }

  const center = (length - 1) / 2;
  let numerator = 0;
  let denominator = 0;
  for (let index = 0; index < length; index++) {
    const x = index - center;
    numerator += x * bins[index].count;
    denominator += x * x;
  }
  return {
    start_date: startDate,
    end_date: endDate,
    timezone: "UTC",
    bins,
    summary,
    slope_incidents_per_day_per_day: denominator ? numerator / denominator : null,
    interpretation: "Descriptive OLS slope of daily incident counts only; not a forecast, significance test, or causal claim. " +
      "A zero count does not establish true absence of incidents. Interval and source coverage completeness cannot be verified. " +
      "Counts describe normalized applied records; source normalization and applied filters can hide missing or invalid timestamps."
  };
}
