"""Synthetic conditional Knox-style near-repeat pair-count prototype."""

import bisect
import datetime as _datetime
import json
import math
import re


_MAX_JSON_CHARS = 262144
_MAX_EVENTS = 250
_MAX_BINS_PER_AXIS = 10
_MAX_PERMUTATIONS = 499
_MAX_PAIR_PERMUTATION_WORK = 12000000
_MAX_MAGNITUDE = 1e12
_MAX_SEED = 9223372036854775807
_MASK64 = (1 << 64) - 1
_SPLITMIX_INCREMENT = 0x9E3779B97F4A7C15

_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)
_LINEAR_UNITS = (
    "meters", "kilometers", "international feet", "US survey feet", "miles",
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


def _parse_json(text, name, limit):
    if not isinstance(text, str) or not text or len(text) > limit:
        raise ValueError(name + " must be nonempty JSON text within the size limit")
    try:
        return json.loads(text, parse_constant=_reject_constant, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError(name + " must be valid JSON") from exc


def _number(value, name, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " values must be JSON numbers")
    try:
        result = float(value)
    except (OverflowError, ValueError):
        raise ValueError(name + " values must be finite and in range")
    if not math.isfinite(result) or abs(result) > maximum:
        raise ValueError(name + " values must be finite and in range")
    return result


def _edges(text, name, maximum):
    values = _parse_json(text, name, 4096)
    if not isinstance(values, list) or not 2 <= len(values) <= _MAX_BINS_PER_AXIS + 1:
        raise ValueError(name + " must contain 2 to 11 increasing edges")
    edges = [_number(value, name, maximum) for value in values]
    if edges[0] != 0 or any(a >= b for a, b in zip(edges, edges[1:])):
        raise ValueError(name + " must start at 0 and increase strictly")
    return edges


def _timestamp_microseconds(value):
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("timestamp must be ISO-8601 with seconds and an explicit UTC offset")
    if value[-1] != "Z":
        offset_hour, offset_minute = int(value[-5:-3]), int(value[-2:])
        if offset_hour > 14 or offset_minute > 59 or (offset_hour == 14 and offset_minute):
            raise ValueError("timestamp has an invalid UTC offset")
    try:
        parsed = _datetime.datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        ).astimezone(_datetime.timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("timestamp is not a valid date and time") from exc
    delta = parsed - _datetime.datetime(1970, 1, 1, tzinfo=_datetime.timezone.utc)
    return ((delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds)


def _splitmix64(state):
    """Return the next fixed-algorithm SplitMix64 value and updated state."""
    state = (state + _SPLITMIX_INCREMENT) & _MASK64
    value = state
    value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & _MASK64
    return state, value ^ (value >> 31)


def _randbelow(state, limit):
    """Draw uniformly from range(limit), using rejection to avoid modulo bias."""
    ceiling = (1 << 64) - ((1 << 64) % limit)
    while True:
        state, value = _splitmix64(state)
        if value < ceiling:
            return state, value % limit


def _shuffle(values, state):
    for index in range(len(values) - 1, 0, -1):
        state, swap = _randbelow(state, index + 1)
        values[index], values[swap] = values[swap], values[index]
    return state


def near_repeat_analysis(records_json, distance_edges_json, time_edges_seconds_json,
                         distance_unit, permutations=199, random_seed=2026):
    """Run a bounded conditional space-time pair-count permutation analysis.

    All input rows are required to be complete event records. Coordinates are
    caller-supplied planar projected x/y values in the declared linear unit;
    timestamps must include an explicit timezone. See the notebook for the
    exact null, bins, p-value convention, assumptions, and limitations.
    """
    records = _parse_json(records_json, "records_json", _MAX_JSON_CHARS)
    if not isinstance(records, list) or not 2 <= len(records) <= _MAX_EVENTS:
        raise ValueError("records_json must be an array of 2 to 250 complete event records")
    if not isinstance(distance_unit, str) or distance_unit not in _LINEAR_UNITS:
        raise ValueError("distance_unit must be an explicitly named supported linear unit")
    if (isinstance(permutations, bool) or not isinstance(permutations, int)
            or not 1 <= permutations <= _MAX_PERMUTATIONS):
        raise ValueError("permutations must be an integer from 1 to 499")
    if (isinstance(random_seed, bool) or not isinstance(random_seed, int)
            or not 0 <= random_seed <= _MAX_SEED):
        raise ValueError("random_seed must be a nonnegative signed Long")

    distance_edges = _edges(distance_edges_json, "distance_edges_json", _MAX_MAGNITUDE)
    time_edges = _edges(time_edges_seconds_json, "time_edges_seconds_json", _MAX_MAGNITUDE)
    event_xy, timestamps = [], []
    for index, record in enumerate(records):
        if not isinstance(record, dict) or set(record) != {"x", "y", "timestamp"}:
            raise ValueError("each record must contain exactly x, y, and timestamp (record "
                             + str(index) + ")")
        x = _number(record["x"], "x", _MAX_MAGNITUDE)
        y = _number(record["y"], "y", _MAX_MAGNITUDE)
        event_xy.append((x, y))
        timestamps.append(_timestamp_microseconds(record["timestamp"]))

    pair_count = len(records) * (len(records) - 1) // 2
    if pair_count * (permutations + 1) > _MAX_PAIR_PERMUTATION_WORK:
        raise ValueError("requested event/permutation combination exceeds the work limit")

    spatial_bin_count = len(distance_edges) - 1
    temporal_bin_count = len(time_edges) - 1
    cell_count = spatial_bin_count * temporal_bin_count
    spatial_pairs = []
    observed = [0] * cell_count
    for left in range(len(records) - 1):
        x1, y1 = event_xy[left]
        for right in range(left + 1, len(records)):
            x2, y2 = event_xy[right]
            distance = math.hypot(x1 - x2, y1 - y2)
            spatial_bin = bisect.bisect_right(distance_edges, distance) - 1
            if spatial_bin < 0 or spatial_bin >= spatial_bin_count:
                spatial_pairs.append(-1)
            else:
                spatial_pairs.append(spatial_bin)
                temporal_bin = bisect.bisect_right(time_edges, abs(timestamps[left] - timestamps[right]) / 1000000.0) - 1
                if 0 <= temporal_bin < temporal_bin_count:
                    observed[spatial_bin * temporal_bin_count + temporal_bin] += 1

    permutation_totals = [0] * cell_count
    at_least_observed = [0] * cell_count
    state = random_seed
    for _ in range(permutations):
        shuffled = list(timestamps)
        state = _shuffle(shuffled, state)
        permuted_counts = [0] * cell_count
        pair_index = 0
        for left in range(len(records) - 1):
            left_time = shuffled[left]
            for right in range(left + 1, len(records)):
                spatial_bin = spatial_pairs[pair_index]
                if spatial_bin >= 0:
                    lag = abs(left_time - shuffled[right]) / 1000000.0
                    temporal_bin = bisect.bisect_right(time_edges, lag) - 1
                    if 0 <= temporal_bin < temporal_bin_count:
                        permuted_counts[spatial_bin * temporal_bin_count + temporal_bin] += 1
                pair_index += 1
        for cell, count in enumerate(permuted_counts):
            permutation_totals[cell] += count
            if count >= observed[cell]:
                at_least_observed[cell] += 1

    cells = []
    for spatial_bin in range(spatial_bin_count):
        for temporal_bin in range(temporal_bin_count):
            cell = spatial_bin * temporal_bin_count + temporal_bin
            mean = permutation_totals[cell] / permutations
            cells.append({
                "distance_bin_index": spatial_bin,
                "distance_low_inclusive": distance_edges[spatial_bin],
                "distance_high_exclusive": distance_edges[spatial_bin + 1],
                "distance_unit": distance_unit,
                "time_bin_index": temporal_bin,
                "time_low_seconds_inclusive": time_edges[temporal_bin],
                "time_high_seconds_exclusive": time_edges[temporal_bin + 1],
                "observed_pairs": observed[cell],
                "permutation_mean_pairs": mean,
                "permutation_counts_at_least_observed": at_least_observed[cell],
                "p_value_upper_tail_plus_one": (1 + at_least_observed[cell]) / (permutations + 1),
            })

    return {
        "method": "conditional Knox-style unordered event-pair counts with time-label permutation",
        "input_completeness": {
            "provided_records": len(records),
            "validated_complete_records": len(records),
            "missing_or_invalid_records_dropped": 0,
            "external_source_completeness_verified": False,
        },
        "coordinate_assumption": "caller attests x/y are planar projected coordinates in the declared linear unit; CRS is not validated",
        "distance_unit": distance_unit,
        "distance_edges": distance_edges,
        "time_edges_seconds": time_edges,
        "pair_counting": "each unordered pair of distinct rows once; distance and absolute time lag; one cell for each pair within both edge ranges; other pairs outside specified bins",
        "bin_rule": "half-open [low, high); first lower edge is 0; exact interior edge enters the bin beginning at that edge; final outer edge is excluded",
        "coincident_and_tied_events": "same-place distance 0 and tied-time lag 0 are included in first bins; equal values are retained and permuted as a multiset; duplicate rows remain distinct events",
        "null_model": "conditional exchangeability: independently shuffle the observed timestamp multiset over fixed observed locations, preserving both marginal sets; no risk adjustment",
        "permutation_algorithm": "Fisher-Yates with SplitMix64 and unbiased rejection-sampled indices; deterministic for this specified algorithm and seed",
        "permutations": permutations,
        "random_seed": random_seed,
        "p_value_convention": "one-sided over-representation; (1 + number of generated permutation counts >= observed count)/(permutations + 1); ties count against significance; Monte Carlo minimum 1/(B+1)",
        "multiple_testing": "cell p-values are unadjusted; searching multiple bins increases false-positive risk",
        "pair_totals": {
            "all_unordered_pairs": pair_count,
            "observed_pairs_inside_both_bin_ranges": sum(observed),
            "pairs_outside_at_least_one_bin_range": pair_count - sum(observed),
        },
        "cells": cells,
        "limitations": [
            "The exchangeability null is not a homogeneous-risk correction; spatial/temporal risk heterogeneity, population at risk, reporting, boundaries, and missing events can invalidate its interpretation.",
            "The caller must supply a complete, consistently defined event population, correct timezone-aware timestamps, a projected coordinate plane, and the correct matching linear unit; completeness and CRS cannot be verified from these fields.",
            "Bin widths and edge range are caller-selected; this is a finite-bin test, not a continuous-distance estimator, causal model, forecast, or operational risk score.",
            "The Monte Carlo p-values are not exact enumeration, cells are dependent, and no multiple-comparison correction is applied.",
            "This prototype is not verified for parity with the ArcGIS Near Repeat Calculator or any vendor implementation."
        ],
    }


def near_repeat_analysis_json(records_json, distance_edges_json, time_edges_seconds_json,
                              distance_unit, permutations=199, random_seed=2026):
    """Return the analysis in a JSON-encoded String for a web-tool output."""
    result = near_repeat_analysis(records_json, distance_edges_json, time_edges_seconds_json,
                                  distance_unit, permutations, random_seed)
    return json.dumps(result, allow_nan=False, separators=(",", ":"))