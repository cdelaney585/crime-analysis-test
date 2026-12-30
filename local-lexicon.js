// Local literal matching only. Limits are measured in JavaScript UTF-16 code units.
const MAX_RECORDS = 5000;
const MAX_TERMS = 20;
const MAX_TERM_LENGTH = 100;
const MAX_ID_LENGTH = 256;
const MAX_TEXT_LENGTH = 50000;
const MAX_TOTAL_TEXT = 400000;

function isWord(character) {
  if (character === undefined) return false;
  const code = character.charCodeAt(0);
  return (code >= 65 && code <= 90) || (code >= 97 && code <= 122) ||
    (code >= 48 && code <= 57) || code === 95;
}

function foldAscii(value) {
  return value.replace(/[A-Z]/g, character =>
    String.fromCharCode(character.charCodeAt(0) + 32));
}

function hasWholeLiteral(text, foldedText, foldedTerm) {
  let from = 0;
  while (from <= foldedText.length - foldedTerm.length) {
    const start = foldedText.indexOf(foldedTerm, from);
    if (start === -1) return false;
    const end = start + foldedTerm.length;
    if (!isWord(text[start - 1]) && !isWord(text[end])) return true;
    from = start + 1;
  }
  return false;
}

function optionalLabel(value, name) {
  if (value == null) return null;
  if (typeof value !== "string" || value.length > MAX_ID_LENGTH) {
    throw new Error(`${name} must be a string of at most ${MAX_ID_LENGTH} characters or missing.`);
  }
  return value;
}

function optionalSourceId(value) {
  if (value == null) return null;
  if (typeof value === "string" && value.length > 0 && value.length <= MAX_ID_LENGTH) return value;
  if (Number.isSafeInteger(value)) return value;
  throw new Error(`source_object_id must be a safe integer, a nonempty string of at most ${MAX_ID_LENGTH} characters, or missing.`);
}

/**
 * matchLocalLexicon(snapshot, terms) accepts a ready, explicitly complete snapshot
 * with a nonnegative integer revision and normalized records. Terms are 1-20
 * unique, printable ASCII literals of 1-100 characters, without outer spaces.
 * Matching folds ASCII A-Z only; a boundary is the absence of an ASCII letter,
 * digit, or underscore immediately outside the entire literal. Non-ASCII text
 * is accepted, but is neither case-folded nor treated as an ASCII word character.
 * Missing, null, empty, and ECMAScript-whitespace-only mo values are missing.
 * Input limits are 5,000 records, 50,000 code units per mo, and 400,000 total
 * mo code units, including whitespace. Invalid input throws instead of truncating.
 * Results retain every OBJECTID and available source labels in input order.
 * Each term's matched_working_set_ids contains working-set OBJECTIDs, not incident
 * labels; they are scoped to the returned revision. No narrative text is returned.
 * Matches are literal observations, not identity or semantic determinations.
 */
export function matchLocalLexicon(snapshot, terms) {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot) ||
      snapshot.status !== "ready" || snapshot.incomplete !== false ||
      !Number.isSafeInteger(snapshot.revision) || snapshot.revision < 0 ||
      !Array.isArray(snapshot.records)) {
    throw new Error("A complete ready snapshot with a nonnegative integer revision and records array is required.");
  }
  if (snapshot.records.length > MAX_RECORDS) {
    throw new Error(`The snapshot exceeds ${MAX_RECORDS} records.`);
  }
  if (!Array.isArray(terms) || terms.length < 1 || terms.length > MAX_TERMS) {
    throw new Error(`Supply 1 to ${MAX_TERMS} literal terms as an array.`);
  }
  const seenTerms = new Set();
  const foldedTerms = [];
  for (const term of terms) {
    if (typeof term !== "string" || term.length < 1 || term.length > MAX_TERM_LENGTH ||
        !/^[\x20-\x7e]+$/.test(term) || term !== term.trim()) {
      throw new Error(`Each literal term must be 1 to ${MAX_TERM_LENGTH} printable ASCII characters without outer spaces.`);
    }
    const folded = foldAscii(term);
    if (seenTerms.has(folded)) throw new Error("Literal terms must be unique ignoring ASCII case.");
    seenTerms.add(folded);
    foldedTerms.push(folded);
  }

  const seenIds = new Set();
  const prepared = [];
  let totalText = 0;
  for (const record of snapshot.records) {
    if (!record || typeof record !== "object" || Array.isArray(record) ||
        !Number.isSafeInteger(record.OBJECTID) || record.OBJECTID < 1) {
      throw new Error("Every record must have a positive safe-integer OBJECTID.");
    }
    if (seenIds.has(record.OBJECTID)) throw new Error("OBJECTIDs must be unique within the snapshot.");
    seenIds.add(record.OBJECTID);
    const incidentId = optionalLabel(record.incident_id, "incident_id");
    const sourceId = optionalSourceId(record.source_object_id);
    const text = record.mo == null ? null : record.mo;
    if (text !== null && typeof text !== "string") {
      throw new Error("Each mo value must be a string or missing.");
    }
    if (text !== null) {
      if (text.length > MAX_TEXT_LENGTH) throw new Error(`An M.O. value exceeds ${MAX_TEXT_LENGTH} UTF-16 code units.`);
      totalText += text.length;
      if (totalText > MAX_TOTAL_TEXT) throw new Error(`Combined M.O. text exceeds ${MAX_TOTAL_TEXT} UTF-16 code units.`);
    }
    prepared.push({ OBJECTID: record.OBJECTID, incident_id: incidentId, source_object_id: sourceId, text });
  }

  const results = terms.map(term => ({ term, matched_working_set_ids: [] }));
  const records = [];
  let missingCount = 0;
  let matchedCount = 0;
  for (const record of prepared) {
    const missing = record.text === null || record.text.trim().length === 0;
    let matched = false;
    if (missing) {
      missingCount++;
    } else {
      const foldedText = foldAscii(record.text);
      foldedTerms.forEach((term, index) => {
        if (hasWholeLiteral(record.text, foldedText, term)) {
          results[index].matched_working_set_ids.push(record.OBJECTID);
          matched = true;
        }
      });
    }
    if (matched) matchedCount++;
    records.push({
      OBJECTID: record.OBJECTID,
      incident_id: record.incident_id,
      source_object_id: record.source_object_id,
      missing_text: missing
    });
  }
  return {
    revision: snapshot.revision,
    total_records: records.length,
    valid_count: records.length - missingCount,
    missing_count: missingCount,
    matched_record_count: matchedCount,
    records,
    terms: results
  };
}
