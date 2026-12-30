const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function renderWeekdayHourGrid(container, bins, captionText, formatBin) {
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
  DAYS.forEach((day, dayIndex) => {
    const row = body.insertRow();
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = day;
    row.append(heading);
    for (let hour = 0; hour < 24; hour++) {
      row.insertCell().textContent = formatBin(bins[dayIndex * 24 + hour]);
    }
  });
  container.replaceChildren(table);
}
