# Crime Analysis Workbench User Guide

## Purpose

This synthetic prototype helps crime analysts review the distribution of incidents,
charts, and exploratory concentration patterns. It is not a predictive or
emergency-response system.

## Sign in

Select **Sign in** and use an authorized ArcGIS Online account. Protected portal
items and hosted output publishing require the account's privileges. Select
**Sign out** to clear app credentials. This may not end a separate ArcGIS browser
session. A loaded portal layer and its selected details are removed on sign-out.

## Rails and panes

The left rail opens **Filters**, **Data**, **Sketch**, **Analyze** for spatial,
temporal, concentration, and statistics tools, and **Search** for proximity
and local or synthetic narrative search. The right rail offers **Details** for selected features, **Explore**
for charts and patterns, and **Report** for PDF export. Select the active
rail button or the pane's close button to close it. On a narrow screen, one pane
opens over the map at a time; close it to see the map. Moving between panes
does not change the applied working set or clear analysis results.

## Filter incidents

- Open **Filters** on the left rail.
- The app begins with a 14-day date window.
- Change start and end dates to adjust the scope. Leave either boundary blank for
  an open-ended range, or both blank for all dates.
- Optionally choose one weekday; **All days** is the default. Dates and weekdays
  use browser-local time with daylight-saving changes, not a separately selected zone.
- Optionally enter both local time boundaries in 24-hour `HH:MM` format. The
  start is inclusive and the end exclusive. An end earlier than the start crosses
  midnight; equal boundaries are invalid. Leave both blank for all hours.
  Weekday filtering always uses each incident's actual local calendar day, even
  for the after-midnight portion. Daylight-saving changes are respected.
- Choose a crime type or enter text from offense, M.O., weapon, location, or district fields.
- Select **Apply filters**. Use **Reset to 14 days** to restore defaults.

## Map views

- **Points** shows an incident symbol for each record.
- **Heat** shows relative concentration.
- **Clusters** groups nearby incidents and displays the incident count in each cluster.
  Neither view is a statistical hot-spot analysis.
- Select an incident or cluster to see its details in **Selected features** on
  the right. When several features are selected, use the navigation controls in
  that section. Selecting an empty area clears the selection.

## Map tools

- **Choose basemap** changes the background map.
- **Manage layers** shows map layers and lets you change their visibility.
- **Sketch** on the left rail contains the drawing tools. Sketches are not saved,
  published, or used in the analysis and disappear when the page is reloaded.
  On a narrow screen, close the pane after selecting a drawing tool to use the map.
  Select **Finish sketching** to return to incident selection or **Clear
  sketches** to remove the drawings. Sketching does not edit incidents.
- **Home** returns to the initial map extent; **Zoom** changes map scale.

## Review patterns

Open **Explore** on the right rail for incident-type and time-of-day charts.
The time-of-day chart uses the browser's local time zone.
The pane also reports the most frequent crime type, highest district count, and the
most populated grid concentration. These are descriptive summaries of the selected
records, not causation claims or forecasts.
Grid cells are 0.02 degrees in latitude and longitude; their counts are not
statistical hot spots.

## Analyze space, counts, and time

Open **Analyze** on the left rail for the following tools.
The pane groups tools under **Spatial analysis**, **Time patterns and
comparisons**, **Counts and group summaries**, and **Experimental
spatial-temporal methods**. Expand any tool's heading to reveal its controls
and method limitations. These headings work with a keyboard; synthetic
Notebook prototypes are labeled and start collapsed. Switching panes does not
clear completed results; changing the applied working set does.

For a **Convex hull of selected incidents**, select 3–10,000 records in the
applied feature table, then select **Create convex hull**. ArcGIS calculates a
planar hull locally in WGS 84 longitude/latitude and displays it as a temporary
map polygon. It requires at least three distinct, non-collinear locations; it
does not support longitude spans of 180 degrees or more or points outside the
map's Web Mercator latitude range. Distortion increases over large areas. The
hull describes only the selected points, not a hot spot, risk area, legal
boundary, or forecast. It is not saved and clears when the selection or working
set changes, or when **Clear convex hull** is selected. Zoom to the area if
needed.

