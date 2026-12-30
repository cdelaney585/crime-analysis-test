"""Bounded descriptive intervals for synthetic CAD call records."""

import json
import re
from datetime import datetime, timezone


MAX_JSON_CHARACTERS = 1_000_000
MAX_RECORDS = 10_000
MAX_ELAPSED_SECONDS = 7 * 24 * 60 * 60
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})"
)
_INTERVALS = {
    "call_to_dispatch": ("call_received", "unit_dispatched"),
    "dispatch_to_arrival": ("unit_dispatched", "unit_arrived"),
    "call_to_arrival": ("call_received", "unit_arrived"),
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _parse_timestamp(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return "missing", None
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        return "invalid", None
    if not value.endswith("Z"):
        offset = value[-6:]
        hours, minutes = int(offset[1:3]), int(offset[4:6])
        if (hours > 14 or minutes > 59 or (hours == 14 and minutes != 0)
                or offset == "-00:00"):
            return "invalid", None
    try:
        return "valid", datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        ).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return "invalid", None


def _summarize(values, counts):
    values.sort()
    count = len(values)
    if count:
        median = (values[(count - 1) // 2] + values[count // 2]) / 2
        statistics = {
            "minimum_seconds": values[0] / 1_000_000,
            "maximum_seconds": values[-1] / 1_000_000,
            "mean_seconds": sum(values) / count / 1_000_000,
            "median_seconds": median / 1_000_000,
            "p90_seconds": values[(9 * count + 9) // 10 - 1] / 1_000_000,
        }
    else:
        statistics = dict.fromkeys(
            ("minimum_seconds", "maximum_seconds", "mean_seconds",
             "median_seconds", "p90_seconds")
        )
    return {"counts": counts, "statistics": statistics}


def response_time_summary(records_json):
    """Summarize three independently eligible elapsed intervals, in seconds.

    Each input object represents one call and its chosen first-dispatched and
    first-arriving unit events, which may be different units. See the notebook
    for the complete input, accounting, and interpretation contract.
    """
    if not isinstance(records_json, str) or len(records_json) > MAX_JSON_CHARACTERS:
        raise ValueError("records_json must be a JSON string of at most 1000000 characters")
    try:
        records = json.loads(records_json, object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError("records_json must be valid JSON without duplicate keys") from exc
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("records_json must be an array of at most 10000 records")
    counts = {
        name: {"valid": 0, "missing": 0, "invalid": 0,
               "negative": 0, "over_limit": 0}
        for name in _INTERVALS
    }
    values = {name: [] for name in _INTERVALS}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("every record must be an object")
        timestamps = {
            field: _parse_timestamp(record.get(field))
            for field in ("call_received", "unit_dispatched", "unit_arrived")
        }
        for name, (start, end) in _INTERVALS.items():
            start_status, start_time = timestamps[start]
            end_status, end_time = timestamps[end]
            if "invalid" in (start_status, end_status):
                status = "invalid"
            elif "missing" in (start_status, end_status):
                status = "missing"
            else:
                delta = end_time - start_time
                micros = ((delta.days * 86400 + delta.seconds) * 1_000_000
                          + delta.microseconds)
                if micros < 0:
                    status = "negative"
                elif micros > MAX_ELAPSED_SECONDS * 1_000_000:
                    status = "over_limit"
                else:
                    status = "valid"
                    values[name].append(micros)
            counts[name][status] += 1
    return {
        "total_records": len(records),
        "max_elapsed_seconds": MAX_ELAPSED_SECONDS,
        "intervals": {name: _summarize(values[name], counts[name])
                      for name in _INTERVALS},
    }


def response_time_summary_json(records_json):
    """Return the summary as a JSON string."""
    return json.dumps(response_time_summary(records_json), allow_nan=False,
                      separators=(",", ":"))
