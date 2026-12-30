export function validateWebToolUrl(value, trustedOrigins) {
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error("The web tool must have an absolute HTTPS URL.");
  }
  if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash) {
    throw new Error("The web tool URL must use HTTPS and cannot contain credentials, a query, or a fragment.");
  }
  if (!Array.isArray(trustedOrigins) || !trustedOrigins.includes(url.origin)) {
    throw new Error("The web tool origin is not in the configured trusted origins.");
  }
  return url.href.replace(/\/$/, "");
}

export function rejectDuplicateJsonKeys(raw) {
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
      const parent = stack[stack.length - 1];
      if (parent && parent.keys && parent.expectKey) {
        const key = JSON.parse(raw.slice(start, i + 1));
        if (parent.keys.has(key)) throw new Error("JSON contains a duplicate object key.");
        parent.keys.add(key);
        parent.expectKey = false;
      }
    } else if (ch === "{") stack.push({ keys: new Set(), expectKey: true });
    else if (ch === "[") stack.push({});
    else if (ch === "}" || ch === "]") stack.pop();
    else if (ch === ",") {
      const parent = stack[stack.length - 1];
      if (parent && parent.keys) parent.expectKey = true;
    }
  }
}

export async function runWebTool({
  geoprocessor, url, trustedOrigins, parameters, outputNames, onSubmitted, onStatus
}) {
  const taskUrl = validateWebToolUrl(url, trustedOrigins);
  if (!geoprocessor || typeof geoprocessor.submitJob !== "function") {
    throw new Error("The geoprocessing service is not available.");
  }
  if (!parameters || typeof parameters !== "object" || Array.isArray(parameters)) {
    throw new Error("Web tool parameters are invalid.");
  }
  if (!Array.isArray(outputNames) || outputNames.length === 0 ||
      outputNames.some((name) => typeof name !== "string" || !name.trim()) ||
      new Set(outputNames).size !== outputNames.length) {
    throw new Error("Web tool output names are invalid.");
  }

  const job = await geoprocessor.submitJob(taskUrl, parameters);
  if (onSubmitted) onSubmitted(job);
  let completed;
  try {
    completed = await job.waitForJobCompletion({ statusCallback: onStatus });
  } catch (error) {
    const status = error?.jobStatus || job.jobStatus;
    if (["job-failed", "job-cancelled", "job-timed-out"].includes(status)) {
      throw new Error(`The web tool did not complete successfully (${status}).`);
    }
    throw error;
  }
  if (completed.jobStatus !== "job-succeeded") {
    throw new Error(`The web tool did not complete successfully (${completed.jobStatus || "unknown status"}).`);
  }
  const outputs = Object.create(null);
  for (const name of outputNames) {
    const result = await completed.fetchResultData(name);
    if (result == null || result.value == null) {
      throw new Error(`The web tool did not return the required output: ${name}.`);
    }
    outputs[name] = result.value;
  }
  return { jobId: completed.jobId, outputs };
}