For **Synthetic projected square-grid counts**, apply the desired filters to
the built-in synthetic dataset, enter a cell size from 10 to 10,000 projected
meters, and select **Count synthetic grid cells**. The complete applied
synthetic working set, up to 10,000 records, is projected locally to
WGS 84 / UTM zone 16N (EPSG:32616) and counted in square cells with fixed
projected origin (0, 0). Cell intervals include their lower edges and exclude
their upper edges. Invalid coordinates or coordinates outside the supported
UTM zone bounds (longitude −90 inclusive to −84 exclusive, latitude 0–84
inclusive) reject the run rather than dropping records.
The table and Pattern report show at most 200 ranked occupied cells. The
grid results region can be focused and scrolled horizontally to reach all
columns. The projection introduces distance distortion, and coordinate
precision can affect boundary membership; cells and counts do not establish hot spots, rates,
geographic coverage, or operational findings. This prototype
does not accept portal layers. Local projection and counting may temporarily
make the page unresponsive for large working sets. Changing the applied set
or cell size clears the result.

The **Daily count trend (local)** tool counts timestamps in the complete applied
synthetic or portal working set of up to 10,000 records. Enter inclusive UTC
start and end days as `YYYY-MM-DD`; the range must contain 1–366 days. Every day
is shown, including days with zero recorded incidents. The ordinary-least-squares
slope describes the change in daily counts per day and is unavailable for a
one-day range. The result accounts for timestamps outside the range, missing,
and invalid. Source normalization and applied filters can hide missing or invalid
source dates; date and weekday filters use browser-local time, while these bins
use UTC. Zero does not establish true absence and coverage is not verified.
The slope is not a forecast, significance test, or causal finding. Changing the
working set or dates clears the result; a current result appears in the Pattern report.

The **Local temporal profile** counts incident timestamps in the complete
applied synthetic or portal working set of up to 10,000 records. It uses a
fixed UTC offset, not daylight-saving rules, and counts missing and invalid
timestamps separately. All records contribute to the totals; valid timestamps
contribute to the 168 weekday/hour bins. Choose hour, day, week, month, quarter,
or year for the timeline. Weeks start Monday; periods without incidents are
omitted. The table shows the earliest 366 populated periods; later periods
remain counted in the grid. It analyzes recorded timestamps, not uncertain
incident time spans. Changing the working set, offset, or interval clears the
result. On screen, nonzero grid cells use four intensity steps relative to the
highest cell; the numeric counts remain available in every cell. Verify the
incident-date mapping under **Data**.

The **Before/after incident counts (local descriptive)** tool compares all
records in the applied working set (up to 10,000, without sampling). Enter four
explicit UTC timestamps as `YYYY-MM-DDTHH:MM:SSZ`. Both periods must be
positive and equal in duration; the before period must end no later than the
after period starts. Starts are inclusive and ends exclusive; a gap is allowed.
The result includes counts, after-minus-before difference, percent change
(undefined for a zero before count), records outside both periods, and
missing/invalid normalized timestamps. Portal normalization can turn invalid
source dates into blanks. Applied date, weekday, and time filters use browser-local time and can
exclude records, including those without usable dates. Neither source coverage
nor incident completeness is verified. Counts are not rates, impact, causation,
or forecasts. Changing inputs or the applied working set clears the result.
The Pattern report includes a completed comparison for the current scope.

The **Before/after counts by group (local)** tool compares recorded counts by
district, crime type, offense, or location text in the applied working set.
Enter the same four UTC boundaries described above. Text values are trimmed
and grouped case-sensitively; missing values and timestamps are accounted for.
The table displays at most 200 groups, with any display cutoff noted. District
labels are not verified geographic boundaries, and location text is not a
verified address. Counts and differences do not establish rates, impact,
causation, or predictions; source coverage and completeness are unverified.
Changing inputs or the applied working set clears the result. A completed
comparison for the current scope is included in the Pattern report.

