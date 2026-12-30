self.onmessage = event => {
  try {
    const { snapshot, pattern, ignoreCase } = event.data;
    let regex;
    try {
      regex = new RegExp(pattern, ignoreCase ? "iu" : "u");
    } catch (error) {
      self.postMessage({ type: "error", message: `Invalid regular expression: ${error.message}` });
      return;
    }
    const records = [];
    const matchedIds = [];
    let missingCount = 0;
    for (const record of snapshot.records) {
      const missing = record.mo === null || record.mo.trim().length === 0;
      if (missing) missingCount++;
      else if (regex.test(record.mo)) matchedIds.push(record.OBJECTID);
      records.push({
        OBJECTID: record.OBJECTID,
        incident_id: record.incident_id,
        source_object_id: record.source_object_id,
        missing_text: missing
      });
    }
    self.postMessage({
      type: "result",
      result: {
        revision: snapshot.revision,
        total_records: records.length,
        valid_count: records.length - missingCount,
        missing_count: missingCount,
        matched_record_count: matchedIds.length,
        matched_working_set_ids: matchedIds,
        records
      }
    });
  } catch (error) {
    self.postMessage({ type: "error", message: "Local regex worker failed." });
  }
};
