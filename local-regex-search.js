// All string limits are measured in UTF-16 code units.
const MAX_RECORDS = 5000;
const MAX_TEXT = 50000;
const MAX_TOTAL_TEXT = 400000;
const MAX_LABEL = 256;
const TIMEOUT_MS = 2000;

function prepareSnapshot(snapshot) {
  if (!snapshot || typeof snapshot !== "object" || Array.isArray(snapshot) ||
      snapshot.status !== "ready" || snapshot.incomplete !== false ||
      !Number.isSafeInteger(snapshot.revision) || snapshot.revision < 0 ||
      !Array.isArray(snapshot.records)) {
    throw new Error("A complete ready snapshot with a nonnegative safe-integer revision and records array is required.");
  }
  if (snapshot.records.length > MAX_RECORDS) throw new Error("The snapshot exceeds 5000 records.");
  const ids = new Set();
  const records = [];
  let totalText = 0;
  for (const record of snapshot.records) {
    if (!record || typeof record !== "object" || Array.isArray(record) ||
        !Number.isSafeInteger(record.OBJECTID) || record.OBJECTID < 1) {
      throw new Error("Every record must have a positive safe-integer OBJECTID.");
    }
    if (ids.has(record.OBJECTID)) throw new Error("OBJECTIDs must be unique within the snapshot.");
    ids.add(record.OBJECTID);
    const incidentId = record.incident_id == null ? null : record.incident_id;
    if (incidentId !== null && (typeof incidentId !== "string" || incidentId.length > MAX_LABEL)) {
      throw new Error("incident_id must be a string of at most 256 characters or missing.");
    }
    const sourceId = record.source_object_id == null ? null : record.source_object_id;
    if (sourceId !== null && !Number.isSafeInteger(sourceId) &&
        !(typeof sourceId === "string" && sourceId.length > 0 && sourceId.length <= MAX_LABEL)) {
      throw new Error("source_object_id must be a safe integer, a nonempty string of at most 256 characters, or missing.");
    }
    const text = record.mo == null ? null : record.mo;
    if (text !== null && typeof text !== "string") throw new Error("Each mo value must be a string or missing.");
    if (text !== null) {
      if (text.length > MAX_TEXT) throw new Error("An M.O. value exceeds 50000 UTF-16 code units.");
      totalText += text.length;
      if (totalText > MAX_TOTAL_TEXT) throw new Error("Combined M.O. text exceeds 400000 UTF-16 code units.");
    }
    records.push({ OBJECTID: record.OBJECTID, incident_id: incidentId, source_object_id: sourceId, mo: text });
  }
  return { revision: snapshot.revision, records };
}

function validResult(result, snapshot) {
  if (!result || typeof result !== "object" || result.revision !== snapshot.revision ||
      result.total_records !== snapshot.records.length || !Array.isArray(result.records) ||
      result.records.length !== snapshot.records.length || !Array.isArray(result.matched_working_set_ids)) return false;
  let missing = 0;
  let matched = 0;
  for (let i = 0; i < snapshot.records.length; i++) {
    const source = snapshot.records[i];
    const record = result.records[i];
    const isMissing = source.mo === null || source.mo.trim().length === 0;
    if (isMissing) missing++;
    if (!record || typeof record !== "object" || Array.isArray(record) ||
        Object.keys(record).sort().join(",") !== "OBJECTID,incident_id,missing_text,source_object_id" ||
        record.OBJECTID !== source.OBJECTID || record.incident_id !== source.incident_id ||
        record.source_object_id !== source.source_object_id || record.missing_text !== isMissing) return false;
    if (result.matched_working_set_ids[matched] === source.OBJECTID) {
      if (isMissing) return false;
      matched++;
    }
  }
  return Object.keys(result).sort().join(",") ===
    "matched_record_count,matched_working_set_ids,missing_count,records,revision,total_records,valid_count" &&
    matched === result.matched_working_set_ids.length && result.matched_record_count === matched &&
    result.missing_count === missing && result.valid_count === snapshot.records.length - missing;
}

/**
 * Search a complete applied snapshot in a same-origin module worker.
 * Returns {promise, cancel()}; cancellation rejects with an AbortError.
 * Patterns are JavaScript Unicode regexes (optional ignore-case), not semantic
 * conclusions. Results contain metadata and working-set IDs, never M.O. text.
 * Input limits: 1-100 pattern code units, 5000 records, 50000 text code
 * units per record and 400000 in total. Worker execution times out after 2s.
 */
export function startLocalRegexSearch(snapshot, pattern, ignoreCase) {
  let worker = null;
  let timer = null;
  let settled = false;
  let rejectPromise;
  const promise = new Promise((resolve, reject) => {
    rejectPromise = reject;
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      if (timer !== null) clearTimeout(timer);
      if (worker !== null) {
        worker.onmessage = null;
        worker.onerror = null;
        worker.onmessageerror = null;
        worker.terminate();
      }
      if (error) reject(error);
      else resolve(value);
    };
    try {
      if (typeof pattern !== "string" || pattern.length < 1 || pattern.length > 100) {
        throw new Error("Pattern must be a string of 1 to 100 UTF-16 code units.");
      }
      if (typeof ignoreCase !== "boolean") throw new Error("ignoreCase must be a boolean.");
      const prepared = prepareSnapshot(snapshot);
      worker = new Worker(new URL('./local-regex-worker.js', import.meta.url), {type:'module'});
      const deadline = performance.now() + TIMEOUT_MS;
      timer = setTimeout(() => finish(new Error("Local regex search timed out after 2 seconds.")), TIMEOUT_MS);
      worker.onmessage = event => {
        if (performance.now() >= deadline) {
          finish(new Error("Local regex search timed out after 2 seconds."));
          return;
        }
        const reply = event.data;
        if (reply && reply.type === "error" && typeof reply.message === "string" &&
            Object.keys(reply).sort().join(",") === "message,type") {
          finish(new Error(reply.message));
        } else if (reply && reply.type === "result" &&
                   Object.keys(reply).sort().join(",") === "result,type" &&
                   validResult(reply.result, prepared)) {
          finish(null, reply.result);
        } else {
          finish(new Error("Malformed local regex worker reply."));
        }
      };
      worker.onerror = event => {
        event.preventDefault();
        finish(new Error("Local regex worker failed."));
      };
      worker.onmessageerror = () => finish(new Error("Local regex worker sent an unreadable reply."));
      worker.postMessage({ snapshot: prepared, pattern, ignoreCase });
    } catch (error) {
      finish(error instanceof Error ? error : new Error("Local regex search failed."));
    }
  });
  return {
    promise,
    cancel() {
      if (settled) return;
      settled = true;
      if (timer !== null) clearTimeout(timer);
      if (worker !== null) {
        worker.onmessage = null;
        worker.onerror = null;
        worker.onmessageerror = null;
        worker.terminate();
      }
      rejectPromise(new DOMException("Local regex search cancelled.", "AbortError"));
    }
  };
}
