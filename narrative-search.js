const MAX_JSON_CHARS = 5_000_000;
const MAX_RECORDS = 5_000;
const MAX_TEXT_CHARS = 50_000;
const MAX_TOTAL_TEXT_CHARS = 400_000;
const MAX_MATCHES = 10_000;
const MAX_TERMS = 20;
const CONTEXT_CHARS = 40;
// Python str.strip() recognizes these ASCII characters, including 0x1c–0x1f.
const ASCII_STRIP = /^[\x09-\x0d\x1c-\x20]+|[\x09-\x0d\x1c-\x20]+$/g;
const NON_ASCII = /[^\x00-\x7f]/;

function ascii(value, name) {
  if (typeof value !== "string" || NON_ASCII.test(value)) {
    throw new Error(`${name} must be an ASCII string; Unicode casefolding and offsets differ between JavaScript and Python.`);
  }
}

function strip(value) {
  return value.replace(ASCII_STRIP, "");
}

function phrases(value, name, required) {
  const values = Array.isArray(value) ? value : value == null ? [] : [value];
  if (values.length > MAX_TERMS) throw new Error(`${name} must contain at most 20 phrases.`);
  const seen = new Set();
  const result = [];
  for (const term of values) {
    ascii(term, name);
    const trimmed = strip(term);
    if (!trimmed || trimmed.length > 100) {
      throw new Error(`${name} phrases must contain 1 to 100 characters after trimming.`);
    }
    const folded = trimmed.toLowerCase();
    if (seen.has(folded)) throw new Error(`${name} phrases must be unique ignoring case.`);
    seen.add(folded);
    result.push(trimmed);
  }
  if (required && !result.length) throw new Error(`${name} must contain at least one phrase.`);
  return result;
}

function prepare(records, include, exclude, wholeWord) {
  if (!Array.isArray(records) || records.length > MAX_RECORDS) {
    throw new Error("Synthetic records must be an array of at most 5000 records.");
  }
  const includes = phrases(include, "Include", true);
  const excludes = phrases(typeof exclude === "string" && !strip(exclude) ? [] : exclude, "Exclude", false);
  if (typeof wholeWord !== "boolean") throw new Error("wholeWord must be a Boolean.");

  const ids = new Set();
  let totalText = 0;
  const projection = [];
  for (const record of records) {
    if (!record || typeof record !== "object" || Array.isArray(record)) {
      throw new Error("Synthetic records must be objects.");
    }
    const id = record.incident_id;
    ascii(id, "Incident ID");
    if (!strip(id) || id.length > 256 || ids.has(id)) {
      throw new Error("Incident IDs must be unique nonblank strings of at most 256 characters.");
    }
    ids.add(id);
    const narrative = record.mo == null ? null : record.mo;
    if (narrative !== null) {
      ascii(narrative, "Narrative");
      if (narrative.length > MAX_TEXT_CHARS) throw new Error("A narrative exceeds 50000 characters.");
      if (strip(narrative)) totalText += narrative.length;
      if (totalText > MAX_TOTAL_TEXT_CHARS) throw new Error("Combined narrative text exceeds 400000 characters.");
    }
    projection.push({ id, narrative });
  }
  const recordsJson = JSON.stringify(projection);
  if (recordsJson.length > MAX_JSON_CHARS) throw new Error("Projected records JSON exceeds 5000000 characters.");
  return { projection, includes, excludes, wholeWord, recordsJson };
}

export function narrativeSearchParameters(records, include, exclude, wholeWord) {
  const input = prepare(records, include, exclude, wholeWord);
  return {
    records_json: input.recordsJson,
    include_terms_json: JSON.stringify(input.includes),
    exclude_terms_json: JSON.stringify(input.excludes),
    whole_word: input.wholeWord,
    context_chars: CONTEXT_CHARS
  };
}

function isWord(character) {
  return character !== undefined && /[A-Za-z0-9_]/.test(character);
}

function occurrences(text, term, wholeWord) {
  const folded = text.toLowerCase();
  const pattern = term.toLowerCase();
  const positions = [];
  let from = 0;
  while (from <= folded.length - pattern.length) {
    const start = folded.indexOf(pattern, from);
    if (start < 0) break;
    const end = start + pattern.length;
    if (!wholeWord || (!isWord(text[start - 1]) && !isWord(text[end]))) {
      positions.push(start);
      if (positions.length > MAX_MATCHES) throw new Error("Search exceeds the 10000-match output limit.");
    }
    from = start + 1;
  }
  return positions;
}

