function parseMinute(value) {
  if (typeof value !== "string" || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value)) return null;
  return Number(value.slice(0, 2)) * 60 + Number(value.slice(3));
}

export function localTimeRange(start, end) {
  if (start === "" && end === "") return null;
  const startMinute = parseMinute(start);
  const endMinute = parseMinute(end);
  if (startMinute === null || endMinute === null) {
    throw new Error("Enter both time boundaries as HH:MM, or leave both blank.");
  }
  if (startMinute === endMinute) {
    throw new Error("Time boundaries must differ; leave both blank for all hours.");
  }
  return { startMinute, endMinute };
}

export function matchesLocalTime(timestamp, range) {
  if (range === null) return true;
  if (!range || !Number.isInteger(range.startMinute) || !Number.isInteger(range.endMinute) ||
      range.startMinute < 0 || range.startMinute >= 1440 ||
      range.endMinute < 0 || range.endMinute >= 1440 || range.startMinute === range.endMinute) {
    throw new Error("A valid local time range is required.");
  }
  if (typeof timestamp !== "number" || !Number.isFinite(timestamp)) {
    throw new Error("A valid incident timestamp is required.");
  }
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) throw new Error("A valid incident timestamp is required.");
  const minute = date.getHours() * 60 + date.getMinutes();
  return range.startMinute < range.endMinute
    ? minute >= range.startMinute && minute < range.endMinute
    : minute >= range.startMinute || minute < range.endMinute;
}
