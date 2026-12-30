"""Bounded descriptive CAD unit-assignment workload for synthetic records."""

import json
import re
from datetime import datetime, timezone


MAX_JSON_CHARACTERS = 1_000_000
MAX_RECORDS = 10_000
MAX_GROUPS = 1_000
MAX_GROUP_CHARACTERS = 256
MAX_ELAPSED_SECONDS = 7 * 24 * 60 * 60
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})"
)
_STATUSES = ("valid", "missing", "invalid", "negative", "over_limit")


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
        instant = datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        ).astimezone(timezone.utc)
        return "valid", instant
    except (ValueError, OverflowError):
        return "invalid", None


def cad_workload(records_json):
    """Summarize assignment counts and valid occupied seconds by exact group.

    Each input row is one unit assignment, with ``assigned_at``, ``cleared_at``,
    and a caller-supplied ``group`` label. Overlaps count once per row and are
    summed, not deduplicated. This is not a measure of staffing, availability,
    coverage, or causal performance.
    """
    if (not isinstance(records_json, str)
            or len(records_json) > MAX_JSON_CHARACTERS):
        raise ValueError(
            "records_json must be a JSON string of at most 1000000 characters"
        )
    try:
        records = json.loads(
            records_json,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError(
            "records_json must be valid JSON without duplicate keys"
        ) from exc
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        raise ValueError("records_json must be an array of at most 10000 records")

    by_group = {}
    totals = dict.fromkeys(_STATUSES, 0)
    elapsed_micros = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError("every record must be an object")
        group = record.get("group")
        if (not isinstance(group, str) or not group.strip()
                or len(group) > MAX_GROUP_CHARACTERS):
            raise ValueError(
                "record %d group must be nonblank text of at most 256 characters"
                % index
            )
        if group not in by_group:
            if len(by_group) >= MAX_GROUPS:
                raise ValueError("records_json exceeds 1000 distinct groups")
            by_group[group] = dict.fromkeys(_STATUSES, 0)
            elapsed_micros[group] = 0

        start_status, start = _parse_timestamp(record.get("assigned_at"))
        end_status, end = _parse_timestamp(record.get("cleared_at"))
        if "invalid" in (start_status, end_status):
            status = "invalid"
        elif "missing" in (start_status, end_status):
            status = "missing"
        else:
            delta = end - start
            micros = (
                (delta.days * 86400 + delta.seconds) * 1_000_000
                + delta.microseconds
            )
            if micros < 0:
                status = "negative"
            elif micros > MAX_ELAPSED_SECONDS * 1_000_000:
                status = "over_limit"
            else:
                status = "valid"
                elapsed_micros[group] += micros
        by_group[group][status] += 1
        totals[status] += 1

    groups = []
    for group in sorted(by_group):
        counts = by_group[group]
        groups.append({
            "group": group,
            "assignment_count": sum(counts.values()),
            "counts": counts,
            "occupied_seconds": elapsed_micros[group] / 1_000_000,
        })
    return {
        "total_assignments": len(records),
        "max_elapsed_seconds": MAX_ELAPSED_SECONDS,
        "interval_semantics": (
            "Elapsed UTC seconds from assigned_at to cleared_at; zero is valid; "
            "durations over the limit are over_limit."
        ),
        "group_semantics": (
            "Exact case-sensitive text; whitespace is preserved; blank labels "
            "are rejected."
        ),
        "overlap_semantics": (
            "Each valid assignment contributes its full duration; overlapping "
            "assignments are summed, not deduplicated."
        ),
        "interpretation": (
            "Descriptive synthetic assignment workload only; not staffing, "
            "availability, coverage, or causal performance."
        ),
        "totals": totals,
        "groups": groups,
    }


def cad_workload_json(records_json):
    """Return the CAD workload summary as a JSON string."""
    return json.dumps(
        cad_workload(records_json),
        allow_nan=False,
        separators=(",", ":"),
    )