The **Temporal profile (synthetic Notebook)** is a web-tool prototype for the built-in synthetic
dataset only. The configured tool is currently private to its owner; other users
need authorized access and the run-web-tools privilege. Runs consume ArcGIS
credits. Sign in, enter a fixed UTC offset in minutes, and select **Run temporal profile**. Its
weekday/hour table uses that offset for every incident; it does not account for
daylight-saving changes. Its daily timeline lists only dates with incidents.
Applying filters, changing the source, or editing the UTC offset clears the result.
Only timestamps are sent to the configured tool.
The app independently checks the returned hourly and daily counts and missing
or invalid totals against those submitted timestamps before displaying them.

The experimental **Aoristic time-span profile (synthetic Notebook)** uses an owner-private Notebook
web tool. Sign in with authorized access and the run-web-tools privilege.
Its interface is for the built-in
synthetic dataset only; it fabricates a 30–240 minute window starting at each
synthetic incident timestamp, using the working-set ID to choose the duration.
These are not real incident intervals. It distributes one unit uniformly
across each window's weekday/hour bins, using a fixed UTC offset without
daylight-saving changes. Filters apply to the synthetic incident timestamp, not
window overlap. The app checks returned counts and weights against those
submitted windows. Displayed weights are rounded. Runs consume ArcGIS credits;
the result is not a forecast or a verified vendor-equivalent method.

The **80/20 group concentration** prototype also uses an owner-private web tool
and consumes credits. Other users need authorized access and the run-web-tools
privilege. It accepts only the built-in synthetic dataset and lets you group by district, crime type, or offense
description. It sends only the selected group values and checks that every returned
count reconciles with the submitted records before displaying an accessible ranked
table. The top fifth uses the ceiling of one fifth of observed groups; ties at either
cutoff are reported without choosing tied groups. The separate 80% summary reports
the smallest number of highest-count groups reaching at least 80% of grouped records.
This describes supplied group counts only; it does not infer geography, rates,
causation, or future outcomes, and does not claim equivalence to a vendor product.
Changing the working set clears prior results; in-progress stale results are discarded.

The **Count statistics (local)** tool summarizes mapped victim or suspect
counts in the complete applied synthetic or portal working set of up to 10,000
records. Select a mapped field under **Data** first. Values must be whole numbers
from zero through 1,000,000,000; other values are counted as invalid and blank
values as missing. Quartiles use linear interpolation, and sample variance and
standard deviation require at least two valid values. Calculations stay in the
browser, and changing the working set or field clears the result. These are
descriptive recorded counts, not rates, causation, or predictions.

The **Descriptive statistics (synthetic Notebook)** prototype summarizes synthetic victim or suspect
counts using a configured Notebook web tool. It sends only the selected count
values and checks the results against the submitted values. Quartiles use linear
interpolation; sample variance and standard deviation require at least two valid
values. Missing counts are reported. The control is disabled until a trusted
tool is configured; runs consume ArcGIS credits and require access to that tool.
Changing the working set or attribute clears prior results.

The local **Frequency and group concentration** tool counts crime type, offense
description, district, or location text in the complete applied synthetic or
portal working set of up to 10,000 records. Map the chosen field under **Data**
first and verify the
mapping. Leading and trailing whitespace is removed; otherwise values are
case-sensitive. Missing or blank values are counted separately. The table
shows the 200 highest counts, with ties ordered by value; all records and
groups contribute to the totals. A tie across the display cutoff is noted.
Percentages and cumulative percentages use only nonblank records and are
rounded. Cumulative values follow the displayed order; ties have no meaningful
rank. The tool also reports the counts covered by the highest-count fifth of
distinct values, rounding that group count up, and the fewest highest-count
values covering at least 80% of nonblank records. It notes ties crossing either
cutoff without selecting tied values. Location text is not a verified address
or place. Changing the working set or attribute clears the result. Counts are
descriptive, not rates, causation, or predictions.

