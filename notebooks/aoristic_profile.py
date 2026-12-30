"""Bounded aoristic weekday/hour profile for synthetic incident intervals."""

import json
import math
import re
from datetime import datetime, timedelta, timezone


_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_HOUR_US = 3_600_000_000
_MAX_DURATION_US = 366 * 24 * _HOUR_US
_MAX_SEGMENTS = 200_000


def _reject_json_constant(value):
    raise ValueError("non-standard JSON constant")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _local_time(value, local_zone):
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        return None
    try:
        if value[-1] != "Z":
            hours = int(value[-5:-3])
            minutes = int(value[-2:])
            if hours > 14 or minutes > 59 or (hours == 14 and minutes):
                return None
        instant = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        return instant.astimezone(timezone.utc).astimezone(local_zone)
    except (ValueError, OverflowError):
        return None


def _microseconds(delta):
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def aoristic_profile(intervals_json, timezone_offset_minutes=0):
    """Distribute one unit per valid [start, end) interval over weekday/hour bins.

    Start and end are explicitly zoned ISO timestamps with at most six fractional
    digits. Missing endpoints, invalid/non-positive intervals, and intervals over
    366 days are counted separately. Offset is fixed; daylight saving is not applied.
    """
    if not isinstance(intervals_json, str) or len(intervals_json) > 2_000_000:
        raise ValueError("intervals_json must be a JSON string of at most 2000000 characters")
    try:
        records = json.loads(intervals_json, parse_constant=_reject_json_constant, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError("intervals_json must contain unambiguous standard JSON") from exc
    if not isinstance(records, list) or len(records) > 5000:
        raise ValueError("intervals_json must contain an array of at most 5000 records")
    if (isinstance(timezone_offset_minutes, bool) or not isinstance(timezone_offset_minutes, int)
            or not -840 <= timezone_offset_minutes <= 840):
        raise ValueError("timezone_offset_minutes must be an integer from -840 to 840")

    local_zone = timezone(timedelta(minutes=timezone_offset_minutes))
    bins = [[] for _ in range(168)]
    valid = missing = invalid = too_long = segments = 0
    for record in records:
        if not isinstance(record, dict):
            invalid += 1
            continue
        start_value, end_value = record.get("start"), record.get("end")
        if any(value is None or (isinstance(value, str) and not value.strip())
               for value in (start_value, end_value)):
            missing += 1
            continue
        start = _local_time(start_value, local_zone)
        end = _local_time(end_value, local_zone)
        if start is None or end is None or end <= start:
            invalid += 1
            continue
        duration = _microseconds(end - start)
        if duration > _MAX_DURATION_US:
            too_long += 1
            continue
        offset_in_hour = (start.minute * 60 + start.second) * 1_000_000 + start.microsecond
        needed = (offset_in_hour + duration - 1) // _HOUR_US + 1
        if segments + needed > _MAX_SEGMENTS:
            raise ValueError("Intervals exceed the 200000-hour-segment work limit; no result was produced")
        segments += needed
        cursor = start
        remaining = duration
        while remaining:
            offset_in_hour = (cursor.minute * 60 + cursor.second) * 1_000_000 + cursor.microsecond
            piece = min(remaining, _HOUR_US - offset_in_hour)
            bins[cursor.weekday() * 24 + cursor.hour].append(piece / duration)
            cursor += timedelta(microseconds=piece)
            remaining -= piece
        valid += 1

    return {
        "timezone_offset_minutes": timezone_offset_minutes,
        "method": "Each valid [start, end) interval contributes one unit, proportional to elapsed microseconds in each fixed-offset weekday/hour bin. No daylight-saving adjustment or date filter.",
        "summary": {
            "total_records": len(records),
            "valid_records": valid,
            "missing_intervals": missing,
            "invalid_intervals": invalid,
            "too_long_intervals": too_long,
            "hour_segments": segments,
        },
        "weights": [
            {"weekday": day, "weekday_index": index, "hour": hour, "weight": math.fsum(bins[index * 24 + hour])}
            for index, day in enumerate(_WEEKDAYS)
            for hour in range(24)
        ],
    }


def aoristic_profile_json(intervals_json, timezone_offset_minutes=0):
    """Return the web-tool output as a JSON-encoded String."""
    return json.dumps(aoristic_profile(intervals_json, timezone_offset_minutes), separators=(",", ":"), allow_nan=False)
