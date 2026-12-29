"""Temporal profile for synthetic incidents; standard library only."""

import json
import re
from datetime import datetime, timedelta, timezone


_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _reject_json_constant(value):
    raise ValueError("non-standard JSON constant")


def temporal_profile(incidents_json, timezone_offset_minutes=0):
    """Return a profile of a JSON array, grouped in a fixed-offset timezone.

    Each record must be an object with a timestamp string of the form
    YYYY-MM-DDTHH:MM:SS[.ffffff](Z|+HH:MM|-HH:MM).
    Missing/null/blank timestamps are missing; all other unusable records
    or timestamps are invalid. No records are filtered by date.
    """
    if not isinstance(incidents_json, str):
        raise ValueError("incidents_json must be a JSON string containing an array")
    try:
        records = json.loads(incidents_json, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError("incidents_json must be a JSON string containing an array") from exc
    if not isinstance(records, list):
        raise ValueError("incidents_json must be a JSON string containing an array")
    if (isinstance(timezone_offset_minutes, bool)
            or not isinstance(timezone_offset_minutes, int)
            or not -840 <= timezone_offset_minutes <= 840):
        raise ValueError("timezone_offset_minutes must be an integer from -840 to 840")

    local_zone = timezone(timedelta(minutes=timezone_offset_minutes))
    counts = [[0] * 24 for _ in range(7)]
    daily_counts = {}
    missing = invalid = valid = 0
    for record in records:
        if not isinstance(record, dict):
            invalid += 1
            continue
        value = record.get("timestamp")
        if value is None or (isinstance(value, str) and not value.strip()):
            missing += 1
            continue
        if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
            invalid += 1
            continue
        try:
            if value[-1] != "Z":
                offset_hour = int(value[-5:-3])
                offset_minute = int(value[-2:])
                if offset_hour > 14 or offset_minute > 59 or (offset_hour == 14 and offset_minute):
                    raise ValueError("invalid UTC offset")
            instant = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
            local = instant.astimezone(local_zone)
        except (ValueError, OverflowError):
            invalid += 1
            continue
        counts[local.weekday()][local.hour] += 1
        day = local.date().isoformat()
        daily_counts[day] = daily_counts.get(day, 0) + 1
        valid += 1

    bins = [
        {"weekday": day, "weekday_index": index, "hour": hour, "count": counts[index][hour]}
        for index, day in enumerate(_WEEKDAYS)
        for hour in range(24)
    ]
    maximum = max((item["count"] for item in bins), default=0)
    return {
        "timezone_offset_minutes": timezone_offset_minutes,
        "interval": "local clock hour [hour:00, next hour); Monday=0; fixed UTC offset; no date filter",
        "summary": {
            "total_records": len(records),
            "valid_records": valid,
            "missing_timestamps": missing,
            "invalid_records": invalid,
            "peak_count": maximum,
            "peak_bins": [
                {"weekday": item["weekday"], "weekday_index": item["weekday_index"], "hour": item["hour"]}
                for item in bins if maximum and item["count"] == maximum
            ],
        },
        "counts": bins,
        "daily_counts": [
            {"date": day, "count": daily_counts[day]}
            for day in sorted(daily_counts)
        ],
    }


def temporal_profile_json(incidents_json, timezone_offset_minutes=0):
    """Return the web-tool output as a JSON-encoded String."""
    return json.dumps(temporal_profile(incidents_json, timezone_offset_minutes), separators=(",", ":"))