The experimental **Synthetic space-time candidate groups** tool compares up
to 250 complete applied built-in synthetic records in the browser; it does not
accept portal layers. Records require valid UTC timestamps, unique incident
and object IDs, and coordinates within the supported UTM zone bounds. Enter
positive maximum elapsed seconds and projected meters, then select
**Find synthetic candidate groups**. An unordered pair
qualifies when both thresholds are met, including their boundaries. Groups are
transitive connected components, so not every pair of members necessarily
qualifies. Locations are projected to EPSG:32616 and distances can be
distorted or affected by floating-point rounding. Dense results exceeding
1,000,000 UTF-16 code units of serialized output fail instead of being
sampled. Changing the applied set or either threshold clears the result.
The table and Pattern report show at most 50
groups, 25 incident IDs per group, and 50 unmatched singletons, with omission
counts. Select a displayed incident ID to open its details. The Pattern report
lists IDs as text; pair details are not included. Expand the **Method and limitations**
disclosure below the table for the detailed notes. These groups are not
validated series, identity resolution, evidence of relationships,
significance, risk, or predictions.

The experimental **Near-repeat pair analysis (synthetic Notebook)** uses an owner-private Notebook
web tool. Sign in with authorized access and the run-web-tools privilege. It
accepts only 2–250 complete built-in synthetic events in WGS 84 / UTM zone
16N; no events are sampled or dropped. The app projects coordinates to meters,
uses supplied half-open distance and time-lag bins, and checks observed pair
counts and p-value arithmetic against the inputs. It does not independently
rerun the permutations. The conditional time-label null assumes exchangeability
over fixed locations, without adjusting for underlying risk; results are
one-sided, Monte Carlo estimates and unadjusted for multiple testing. Distances
are subject to projection distortion. This is not a forecast, causal finding,
risk score, or a method verified equivalent to another product. Runs consume
ArcGIS credits. Changing the working set or any parameter clears results.

## Search nearby incidents

Open **Search** on the left rail. Select exactly one incident on the map or in
the feature table, then select **Use selected incident as origin**. Enter an
inclusive maximum distance in meters and select **Find nearby incidents**.
The app calculates geodesic distances locally for the complete applied working
set, excluding the origin but including other incidents at the same location.
It requires at most 10,000 applied records; narrow filters if necessary. The
total counts all matches and the table shows the nearest 200, with ties ordered
by working-set ID. Select a result to open its details. Changing the working set
clears the origin; changing a search limit or time direction clears the results.
Optionally select **Show results on map** to mark the origin with a blue square and the
displayed matches with orange rings. At most 200 matches are marked, even when
the total is larger. The markers do not change the selection, are not saved,
and are removed when the results are cleared; use **Hide results on map** to
remove them sooner. Zoom to the search area if necessary. Optionally limit the
absolute time difference in hours and choose either direction, at or before,
or at or after the origin, measured from UTC instants. Both directional choices
include equal timestamps; a blank time limit imposes no maximum. A direction
other than either, or a time limit, requires a valid origin timestamp; spatial
matches with missing or invalid timestamps are excluded and counted. With
either direction and a blank time limit, timestamps are not required. Distances
and time differences are rounded for display; filters use unrounded values.
Capturing a new origin is explicit, so opening a result does not change it.
Proximity does not establish a relationship or causation.

## Search narrative text