function expectedResult(input) {
  let missing = 0, valid = 0, excluded = 0, matched = 0;
  const matches = [];
  for (const { id, narrative } of input.projection) {
    if (narrative === null || !strip(narrative)) {
      missing++;
      continue;
    }
    valid++;
    // Exclusion needs only one occurrence and does not have the output limit.
    if (input.excludes.some(term => hasOccurrence(narrative, term, input.wholeWord))) {
      excluded++;
      continue;
    }
    const recordMatches = [];
    input.includes.forEach((term, termIndex) => {
      for (const start of occurrences(narrative, term, input.wholeWord)) {
        if (matches.length + recordMatches.length >= MAX_MATCHES) {
          throw new Error("Search exceeds the 10000-match output limit.");
        }
        const end = start + term.length;
        const contextStart = Math.max(0, start - CONTEXT_CHARS);
        const contextEnd = Math.min(narrative.length, end + CONTEXT_CHARS);
        recordMatches.push({ termIndex, match: {
          record_id: id, term, start, end,
          context_start: contextStart, context_end: contextEnd,
          context: narrative.slice(contextStart, contextEnd)
        } });
      }
    });
    if (recordMatches.length) matched++;
    recordMatches.sort((a, b) => a.match.start - b.match.start || a.termIndex - b.termIndex);
    matches.push(...recordMatches.map(({ match }) => match));
  }
  return {
    total_records: input.projection.length, valid_count: valid,
    missing_count: missing, invalid_count: 0, excluded_count: excluded,
    matched_record_count: matched, match_count: matches.length, matches
  };
}

function hasOccurrence(text, term, wholeWord) {
  const folded = text.toLowerCase(), pattern = term.toLowerCase();
  let from = 0;
  while (from <= folded.length - pattern.length) {
    const start = folded.indexOf(pattern, from);
    if (start < 0) return false;
    const end = start + pattern.length;
    if (!wholeWord || (!isWord(text[start - 1]) && !isWord(text[end]))) return true;
    from = start + 1;
  }
  return false;
}

// JSON.parse accepts duplicate names, which would make the tool response ambiguous.
function rejectDuplicateKeys(raw) {
  const stack = [];
  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i];
    if (ch === '"') {
      const start = i++;
      while (i < raw.length) {
        if (raw[i] === "\\") i += 2;
        else if (raw[i] === '"') break;
        else i++;
      }
      const top = stack[stack.length - 1];
      if (top && top.keys && top.expectKey) {
        const key = JSON.parse(raw.slice(start, i + 1));
        if (top.keys.has(key)) throw new Error("Duplicate result key.");
        top.keys.add(key);
        top.expectKey = false;
      }
    } else if (ch === "{") stack.push({ keys: new Set(), expectKey: true });
    else if (ch === "[") stack.push({});
    else if (ch === "}" || ch === "]") stack.pop();
    else if (ch === ",") {
      const top = stack[stack.length - 1];
      if (top && top.keys) top.expectKey = true;
    }
  }
}

function reconcile(actual, expected) {
  if (expected === null || typeof expected !== "object") return actual === expected;
  if (Array.isArray(expected)) {
    return Array.isArray(actual) && actual.length === expected.length &&
      expected.every((value, index) => reconcile(actual[index], value));
  }
  if (!actual || typeof actual !== "object" || Array.isArray(actual)) return false;
  const keys = Object.keys(expected);
  return Object.keys(actual).length === keys.length &&
    keys.every(key => Object.prototype.hasOwnProperty.call(actual, key) && reconcile(actual[key], expected[key]));
}

export function parseNarrativeSearchResult(raw, records, include, exclude, wholeWord) {
  const input = prepare(records, include, exclude, wholeWord);
  // The maximum possible notebook output (10,000 escaped matches) is below this bound.
  if (typeof raw !== "string" || raw.length > 40_000_000) {
    throw new Error("The narrative search tool returned invalid or oversized JSON.");
  }
  let result;
  try {
    result = JSON.parse(raw);
    rejectDuplicateKeys(raw);
  } catch {
    throw new Error("The narrative search tool returned invalid or ambiguous JSON.");
  }
  if (!reconcile(result, expectedResult(input))) {
    throw new Error("The narrative search result does not reconcile with the submitted records.");
  }
  return result;
}
