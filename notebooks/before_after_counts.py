"""Descriptive equal-duration before/after counts for synthetic records."""

import json
import re
from datetime import datetime, timedelta, timezone


MAX_JSON_CHARACTERS = 1_000_000
MAX_RECORDS = 10_000
MAX_GROUPS = 1_000
MAX_NAME_CHARACTERS = 256
MAX_PERIOD_DAYS = 3_660
MAX_COVERAGE_DAYS = 36_600
_UTC_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?Z"
)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _timestamp(value, name):
    if not isinstance(value, str) or not _UTC_TIMESTAMP.fullmatch(value):
        raise ValueError(name + " must be a UTC timestamp ending in Z")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(timezone.utc)
    except ValueError as exc:
        raise ValueError(name + " is not a valid timestamp") from exc


def before_after_counts(records_json, group_attribute, before_start, before_end,
                        after_start, after_end, coverage_start, coverage_end):
    """Compare counts by exact text group within two covered UTC intervals.

    All records must have valid timestamps and nonblank string groups, including
    those between the comparison periods. Records outside coverage are rejected.
    """
    if (not isinstance(group_attribute, str) or not group_attribute.strip()
            or len(group_attribute) > MAX_NAME_CHARACTERS):
        raise ValueError("group_attribute must be a nonblank string of at most 256 characters")
    bounds = {
        name: _timestamp(value, name) for name, value in (
            ("before_start", before_start), ("before_end", before_end),
            ("after_start", after_start), ("after_end", after_end),
            ("coverage_start", coverage_start), ("coverage_end", coverage_end),
        )
    }
    bs, be, a_s, ae = (bounds[n] for n in
                       ("before_start", "before_end", "after_start", "after_end"))
    cs, ce = bounds["coverage_start"], bounds["coverage_end"]
    if not (bs < be <= a_s < ae):
        raise ValueError("periods must be positive, ordered and non-overlapping")
    if be - bs != ae - a_s or be - bs > timedelta(days=MAX_PERIOD_DAYS):
        raise ValueError("periods must have equal durations of at most 3660 days")
    if not (cs <= bs and ae <= ce) or ce - cs > timedelta(days=MAX_COVERAGE_DAYS):
        raise ValueError("coverage must encompass both periods and be at most 36600 days")
    if not isinstance(records_json, str) or len(records_json) > MAX_JSON_CHARACTERS:
        raise ValueError("records_json must be a JSON string of at most 1000000 characters")
    try:
        records = json.loads(records_json, object_pairs_hook=_unique_object,
                             parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError("records_json must be valid JSON without duplicate keys") from exc
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("records_json must be an array of at most 10000 records")

    counts = {}
    outside_periods = 0
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError("every record must be an object")
        group = record.get(group_attribute)
        if (not isinstance(group, str) or not group.strip()
                or len(group) > MAX_NAME_CHARACTERS):
            raise ValueError("record %d must have a nonblank text group of at most 256 characters" % index)
        instant = _timestamp(record.get("timestamp"), "record %d timestamp" % index)
        if not cs <= instant < ce:
            raise ValueError("record %d timestamp is outside declared coverage" % index)
        if group not in counts:
            if len(counts) >= MAX_GROUPS:
                raise ValueError("records_json exceeds 1000 distinct groups")
            counts[group] = [0, 0]
        if bs <= instant < be:
            counts[group][0] += 1
        elif a_s <= instant < ae:
            counts[group][1] += 1
        else:
            outside_periods += 1

    groups = []
    for group in sorted(counts):
        before, after = counts[group]
        groups.append({
            "group": group,
            "before_count": before,
            "after_count": after,
            "absolute_difference": after - before,
            "percent_change": (after - before) * 100 / before if before else None,
            "percent_change_status": "defined" if before else ("new" if after else "undefined"),
        })
    return {
        "group_attribute": group_attribute,
        "before": {"start": before_start, "end": before_end},
        "after": {"start": after_start, "end": after_end},
        "coverage": {"start": coverage_start, "end": coverage_end},
        "interval_semantics": "UTC half-open [start, end)",
        "group_semantics": "exact case-sensitive text; whitespace preserved; blank rejected",
        "summary": {
            "total_records": len(records),
            "before_count": sum(group["before_count"] for group in groups),
            "after_count": sum(group["after_count"] for group in groups),
            "outside_periods_count": outside_periods,
        },
        "groups": groups,
    }


def before_after_counts_json(records_json, group_attribute, before_start, before_end,
                             after_start, after_end, coverage_start, coverage_end):
    """Return the descriptive result as a JSON-encoded String."""
    return json.dumps(before_after_counts(
        records_json, group_attribute, before_start, before_end, after_start,
        after_end, coverage_start, coverage_end), allow_nan=False, separators=(",", ":"))
