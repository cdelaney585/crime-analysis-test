"""Descriptive single-comparison weighted displacement difference."""

MAX_VALUE = 1_000_000_000


def weighted_displacement(intervention, buffer, comparison,
                          before_exposure, after_exposure):
    """Compare explicit before/after counts in three areas.

    Each area is a two-element list or tuple of nonnegative integer counts.
    Exposure lengths are positive integer multiples of the same unit and must
    be equal. The caller is responsible for ensuring the inputs are synthetic,
    the areas are disjoint, and the comparison is suitable for both areas.
    """
    for name, value in (("before_exposure", before_exposure),
                        ("after_exposure", after_exposure)):
        if type(value) is not int or not 1 <= value <= MAX_VALUE:
            raise ValueError(f"{name} must be an integer from 1 to {MAX_VALUE}")
    if before_exposure != after_exposure:
        raise ValueError("before and after exposures must be equal")

    areas = {}
    for name, counts in (("intervention", intervention), ("buffer", buffer),
                         ("comparison", comparison)):
        if not isinstance(counts, (list, tuple)) or len(counts) != 2:
            raise ValueError(f"{name} must be a two-element list or tuple")
        if any(type(n) is not int or not 0 <= n <= MAX_VALUE for n in counts):
            raise ValueError(f"{name} counts must be integers from 0 to {MAX_VALUE}")
        areas[name] = counts[1] - counts[0]

    local = areas["intervention"] - areas["comparison"]
    displacement = areas["buffer"] - areas["comparison"]
    total = local + displacement
    return {
        "intervention_change": areas["intervention"],
        "buffer_change": areas["buffer"],
        "comparison_change": areas["comparison"],
        "local_difference": local,
        "buffer_difference": displacement,
        "wdd": total,
        "exposure": before_exposure,
        "wdd_per_exposure_unit": total / before_exposure,
    }
