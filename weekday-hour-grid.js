const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function renderWeekdayHourGrid(container, bins, captionText, formatBin, getValue = null) {
  const table = document.createElement("table");
  table.className = "temporal-grid";
  const caption = document.createElement("caption");
  caption.textContent = captionText;
  table.append(caption);
  const header = table.createTHead().insertRow();
  const corner = document.createElement("th");
  corner.scope = "col";
  corner.textContent = "Weekday";
  header.append(corner);
  for (let hour = 0; hour < 24; hour++) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = String(hour).padStart(2, "0");
    header.append(th);
  }
  const body = table.createTBody();
  const maximum = getValue ? Math.max(...bins.map(getValue)) : 0;
  DAYS.forEach((day, dayIndex) => {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = day;
    row.append(heading);
    for (let hour = 0; hour < 24; hour++) {
      const bin = bins[dayIndex * 24 + hour];
      const cell = row.insertCell();
      cell.textContent = formatBin(bin);
      if (getValue && maximum > 0 && getValue(bin) > 0) {
        cell.classList.add(`temporal-count-level-${Math.ceil(getValue(bin) / maximum * 4)}`);
      }
    }
  });
  if (getValue) {
    const legend = document.createElement("p");
    legend.className = "help-text temporal-legend";
    legend.textContent = maximum
      ? `Color intensity increases in four equal steps relative to the peak of ${maximum.toLocaleString()} incidents per cell. Zero-count cells are unshaded.`
      : "All weekday/hour counts are zero; no intensity shading is shown.";
    if (maximum) {
      ["≤25%", ">25–50%", ">50–75%", ">75–100%"].forEach((label, index) => {
        const swatch = document.createElement("span");
        swatch.className = `temporal-count-level-${index + 1}`;
        swatch.textContent = label;
        legend.append(" ", swatch);
      });
    }
    container.replaceChildren(legend, table);
  } else {
    container.replaceChildren(table);
  }
}
