const METRICS = [
  ["sum", "Sum"],
  ["minimum", "Minimum"],
  ["maximum", "Maximum"],
  ["range", "Range"],
  ["mean", "Mean"],
  ["median", "Median"],
  ["first_quartile", "First quartile"],
  ["third_quartile", "Third quartile"],
  ["interquartile_range", "Interquartile range"],
  ["sample_variance", "Sample variance"],
  ["sample_standard_deviation", "Sample standard deviation"]
];

export function renderResult(container, result, label) {
  const summary = document.createElement("p");
  summary.className = "help-text";
  summary.textContent = `${result.valid_count} of ${result.total_records} records had valid values; ` +
    `${result.missing_count} were missing and ${result.invalid_count} were invalid. ` +
    "Quartiles use linear interpolation; sample variance and standard deviation require at least two values.";
  const table = document.createElement("table");
  table.className = "concentration-results-table";
  const caption = document.createElement("caption");
  caption.textContent = `Descriptive statistics for ${label}`;
  table.append(caption);
  const header = table.createTHead().insertRow();
  for (const text of ["Statistic", "Value"]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = text;
    header.append(th);
  }
  const body = table.createTBody();
  for (const [key, text] of METRICS) {
    const row = body.insertRow();
    const name = document.createElement("th");
    name.scope = "row";
    name.textContent = text;
    row.append(name);
    const value = result.metrics[key];
    row.insertCell().textContent = value === null
      ? "Not available" : value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  }
  container.replaceChildren(summary, table);
}
