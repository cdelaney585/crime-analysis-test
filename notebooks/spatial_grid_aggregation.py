"""Bounded descriptive square-grid aggregation for synthetic point fixtures."""

import json
from decimal import Decimal
from fractions import Fraction


MAX_JSON_CHARACTERS = 1_000_000
MAX_NUMERIC_CHARACTERS = 64
MAX_DECIMAL_EXPONENT = 64
MAX_POINTS = 10_000
MAX_ABS_COORDINATE_M = Decimal("1000000000")
MIN_CELL_SIZE_M = Decimal("0.001")
MAX_CELL_SIZE_M = Decimal("1000000000")
_NUMBER_TYPES = (int, float, Decimal)


def _bounded_decimal(number, name):
    if not number.is_finite():
        raise ValueError(name + " must be a finite number")
    _, digits, exponent = number.as_tuple()
    if len(digits) > MAX_NUMERIC_CHARACTERS or abs(exponent) > MAX_DECIMAL_EXPONENT:
        raise ValueError(name + " exceeds the supported decimal precision or exponent")
    return number


def _reject_json_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _parse_json_number(value):
    if len(value) > MAX_NUMERIC_CHARACTERS:
        raise ValueError("JSON number exceeds 64 characters")
    try:
        number = Decimal(value)
    except ArithmeticError as exc:
        raise ValueError("invalid JSON number") from exc
    return _bounded_decimal(number, "JSON number")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _decimal_parameter(value, name):
    if isinstance(value, bool) or not isinstance(value, _NUMBER_TYPES):
        raise ValueError(name + " must be a finite number")
    try:
        number = Decimal(str(value))
    except (ValueError, ArithmeticError):
        raise ValueError(name + " must be a finite number") from None
    return _bounded_decimal(number, name)


def _coordinate(value, name):
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(name + " must be a finite JSON number")
    if value.copy_abs() > MAX_ABS_COORDINATE_M:
        raise ValueError(name + " exceeds the supported coordinate limit")
    return value


def _json_number(value):
    if value.denominator == 1:
        return value.numerator
    return float(value)


def spatial_grid_aggregation(points_json, cell_size_m=1000, origin_x_m=0, origin_y_m=0):
    """Count every valid point in fixed-origin, half-open square grid cells.

    Coordinates are caller-supplied projected meters. No projection, geography,
    hotspot, or coverage inference is performed.
    """
    if not isinstance(points_json, str):
        raise ValueError("points_json must be a JSON string containing an array")
    if len(points_json) > MAX_JSON_CHARACTERS:
        raise ValueError("points_json exceeds 1000000 characters")

    cell_size = _decimal_parameter(cell_size_m, "cell_size_m")
    if not MIN_CELL_SIZE_M <= cell_size <= MAX_CELL_SIZE_M:
        raise ValueError("cell_size_m must be between 0.001 and 1000000000 meters")
    origin_x = _decimal_parameter(origin_x_m, "origin_x_m")
    origin_y = _decimal_parameter(origin_y_m, "origin_y_m")
    if origin_x.copy_abs() > MAX_ABS_COORDINATE_M or origin_y.copy_abs() > MAX_ABS_COORDINATE_M:
        raise ValueError("origin coordinates exceed the supported coordinate limit")

    try:
        points = json.loads(
            points_json,
            parse_int=_parse_json_number,
            parse_float=_parse_json_number,
            parse_constant=_reject_json_constant,
            object_pairs_hook=_unique_object,
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError("points_json must be valid JSON without duplicate keys") from exc
    if not isinstance(points, list):
        raise ValueError("points_json must contain an array")
    if len(points) > MAX_POINTS:
        raise ValueError("points_json exceeds 10000 points")

    size_fraction = Fraction(cell_size)
    origin_x_fraction = Fraction(origin_x)
    origin_y_fraction = Fraction(origin_y)
    counts = {}
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("every point must be an object with x_m and y_m")
        if "x_m" not in point or "y_m" not in point:
            raise ValueError("every point must include x_m and y_m")
        x = _coordinate(point["x_m"], "x_m")
        y = _coordinate(point["y_m"], "y_m")
        column = (Fraction(x) - origin_x_fraction) // size_fraction
        row = (Fraction(y) - origin_y_fraction) // size_fraction
        counts[(column, row)] = counts.get((column, row), 0) + 1

    cells = []
    for (column, row), count in sorted(counts.items()):
        min_x = origin_x_fraction + column * size_fraction
        min_y = origin_y_fraction + row * size_fraction
        cells.append({
            "column_index": column,
            "row_index": row,
            "count": count,
            "bounds": {
                "min_x_m": _json_number(min_x),
                "min_y_m": _json_number(min_y),
                "max_x_m": _json_number(min_x + size_fraction),
                "max_y_m": _json_number(min_y + size_fraction),
            },
        })

    aggregated_points = sum(cell["count"] for cell in cells)
    if aggregated_points != len(points):
        raise AssertionError("grid counts must reconcile to all submitted points")
    return {
        "method": "fixed_origin_square_grid_count",
        "coordinate_units": "caller-supplied projected meters",
        "cell_edge_convention": "[min_x_m, max_x_m) x [min_y_m, max_y_m)",
        "cell_size_m": _json_number(size_fraction),
        "origin_x_m": _json_number(origin_x_fraction),
        "origin_y_m": _json_number(origin_y_fraction),
        "total_points": len(points),
        "aggregated_points": aggregated_points,
        "cell_count": len(cells),
        "cells": cells,
    }


def spatial_grid_aggregation_json(points_json, cell_size_m=1000, origin_x_m=0, origin_y_m=0):
    """Return a compact, deterministic JSON encoding of the grid counts."""
    return json.dumps(
        spatial_grid_aggregation(points_json, cell_size_m, origin_x_m, origin_y_m),
        allow_nan=False,
        separators=(",", ":"),
    )
