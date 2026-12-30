"""Bounded many-incident-to-reference proximity for synthetic projected meters.

Unlike the existing selected-incident geodesic search, this independent local
prototype compares many incidents to a separate caller-supplied reference set.
Projected Euclidean distances are not assumed to be geodesic distances.
"""

import json
import math
from decimal import Decimal
from fractions import Fraction


MAX_JSON_CHARACTERS = 1_000_000
MAX_POINTS_PER_INPUT = 1_000
MAX_PAIR_COMPARISONS = 250_000
MAX_MATCHES = 10_000
MAX_ID_CHARACTERS = 128
MAX_NUMERIC_CHARACTERS = 64
MAX_DECIMAL_EXPONENT = 64
MAX_ABS_COORDINATE_M = Decimal("1000000000")
MAX_DISTANCE_M = Decimal("1000000000")
COORDINATE_SYSTEM = "synthetic_projected_meters"


def _bounded_decimal(value):
    if not value.is_finite():
        raise ValueError("numbers must be finite")
    _, digits, exponent = value.as_tuple()
    if len(digits) > MAX_NUMERIC_CHARACTERS or abs(exponent) > MAX_DECIMAL_EXPONENT:
        raise ValueError("number exceeds supported precision or exponent")
    return value


def _parse_number(text):
    if len(text) > MAX_NUMERIC_CHARACTERS:
        raise ValueError("JSON numeric literals must be at most 64 characters")
    return _bounded_decimal(Decimal(text))


def _reject_constant(text):
    raise ValueError("non-standard JSON constant: " + text)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _load_points(text, name):
    if not isinstance(text, str) or len(text) > MAX_JSON_CHARACTERS:
        raise ValueError(name + " must be JSON text of at most 1000000 characters")
    try:
        rows = json.loads(
            text, parse_int=_parse_number, parse_float=_parse_number,
            parse_constant=_reject_constant, object_pairs_hook=_unique_object,
        )
    except (ValueError, ArithmeticError, RecursionError) as exc:
        raise ValueError(name + " must be valid bounded JSON without duplicate keys") from exc
    if not isinstance(rows, list) or len(rows) > MAX_POINTS_PER_INPUT:
        raise ValueError(name + " must be an array of at most 1000 points")
    counts = {"total": len(rows), "valid": 0, "missing": 0, "invalid": 0}
    points = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(name + " points must be objects")
        identifier = row.get("id")
        if (not isinstance(identifier, str) or not identifier.strip()
                or len(identifier) > MAX_ID_CHARACTERS):
            raise ValueError(name + " ids must be nonblank text of at most 128 characters")
        if identifier in seen:
            raise ValueError(name + " ids must be unique within that input")
        seen.add(identifier)
        statuses = []
        coordinates = []
        for field in ("x_m", "y_m"):
            value = row.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                statuses.append("missing")
            elif (not isinstance(value, Decimal)
                  or value.copy_abs() > MAX_ABS_COORDINATE_M):
                statuses.append("invalid")
            else:
                statuses.append("valid")
                coordinates.append(Fraction(value))
        status = ("invalid" if "invalid" in statuses
                  else "missing" if "missing" in statuses else "valid")
        counts[status] += 1
        if status == "valid":
            points.append((identifier, *coordinates))
    return sorted(points), counts


def spatial_proximity(
        incidents_json, references_json, distance_m, *,
        coordinate_system, max_matches=1000):
    """Find all reference points within an inclusive planar distance.

    Both inputs must be synthetic points on the same caller-asserted projected
    Cartesian meter plane. No CRS verification, reprojection, network distance,
    operational inference, or causal interpretation is performed.
    """
    if coordinate_system != COORDINATE_SYSTEM:
        raise ValueError("coordinate_system must be 'synthetic_projected_meters'")
    if isinstance(distance_m, bool) or not isinstance(distance_m, (int, float, Decimal)):
        raise ValueError("distance_m must be a finite number")
    try:
        distance = _bounded_decimal(Decimal(str(distance_m)))
    except (ValueError, ArithmeticError) as exc:
        raise ValueError("distance_m must be a bounded finite number") from exc
    if not 0 <= distance <= MAX_DISTANCE_M:
        raise ValueError("distance_m must be between 0 and 1000000000 inclusive")
    if (isinstance(max_matches, bool) or not isinstance(max_matches, int)
            or not 1 <= max_matches <= MAX_MATCHES):
        raise ValueError("max_matches must be an integer from 1 through 10000")
    incidents, incident_counts = _load_points(incidents_json, "incidents_json")
    references, reference_counts = _load_points(references_json, "references_json")
    if incident_counts["total"] * reference_counts["total"] > MAX_PAIR_COMPARISONS:
        raise ValueError("submitted incident/reference product exceeds 250000 pairs")

    threshold_squared = Fraction(distance) ** 2
    matches_total = 0
    matched_incidents = 0
    results = []
    for incident_id, x, y in incidents:
        nearby = []
        for reference_id, reference_x, reference_y in references:
            squared = (x - reference_x) ** 2 + (y - reference_y) ** 2
            if squared <= threshold_squared:
                matches_total += 1
                if matches_total > max_matches:
                    raise ValueError("matches exceed max_matches; no partial result returned")
                nearby.append((squared, reference_id))
        nearby.sort()
        matched_incidents += bool(nearby)
        results.append({
            "incident_id": incident_id,
            "nearby_count": len(nearby),
            "references": [
                {"reference_id": identifier, "distance_m": math.sqrt(float(squared))}
                for squared, identifier in nearby
            ],
        })
    return {
        "method": "inclusive_planar_euclidean_distance",
        "coordinate_system": COORDINATE_SYSTEM,
        "coordinate_assumption": (
            "Synthetic points on the same projected Cartesian meter plane; "
            "caller asserted, not verified or transformed."
        ),
        "interpretation": (
            "Synthetic descriptive proximity only; not travel distance, "
            "association, coverage, risk, effectiveness, or causation."
        ),
        "distance_m": float(distance),
        "max_matches": max_matches,
        "incident_counts": incident_counts,
        "reference_counts": reference_counts,
        "pair_comparisons": len(incidents) * len(references),
        "matched_incidents": matched_incidents,
        "unmatched_valid_incidents": len(incidents) - matched_incidents,
        "match_count": matches_total,
        "incidents": results,
    }


def spatial_proximity_json(
        incidents_json, references_json, distance_m, *,
        coordinate_system, max_matches=1000):
    """Return compact deterministic JSON; budget failures have no partial output."""
    return json.dumps(
        spatial_proximity(
            incidents_json, references_json, distance_m,
            coordinate_system=coordinate_system, max_matches=max_matches,
        ),
        allow_nan=False, separators=(",", ":"),
    )