Open **Search** and expand **Local literal M.O. search** to search the mapped
M.O. field of the complete applied synthetic or portal working set. Text stays
in the browser and is not sent to a web tool. Enter 1–20 unique printable ASCII
terms, one per line, up to 100 characters each; surrounding spaces are removed.
Optionally enter up to 20 unique exclusion terms using the same rules. A match
anywhere in a record excludes the whole record, even when an include term
matches elsewhere. The result states how many included matches were excluded.
Matching ignores ASCII letter case. Characters immediately outside a match
must not be ASCII letters, digits, or underscores; non-ASCII characters are
not treated as word characters or case-folded. The tool accepts up to 5,000
records, 50,000 UTF-16 code units per M.O., and 400,000 code units total. It rejects
oversized or invalid input rather than sampling. The table shows counts per term
and up to 200 incident links total; counts include all matches. Duplicate incident
labels are distinguished by working-set ID, with source object IDs when available.
Missing/blank text is counted.
Changing either term list or the applied working set clears results. This is literal
matching, not negation, extraction, identity resolution, or proof of intent.
The result is not included in reports.

For **Local regular expression M.O. search**, enter a JavaScript regular
expression of 1–100 UTF-16 code units. Unicode mode (`u`) is always enabled;
matching is case-sensitive unless **Ignore case** is selected (`iu`). The
expression is applied to each nonblank mapped M.O. value without trimming it.
This tool uses the complete applied synthetic or portal working set of up to
5,000 records, with at most 50,000 UTF-16 units per M.O. value and 400,000
combined; oversized or invalid input is rejected rather than sampled.
Working-set IDs must be unique positive safe integers; incident ID text is
limited to 256 code units, and a source ID must be a safe integer or 1–256
code units of text. Narrative text stays in the browser and is not sent to a web
tool. A separate worker runs
the search and is stopped after a two-second deadline when the browser can run
its timer; tab throttling or suspension can delay this. Cancel stops a pending
search. Results count missing/blank M.O. values and show at most 200 incident
links; the match count covers all applied records. Changes to the expression,
case option, or applied working set clear results and cancel a pending search.
Regex matches are text patterns, not semantic interpretation, identity, intent,
or proof of guilt. Results are not included in reports.

Open **Search** on the left rail. **Synthetic narrative search** searches the built-in synthetic M.O. field.
Enter up to 20 literal ASCII include phrases, one per line; a record matches
if it contains any include phrase. Optionally enter up to 20 exclusion phrases;
any exclusion match removes the entire record. Phrases must be unique within
each list ignoring case and contain at most 100 characters. Whole-word matching
treats letters, digits, and underscores as word characters; matching is
case-insensitive. Only synthetic incident IDs and M.O.
text are sent to the owner-private web tool. The app checks returned matches
against those records and shows at most 200, with the full match count. Select
an incident ID to open its details and select it in the filtered feature table.
Changing the working set or search options clears prior results. Runs consume credits.
Matches are descriptive and do not infer intent or guilt.

## Export

Open **Report** on the right rail and choose a report type, then select **Export
PDF report**. Allow popups; the browser print dialog can save or print the report.
All report types identify the applied date scope, weekday, time, crime and text filters,
the browser time-zone identifier captured when filters were applied (or note when
it was not reported), incident count, creation time, and source, including the item ID and sublayer for a portal
layer. Optional agency, analyst, and handling headings apply to reports until
changed or the page is reloaded; they are not saved. Unapplied filter edits are
not included.

The default **Pattern report** includes detected summaries and, when completed
for the current working set and options, both temporal profiles, local and
grouped before/after counts, synthetic projected-grid counts, synthetic candidate
groups, field summary, 80/20 concentration, descriptive
statistics, local count statistics, daily count trend, and frequency table with
their methods and completion times. Changing the
working set or an analysis option removes the affected result from subsequent
reports until it is run again. Hulls, aoristic, search, and near-repeat results
are not included.

For **Selected incident summaries (partial)**, select 1–100 incidents in the
applied feature table before exporting. Changing the working set clears the
selection. Each summary contains a limited set of incident fields; missing values
are labeled rather than interpreted as zero. It also counts other applied
records with matching location text, showing the first 10 in working-set order.
The comparison trims and collapses whitespace and uses JavaScript lowercase, not
full Unicode case folding. It does not verify an
address, physical location, or relationship. Missing location text cannot be
matched. Maps, photos, people and vehicle details, other related-record analysis,
and unlisted fields are not included. Verify source records independently; the
summaries are not complete case reports.

