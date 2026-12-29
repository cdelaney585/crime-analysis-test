"""Bounded keyword-in-context search for synthetic narrative records."""

import json


_MAX_JSON_CHARS = 5_000_000
_MAX_RECORDS = 5_000
_MAX_RECORD_TEXT_CHARS = 50_000
_MAX_TOTAL_TEXT_CHARS = 400_000
_MAX_TERMS = 20
_MAX_TERM_CHARS = 100
_MAX_TOTAL_TERMS = 40
_MAX_SEARCH_WORK = 20_000_000
_MAX_CONTEXT_CHARS = 200
_MAX_MATCHES = 10_000
_MAX_ID_CHARS = 256
_MIN_LONG = -(2 ** 63)
_MAX_LONG = 2 ** 63 - 1


def _reject_constant(value):
    raise ValueError("non-standard JSON constant: " + value)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _parse_json(text, name, maximum):
    if not isinstance(text, str) or not text or len(text) > maximum:
        raise ValueError(name + " must be nonempty JSON text within the size limit")
    try:
        return json.loads(text, parse_constant=_reject_constant,
                          object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError(name + " must be valid JSON") from exc


def _terms(text, name, allow_empty):
    values = _parse_json(text, name, _MAX_JSON_CHARS)
    if not isinstance(values, list) or len(values) > _MAX_TERMS:
        raise ValueError(name + " must be a JSON array of at most 20 phrases")
    if not values and not allow_empty:
        raise ValueError(name + " must contain at least one phrase")
    result = []
    folded_seen = set()
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value) > _MAX_TERM_CHARS:
            raise ValueError(name + " phrases must be nonblank strings of at most 100 characters")
        folded = value.casefold()
        if not folded:
            raise ValueError(name + " phrases must not casefold to an empty string")
        if folded in folded_seen:
            raise ValueError(name + " phrases must be unique ignoring case")
        folded_seen.add(folded)
        result.append((value, folded))
    return result


def _fold_with_boundaries(text):
    """Return casefolded text and source-codepoint boundary maps."""
    folded_parts = []
    start_boundary = {}
    end_boundary = {}
    offset = 0
    start_boundary[0] = 0
    end_boundary[0] = 0
    for source_index, character in enumerate(text):
        part = character.casefold()
        folded_parts.append(part)
        next_offset = offset + len(part)
        start_boundary.setdefault(offset, source_index)
        end_boundary[offset] = source_index
        start_boundary.setdefault(next_offset, source_index + 1)
        end_boundary[next_offset] = source_index + 1
        offset = next_offset
    return "".join(folded_parts), start_boundary, end_boundary


def _prefix_table(pattern):
    table = [0] * len(pattern)
    matched = 0
    for index in range(1, len(pattern)):
        while matched and pattern[index] != pattern[matched]:
            matched = table[matched - 1]
        if pattern[index] == pattern[matched]:
            matched += 1
            table[index] = matched
    return table


def _is_word_character(character):
    return character == "_" or character.isalnum()


def _occurrences(text, pattern, whole_word, folded_text=None,
                 start_boundary=None, end_boundary=None):
    """Yield source-codepoint (start, end) spans, including overlaps."""
    if folded_text is None:
        folded_text, start_boundary, end_boundary = _fold_with_boundaries(text)
    table = _prefix_table(pattern)
    matched = 0
    for index, character in enumerate(folded_text):
        while matched and character != pattern[matched]:
            matched = table[matched - 1]
        if character == pattern[matched]:
            matched += 1
        if matched == len(pattern):
            folded_start = index + 1 - len(pattern)
            folded_end = index + 1
            if folded_start in start_boundary and folded_end in end_boundary:
                source_start = start_boundary[folded_start]
                source_end = end_boundary[folded_end]
                has_left_boundary = (source_start == 0 or
                                     not _is_word_character(text[source_start - 1]))
                has_right_boundary = (source_end == len(text) or
                                      not _is_word_character(text[source_end]))
                if (not whole_word or (has_left_boundary and has_right_boundary)):
                    yield source_start, source_end
            matched = table[matched - 1]


def _record_id(value):
    if isinstance(value, str):
        return 0 < len(value) <= _MAX_ID_CHARS and bool(value.strip())
    return (isinstance(value, int) and not isinstance(value, bool)
            and _MIN_LONG <= value <= _MAX_LONG)


