"""Descriptive concentration of synthetic records in explicit string groups."""

import json


MAX_JSON_CHARACTERS = 1_000_000
MAX_RECORDS = 10_000
MAX_GROUPS = 1_000
MAX_NAME_CHARACTERS = 256
_NUMBER = object()


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def concentration_80_20(records_json, group_attribute):
    """Describe the top fifth and the fewest groups covering 80% of records.

    Missing groups are excluded; malformed records and other group types fail.
    See the notebook for limits, tie interpretation, and the output contract.
    """
    if not isinstance(group_attribute, str) or not group_attribute.strip():
        raise ValueError("group_attribute must be a nonblank string")
    if len(group_attribute) > MAX_NAME_CHARACTERS:
        raise ValueError("group_attribute exceeds 256 characters")
    if not isinstance(records_json, str):
        raise ValueError("records_json must be a JSON string containing an array")
    if len(records_json) > MAX_JSON_CHARACTERS:
        raise ValueError("records_json exceeds 1000000 characters")
    try:
        records = json.loads(
            records_json, parse_int=lambda _: _NUMBER,
            parse_float=lambda _: _NUMBER, parse_constant=_reject_constant,
            object_pairs_hook=_unique_object,
        )
    except (ValueError, RecursionError) as exc:
        raise ValueError("records_json must be valid JSON without duplicate keys") from exc
    if not isinstance(records, list):
        raise ValueError("records_json must contain an array")
    if len(records) > MAX_RECORDS:
        raise ValueError("records_json exceeds 10000 records")

    counts = {}
    missing = 0
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("every record must be an object")
        group = record.get(group_attribute)
        if group is None or (isinstance(group, str) and not group.strip()):
            missing += 1
            continue
        if not isinstance(group, str):
            raise ValueError("group values must be strings or missing")
        if len(group) > MAX_NAME_CHARACTERS:
            raise ValueError("group value exceeds 256 characters")
        if group not in counts and len(counts) == MAX_GROUPS:
            raise ValueError("records_json exceeds 1000 distinct groups")
        counts[group] = counts.get(group, 0) + 1

    groups = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    valid = len(records) - missing
    k = (len(groups) + 4) // 5
    result = {
        "group_attribute": group_attribute,
        "total_records": len(records),
        "missing_count": missing,
        "valid_count": valid,
        "group_count": len(groups),
        "top_group_count": k,
        "groups": [{"group": name, "count": count} for name, count in groups],
        "cutoff": None,
        "top_coverage": None,
        "cutoff_coverage_range": None,
        "eighty_percent": None,
    }
    if not groups:
        return result

    cutoff_count = groups[k - 1][1]
    above = [(name, count) for name, count in groups if count > cutoff_count]
    tied = [name for name, count in groups if count == cutoff_count]
    slots = k - len(above)
    above_records = sum(count for _, count in above)
    exact_records = above_records + slots * cutoff_count
    upper_records = above_records + len(tied) * cutoff_count
    result["cutoff"] = {
        "count": cutoff_count,
        "groups_above": len(above),
        "tied_groups": tied,
        "slots_from_tie": slots,
        "tie_spans_boundary": slots < len(tied),
    }
    result["top_coverage"] = {
        "records": exact_records,
        "fraction": exact_records / valid,
    }
    result["cutoff_coverage_range"] = {
        "lower_records": above_records,
        "lower_fraction": above_records / valid,
        "upper_records": upper_records,
        "upper_fraction": upper_records / valid,
    }

    target = (4 * valid + 4) // 5
    covered = 0
    for minimum, (_, count) in enumerate(groups, 1):
        covered += count
        if covered >= target:
            break
    threshold = groups[minimum - 1][1]
    groups_above = sum(1 for _, count in groups if count > threshold)
    tied_groups = [name for name, count in groups if count == threshold]
    slots = minimum - groups_above
    result["eighty_percent"] = {
        "target_records": target,
        "minimum_group_count": minimum,
        "group_fraction": minimum / len(groups),
        "covered_records": covered,
        "covered_fraction": covered / valid,
        "cutoff": {
            "count": threshold,
            "groups_above": groups_above,
            "tied_groups": tied_groups,
            "slots_from_tie": slots,
            "tie_spans_boundary": slots < len(tied_groups),
        },
    }
    return result


def concentration_80_20_json(records_json, group_attribute):
    """Return the descriptive result as a JSON-encoded String."""
    return json.dumps(concentration_80_20(records_json, group_attribute),
                      allow_nan=False, separators=(",", ":"))
