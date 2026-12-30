"""Bounded synthetic-only descriptive space-time candidate grouping."""

import datetime as _datetime
import json
import math
import re
import unicodedata
from decimal import Decimal


MAX_RECORDS = 250
MAX_RECORDS_JSON_CHARACTERS = 262144
MAX_RECORD_ID_CHARACTERS = 128
MAX_COORDINATE_MAGNITUDE_METERS = 1_000_000_000
MAX_TIME_THRESHOLD_SECONDS = 31_536_000
MAX_DISTANCE_THRESHOLD_METERS = 100_000
MAX_PAIR_WORK = MAX_RECORDS * (MAX_RECORDS - 1) // 2
MAX_OUTPUT_CHARACTERS = 1_000_000

_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?Z$"
)


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _parse_records(text):
    if (not isinstance(text, str) or not text
            or len(text) > MAX_RECORDS_JSON_CHARACTERS):
        raise ValueError(
            "records_json must be nonempty JSON text within the character limit"
        )
    try:
        records = json.loads(
            text,
            parse_constant=_reject_constant,
            object_pairs_hook=_unique_object,
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError(
            "records_json must be valid JSON without duplicate keys or non-finite constants"
        ) from exc
    if not isinstance(records, list):
        raise ValueError("records_json must be a JSON array")
    return records


def _number(value, name, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be a JSON number")
    try:
        result = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(name + " must be finite and within its bound") from exc
    if not math.isfinite(result) or abs(result) > maximum:
        raise ValueError(name + " must be finite and within its bound")
    return result


def _positive_threshold(value, name, maximum):
    result = _number(value, name, maximum)
    if result <= 0:
        raise ValueError(name + " must be positive and within its bound")
    return result


def _record_id(value):
    if (not isinstance(value, str) or not value
            or value != value.strip()
            or len(value) > MAX_RECORD_ID_CHARACTERS
            or any(unicodedata.category(character) == "Cc" for character in value)):
        raise ValueError(
            "source_record_id must be nonblank trimmed text of at most "
            + str(MAX_RECORD_ID_CHARACTERS)
            + " characters without control characters"
        )
    return value


def _timestamp_microseconds(value):
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("timestamp must be ISO-8601 UTC text ending in Z")
    try:
        parsed = _datetime.datetime.fromisoformat(value[:-1] + "+00:00")
    except (ValueError, OverflowError) as exc:
        raise ValueError("timestamp is not a valid UTC date and time") from exc
    delta = parsed - _datetime.datetime(1970, 1, 1, tzinfo=_datetime.timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def _limit(value, name, maximum):
    if (isinstance(value, bool) or not isinstance(value, int)
            or not 0 <= value <= maximum):
        raise ValueError(name + " must be an integer from 0 through " + str(maximum))
    return value


def _require_synthetic_declaration(value):
    if value is not True:
        raise ValueError("synthetic_data must be the boolean True")


def series_candidates(records_json, max_time_seconds, max_distance_meters,
                      *, synthetic_data, max_records=MAX_RECORDS):
    """Return bounded undirected threshold-pair components from supplied records.

    Records require unique caller-supplied source_record_id values, UTC timestamps
    ending in Z, and caller-supplied planar projected x/y coordinates in meters.
    Callers must explicitly provide synthetic_data=True; the declaration is
    required but is not independently verified.
    A pair qualifies when both absolute elapsed time and Euclidean distance are
    less than or equal to their positive thresholds. Components of two or more
    records are candidate groups; isolated records are reported as singletons.
    """
    _require_synthetic_declaration(synthetic_data)
    record_limit = _limit(max_records, "max_records", MAX_RECORDS)
    time_threshold = _positive_threshold(
        max_time_seconds, "max_time_seconds", MAX_TIME_THRESHOLD_SECONDS
    )
    distance_threshold = _positive_threshold(
        max_distance_meters, "max_distance_meters",
        MAX_DISTANCE_THRESHOLD_METERS,
    )

    records = _parse_records(records_json)
    if len(records) > record_limit:
        raise ValueError("records exceed max_records; no partial result returned")
    pair_work = len(records) * (len(records) - 1) // 2
    if pair_work > MAX_PAIR_WORK:
        raise ValueError("record pairs exceed the work limit; no partial result returned")

    record_ids = []
    timestamps = []
    coordinates = []
    seen_ids = set()
    for index, record in enumerate(records):
        if (not isinstance(record, dict)
                or set(record) != {"source_record_id", "timestamp", "x", "y"}):
            raise ValueError(
                "each record must contain exactly source_record_id, timestamp, x, and y "
                "(record " + str(index) + ")"
            )
        source_record_id = _record_id(record["source_record_id"])
        if source_record_id in seen_ids:
            raise ValueError("source_record_id values must be unique")
        seen_ids.add(source_record_id)
        timestamp = _timestamp_microseconds(record["timestamp"])
        x = _number(record["x"], "x", MAX_COORDINATE_MAGNITUDE_METERS)
        y = _number(record["y"], "y", MAX_COORDINATE_MAGNITUDE_METERS)
        record_ids.append(source_record_id)
        timestamps.append(timestamp)
        coordinates.append((x, y))

    adjacency = [[] for _ in records]
    pairs = []
    decimal_time_threshold = Decimal(str(time_threshold))
    for left in range(len(records) - 1):
        x1, y1 = coordinates[left]
        for right in range(left + 1, len(records)):
            elapsed_microseconds = abs(timestamps[left] - timestamps[right])
            elapsed_seconds = elapsed_microseconds / 1_000_000
            distance_meters = math.hypot(
                x1 - coordinates[right][0],
                y1 - coordinates[right][1],
            )
            if (Decimal(elapsed_microseconds) / Decimal(1_000_000)
                    <= decimal_time_threshold
                    and distance_meters <= distance_threshold):
                pairs.append({
                    "left_input_index": left,
                    "right_input_index": right,
                    "left_source_record_id": record_ids[left],
                    "right_source_record_id": record_ids[right],
                    "elapsed_seconds": elapsed_seconds,
                    "distance_meters": distance_meters,
                })
                adjacency[left].append(right)
                adjacency[right].append(left)

    component_for = {}
    components = []
    for start in range(len(records)):
        if start in component_for or not adjacency[start]:
            continue
        component_index = len(components)
        stack = [start]
        members = []
        component_for[start] = component_index
        while stack:
            current = stack.pop()
            members.append(current)
            for neighbor in adjacency[current]:
                if neighbor not in component_for:
                    component_for[neighbor] = component_index
                    stack.append(neighbor)
        members.sort()
        components.append({
            "candidate_group_index": component_index,
            "source_record_ids": [record_ids[index] for index in members],
            "member_count": len(members),
            "qualifying_pair_count": sum(
                1 for pair in pairs
                if pair["left_input_index"] in members
            ),
        })

    unmatched = [
        record_ids[index]
        for index in range(len(records))
        if not adjacency[index]
    ]
    result = {
        "method": "deterministic undirected space-time threshold components",
        "pair_rule": (
            "Each unordered pair qualifies exactly when absolute elapsed "
            "integer microseconds divided by 1000000 as Decimal are less than "
            "or equal to Decimal(str(float(max_time_seconds))), and planar "
            "Euclidean distance from math.hypot on float x/y values is less "
            "than or equal to the float max_distance_meters threshold."
        ),
        "numeric_precision": (
            "x/y values and both thresholds are converted to binary "
            "floating-point. Time inclusion compares Decimal integer "
            "microseconds divided by 1000000 against "
            "Decimal(str(float(max_time_seconds))); the reported elapsed_seconds "
            "is a float and does not determine time inclusion. Distance "
            "inclusion uses math.hypot and compares its float result with the "
            "float max_distance_meters threshold, so near-boundary values may "
            "round and change spatial pair inclusion."
        ),
        "scope": (
            "Synthetic-only descriptive computation over caller-supplied "
            "records. The caller-declared synthetic nature is not verified. "
            "Coordinates are interpreted as planar projected x/y meters; "
            "coordinate system, projection, and units are not verified or transformed."
        ),
        "interpretation": (
            "Connected components are transitive and can contain members that "
            "do not directly satisfy both pair thresholds. This is not identity "
            "resolution, statistical significance, prediction, evidence of "
            "relationships, validated series detection, or vendor equivalence."
        ),
        "warnings": [
            "Caller-declared synthetic nature is not verified; do not supply real records.",
            "Coordinate system, projection, planar suitability, axis interpretation, "
            "and meter units are caller-asserted and are not verified or transformed.",
            "x/y values and thresholds are converted to binary floating-point; "
            "distance inclusion uses float math.hypot and a float threshold, so "
            "rounding near the distance boundary may change pair inclusion. Time "
            "inclusion instead compares Decimal microseconds with "
            "Decimal(str(float(max_time_seconds))); elapsed_seconds is float for reporting.",
            "Transitive components can contain members that are not directly similar "
            "under both thresholds.",
            "This is not identity resolution, statistical significance, prediction, "
            "evidence of relationships, validated series detection, or vendor equivalence.",
        ],
        "parameters": {
            "max_time_seconds": time_threshold,
            "max_distance_meters": distance_threshold,
            "time_comparison": "absolute elapsed seconds <= threshold",
            "distance_comparison": "planar Euclidean meters <= threshold",
            "max_records": record_limit,
            "max_time_threshold_seconds": MAX_TIME_THRESHOLD_SECONDS,
            "max_distance_threshold_meters": MAX_DISTANCE_THRESHOLD_METERS,
        },
        "input_counts": {
            "records": len(records),
            "qualifying_pairs": len(pairs),
            "candidate_groups": len(components),
            "unmatched_singletons": len(unmatched),
        },
        "candidate_groups": components,
        "pairs": pairs,
        "unmatched_singletons": unmatched,
        "limits": {
            "max_records": record_limit,
            "absolute_max_records": MAX_RECORDS,
            "max_pair_work": MAX_PAIR_WORK,
            "max_records_json_characters": MAX_RECORDS_JSON_CHARACTERS,
            "max_output_characters": MAX_OUTPUT_CHARACTERS,
        },
    }
    encoded = json.dumps(result, allow_nan=False, separators=(",", ":"))
    if len(encoded) > MAX_OUTPUT_CHARACTERS:
        raise ValueError("output exceeds the character limit; no partial result returned")
    return result


def series_candidates_json(records_json, max_time_seconds, max_distance_meters,
                           *, synthetic_data, max_records=MAX_RECORDS):
    """Return compact JSON; require synthetic_data=True and never return partial output."""
    _require_synthetic_declaration(synthetic_data)
    return json.dumps(
        series_candidates(
            records_json,
            max_time_seconds,
            max_distance_meters,
            synthetic_data=synthetic_data,
            max_records=max_records,
        ),
        allow_nan=False,
        separators=(",", ":"),
    )