For **Location text profile (partial)**, enter the complete location text in the
report pane. The report groups applied rows by trimmed, whitespace-collapsed text
using JavaScript lowercase, not full Unicode case folding. It shows matching counts,
share of nonblank location rows, rank and ties, 24 UTC-hour bins, missing or invalid
timestamps, and up to 20 case-sensitive trimmed offense labels, with a cutoff-tie
notice where relevant. It requires mapped location and incident date fields; offense
counts require a mapped offense field. Blank or unmatched requests are rejected.
Limits are 10,000 rows, 500 UTF-16 units for the request, 50,000 per location value,
1,000 per nonblank matching offense value, and 4,000,000 combined units separately
for location text and matching offense text. Exceeding a limit produces an error
rather than a partial result. Source normalization and filters can hide missing or
invalid dates, and source coverage is not verified. Matching text does not establish
an address or place; counts are not rates or causal findings. This is not a complete
location profile or a vendor-equivalent report.

The vendor's [public report descriptions](https://bairsystems.ai/reports) list
six report types. The partial incident summaries overlap only part of its Case
summary; they do not include its full case content. The location-text profile is
also partial and does not implement the complete Location profile. Crime Series
Bulletin, CompStat summary, Staffing brief, and The briefing are not implemented
as those reports. The Pattern report is a separate prototype, not a claim of
vendor equivalence.

## Load a portal layer

Open **Data** on the left rail. Sign in, enter a hosted feature item ID, and select **Load portal layer**. Private
items require access through the signed-in account.
Optionally enter a sublayer index. The app retrieves point features by object ID
in batches and checks the IDs and counts before and after loading. It refuses
missing features and unsupported ID queries. It cannot detect every edit to
existing records made during loading; reload if the source is changing.
The table retains the source object ID alongside the temporary local object ID.

## Field mapping

Open **Data** and review **Field mapping** after loading portal content. The app
automatically chooses compatible fields and labels uncertain or ambiguous matches.
Use each mapping selector to correct a match. A missing or incompatible incident
date/time field disables the working dataset. Missing optional fields disable only
their affected filters or summaries. The app reports records with missing or invalid
dates as excluded when a date boundary, weekday, or time filter is active.
Records without a valid date are included when both date boundaries are blank and
the weekday is All days and both time boundaries are blank;
they do not contribute to time-of-day charts. The table status and PDF report
show the number excluded for invalid or missing dates among records matching
the other filters.
Unmapped or missing victim and suspect counts remain missing; they are not treated
as zero.

Expand **Applied field summary (local)** under **Data** to count valid, missing,
invalid, and distinct normalized values for mapped fields in the current applied
rows. Unmapped fields are shown separately. Text is trimmed and case-sensitive;
valid count fields are whole numbers from zero through 1,000,000,000. Dates
are compared at millisecond precision. The tool accepts up to 10,000 rows,
50,000 UTF-16 code units per mapped string, and 4,000,000 combined; it fails
without sampling if a limit is exceeded. Invalid portal dates may already have
been normalized to blanks. Incident IDs are omitted because missing IDs may
have been replaced during normalization. These counts do not verify source
coverage or unique cases. Filter changes clear the result; the Pattern report
includes a completed summary for the current scope.

## Publish synthetic data

Open **Data**, sign in, and select **Publish synthetic layer**. The app creates a private hosted
feature service owned by the signed-in account. Organization sharing is not enabled
automatically in the prototype. Check ArcGIS storage and credit policies before
publishing. The app checks edit results, owner, private item access, and feature
count. If publishing or verification fails, inspect the reported item in ArcGIS
Online; it may be incomplete and is not automatically deleted.