def narrative_search(records_json, include_terms_json, exclude_terms_json="[]",
                     whole_word=False, context_chars=80):
    """Search top-level narrative text in records using bounded literal matching.

    See the notebook for the exact schema, casefold/offset contract, accounting,
    limits, interpretation, and ArcGIS Online publication instructions.
    """
    records = _parse_json(records_json, "records_json", _MAX_JSON_CHARS)
    if not isinstance(records, list) or len(records) > _MAX_RECORDS:
        raise ValueError("records_json must be an array of at most 5000 records")
    includes = _terms(include_terms_json, "include_terms_json", allow_empty=False)
    excludes = _terms(exclude_terms_json, "exclude_terms_json", allow_empty=True)
    all_terms = includes + excludes
    if len(all_terms) > _MAX_TOTAL_TERMS:
        raise ValueError("the combined phrase count must not exceed 40")
    if not isinstance(whole_word, bool):
        raise ValueError("whole_word must be a Boolean")
    if (isinstance(context_chars, bool) or not isinstance(context_chars, int)
            or not 0 <= context_chars <= _MAX_CONTEXT_CHARS):
        raise ValueError("context_chars must be a Long from 0 to 200")

    validated = []
    invalid_count = missing_count = total_text_chars = folded_text_chars = 0
    for record in records:
        if not isinstance(record, dict) or not _record_id(record.get("id")):
            invalid_count += 1
            continue
        narrative = record.get("narrative")
        if narrative is None or (isinstance(narrative, str) and not narrative.strip()):
            missing_count += 1
            continue
        if not isinstance(narrative, str) or len(narrative) > _MAX_RECORD_TEXT_CHARS:
            invalid_count += 1
            continue
        total_text_chars += len(narrative)
        if total_text_chars > _MAX_TOTAL_TEXT_CHARS:
            raise ValueError("combined narrative text exceeds the 400000-character limit")
        folded_length = len(narrative.casefold())
        folded_text_chars += folded_length
        if folded_text_chars * len(all_terms) > _MAX_SEARCH_WORK:
            raise ValueError("requested search exceeds the bounded text/phrase work limit")
        validated.append((record["id"], narrative))

    matches = []
    excluded_count = 0
    matched_record_count = 0
    for record_id, narrative in validated:
        folded_text, start_boundary, end_boundary = _fold_with_boundaries(narrative)
        is_excluded = False
        for _, pattern in excludes:
            if next(_occurrences(narrative, pattern, whole_word, folded_text,
                                 start_boundary, end_boundary), None) is not None:
                is_excluded = True
                break
        if is_excluded:
            excluded_count += 1
            continue

        record_matches = []
        for term_index, (term, pattern) in enumerate(includes):
            for start, end in _occurrences(narrative, pattern, whole_word, folded_text,
                                           start_boundary, end_boundary):
                context_start = max(0, start - context_chars)
                context_end = min(len(narrative), end + context_chars)
                record_matches.append((start, term_index, {
                    "record_id": record_id,
                    "term": term,
                    "start": start,
                    "end": end,
                    "context_start": context_start,
                    "context_end": context_end,
                    "context": narrative[context_start:context_end],
                }))
                if len(matches) + len(record_matches) > _MAX_MATCHES:
                    raise ValueError("search result exceeds the 10000-match output limit")
        if record_matches:
            record_matches.sort(key=lambda item: (item[0], item[1]))
            matches.extend(item[2] for item in record_matches)
            matched_record_count += 1

    return {
        "total_records": len(records),
        "valid_count": len(validated),
        "missing_count": missing_count,
        "invalid_count": invalid_count,
        "excluded_count": excluded_count,
        "matched_record_count": matched_record_count,
        "match_count": len(matches),
        "matches": matches,
    }


def narrative_search_json(records_json, include_terms_json, exclude_terms_json="[]",
                          whole_word=False, context_chars=80):
    """Return the web-tool output as a JSON-encoded String."""
    result = narrative_search(records_json, include_terms_json, exclude_terms_json,
                              whole_word, context_chars)
    return json.dumps(result, ensure_ascii=True, allow_nan=False, separators=(",", ":"))