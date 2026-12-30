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
