"""Descriptive statistics for one numeric synthetic-record attribute."""

import json
import math
from decimal import Decimal, InvalidOperation, localcontext


_METRICS = (
    "sum", "minimum", "maximum", "range", "mean", "median",
    "first_quartile", "third_quartile", "interquartile_range",
    "sample_variance", "sample_standard_deviation",
)
_OUT_OF_RANGE = object()


def _parse_number(text):
    try:
        return Decimal(text)
    except InvalidOperation:
        mantissa = text.lower().split("e", 1)[0].lstrip("-").replace(".", "")
        return Decimal(0) if not mantissa.strip("0") else _OUT_OF_RANGE


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def descriptive_statistics(records_json, attribute):
    """Summarize finite binary64 JSON numbers at one exact, top-level key.

    Null, absent, and blank string values are missing; other non-numbers,
    unrepresentable numbers and non-object records are invalid. See the
    notebook for the complete input, calculation, and output contract.
    """
    if not isinstance(records_json, str):
        raise ValueError("records_json must be a JSON string containing an array")
    try:
        records = json.loads(records_json, parse_int=_parse_number, parse_float=_parse_number,
                             parse_constant=_reject_constant)
    except (ValueError, RecursionError, InvalidOperation) as exc:
        raise ValueError("records_json must be a JSON string containing an array") from exc
    if not isinstance(records, list):
        raise ValueError("records_json must be a JSON string containing an array")
    if not isinstance(attribute, str) or not attribute.strip():
        raise ValueError("attribute must be a nonblank string")

    values = []
    missing = invalid = 0
    for record in records:
        if not isinstance(record, dict):
            invalid += 1
            continue
        value = record.get(attribute)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing += 1
            continue
        if not isinstance(value, Decimal):
            invalid += 1
            continue
        number = float(value)
        if not math.isfinite(number) or (number == 0 and value != 0):
            invalid += 1
            continue
        values.append(Decimal.from_float(number))

    values.sort()
    n = len(values)
    metrics = dict.fromkeys(_METRICS)
    unrepresentable = []
    zero_variance = None
    if n:
        # Decimal prevents intermediate binary64 overflow and cancellation in
        # the centered variance; exported results are still binary64 numbers.
        with localcontext() as context:
            context.prec = 1600 + len(str(n))
            total = sum(values, Decimal(0))
            mean = total / n

            def quantile(numerator):
                index, remainder = divmod((n - 1) * numerator, 4)
                if not remainder:
                    return values[index]
                return (values[index] * (4 - remainder)
                        + values[index + 1] * remainder) / 4

            q1, median, q3 = quantile(1), quantile(2), quantile(3)
            raw = {
                "sum": total, "minimum": values[0], "maximum": values[-1],
                "range": values[-1] - values[0], "mean": mean,
                "median": median, "first_quartile": q1,
                "third_quartile": q3, "interquartile_range": q3 - q1,
            }
            if n >= 2:
                # Identical binary64 inputs have exactly zero sample variance.
                zero_variance = values[0] == values[-1]
                variance = (Decimal(0) if zero_variance else
                            sum(((v - mean) ** 2 for v in values), Decimal(0))
                            / (n - 1))
                raw["sample_variance"] = variance
                raw["sample_standard_deviation"] = variance.sqrt()
            for name in _METRICS:
                if name not in raw:
                    continue
                result = float(raw[name])
                if not math.isfinite(result) or (result == 0 and raw[name] != 0):
                    unrepresentable.append(name)
                else:
                    metrics[name] = result

    return {
        "attribute": attribute,
        "total_records": len(records),
        "valid_count": n,
        "missing_count": missing,
        "invalid_count": invalid,
        "zero_variance": zero_variance,
        "metrics": metrics,
        "unrepresentable_metrics": unrepresentable,
    }


def descriptive_statistics_json(records_json, attribute):
    """Return the web-tool output as a JSON-encoded String."""
    return json.dumps(descriptive_statistics(records_json, attribute),
                      allow_nan=False, separators=(",", ":"))
