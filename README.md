# Crime Analysis Workbench

Static operational-prototype app for a law enforcement agency's crime analysis team.
The app uses synthetic NIBRS-style records and is not an operational crime-prediction
or emergency-response system.

## Features

- Left and right rails with collapsible workflow and contextual panes
- 14-day default incident filter with crime, text, custom date, weekday, and time-of-day filters
- Point, heat map, and cluster views with incident counts
- Selected-feature details, basemap gallery, layer list, and temporary sketch tools
- Incident and cluster details and chart summaries
- Descriptive crime-type, district, time-of-day, and grid patterns
- ArcGIS user OAuth sign-in and sign-out
- Private hosted feature service publishing for authorized signed-in users
- Dark/light accessible theme modes
- Browser print-to-PDF pattern report, partial selected-incident summaries, and partial location-text profiles
- In-app help
- Complete portal working-set loading with field mapping, sublayer selection, and paged feature transfer
- Local mapped-field quality summaries for applied rows, with missing and invalid counts
- Synthetic/portal map, feature table, charts, patterns, and reports based on the applied records
- Synthetic-only, owner-private Notebook web-tool prototypes for temporal,
  concentration, descriptive statistics, literal M.O. search, near-repeat,
  and aoristic time-span profiles using simulated windows
- Local geodesic proximity search around a selected incident, with optional
  time direction and difference limits and temporary map markers for displayed results
- Local frequency and group-concentration tables for mapped crime type,
  offense, district, or unverified location text in the applied working set
- Local weekday/hour and hour-to-year temporal counts for applied incidents,
  with a fixed UTC offset and explicit missing/invalid timestamp counts
- Local descriptive daily count trends over explicit UTC days, including zero-count days
- Local descriptive before/after incident counts for equal-duration UTC periods
- Local before/after counts by mapped text group, with missing-value accounting
- Local descriptive victim and suspect count statistics for mapped applied records
- Local literal M.O. search and record-wide literal exclusions for complete
  synthetic or portal working sets, with incident links and ASCII-boundary limitations
- Local regular-expression M.O. search in a browser worker, with a nominal
  deadline, cancellation, source links, and explicit input limits
- Temporary planar convex-hull visualization for selected applied incidents
- Local projected square-grid counts for the built-in synthetic working set
- Local, experimental space-time candidate groups for the built-in synthetic working set

The left rail includes **Analyze** tools and narrative **Search**; the right
rail separates selected-feature **Details**, **Explore** charts and patterns,
and **Report** export. Analyze tools are grouped into spatial analysis, time
patterns and comparisons, counts and group summaries, and experimental
spatial-temporal methods. Each tool heading is an accessible disclosure;
synthetic Notebook prototypes are labeled and start collapsed. Expand a tool
to review its controls and method notes.
Analysis results remain in place when navigating between panes; changing the
applied working set invalidates them. Pattern reports include completed
synthetic grid and candidate-group results, temporal, before/after, grouped
comparison, field summary, concentration, and descriptive-statistics results
for the current scope and options; hulls, aoristic, search and near-repeat
results are not included. Partial incident
summaries export 1–100 selected records with limited fields and a capped list of
other records with matching location text; text matches do not verify a place
or relationship. Maps, photos, people and vehicle details, and other related-record
analysis are omitted. The partial location-text profile summarizes matching applied
text values, UTC hours, and offense labels; text does not verify a place. Optional
agency, analyst, and handling headings are not saved.

## Local setup

This is a plain static app; Node.js is not required.

1. Use a permitted local HTTPS or HTTP static web server.
2. Open the repository in VS Code.
3. Register an OAuth browser app in `https://localdeployment.maps.arcgis.com`.
4. Add the exact local app URL and deployed app URL as OAuth redirect URLs:
   - `http://localhost:8080/index.html`
   - `https://cdelaney585.github.io/crime-analysis-test/index.html`
5. The public client ID is configured in `config.js`.
6. Verify the ArcGIS organization URL and account privileges.
7. Run the app at the local server origin.

Example with Python: `python -m http.server 8080`

Do not use `file://` URLs. Add a new OAuth redirect whenever the origin or path changes.

## GitHub Pages

The repository includes `.github/workflows/pages.yml`.

1. In GitHub Pages settings, choose GitHub Actions.
2. Push changes to `main`.
3. Review the Actions run and deployment URL.
4. Add that exact HTTPS URL and callback URL to the OAuth registration.

The deployed app is public by default. GitHub Pages configuration does not hide the
repository source or browser-delivered configuration.

## OAuth and data security

- Only set the public OAuth client ID in `config.js`.
- Never commit passwords, access tokens, client secrets, or private records.
- Private ArcGIS content requires the signed-in user's privileges.
- Hosted synthetic outputs are created under the signed-in user's account.
- Organization sharing or public sharing must be explicitly approved.
- The app does not embed an administrator account.

## Synthetic data

The initial 1,000-record synthetic fixture is generated in the browser with fabricated
NIBRS-style fields. The publishing button creates a private hosted feature service
with the same synthetic records.

Publishing requires an ArcGIS account with:

- Create content privileges
- Publish hosted feature services privileges
- Feature editing where applicable
- Available storage and approved credits

## Validation

The separate offline browser-test workflow runs local analysis tests with the
pinned dependency in `requirements-test.txt`; it does not gate Pages or cover
the CDN-backed full app suite or live ArcGIS access.

Before operational use, verify sign-in, private item access, publishing, ownership,
sharing, PDF export, charts, filtering, browser compatibility, keyboard operation,
theme contrast, and the actual GitHub Pages base path.

NIBRS field selections and custom agency terminology must be validated against the
agency's approved data standard. Descriptive patterns are not predictive findings.

## Milestone 1 working-set behavior

The synthetic dataset and each portal load use one filtered record set. Portal
loads require sign-in, an item ID, a point sublayer, a compatible date/time field,
object-ID queries, and complete transfer within service limits. The app maps fields
automatically, labels ambiguous matches, and lets analysts correct mappings.
Required missing mappings disable affected workflows. Date boundaries include the
entire start/end calendar days in browser-local time. Weekdays also use browser-local
time, including daylight-saving changes; All days is the default. An optional
start-inclusive, end-exclusive local time range can cross midnight. Missing/invalid
timestamps are excluded and counted when a date boundary, weekday, or time range is active;
with open date and time boundaries and All days they remain in the working set. Missing/invalid point geometry rejects
the load explicitly instead of producing partial analysis.

The app compares object-ID lists and counts before and after retrieval, and
rejects missing, duplicate, or unexpected IDs. It requests WGS84 geometry and
rejects invalid or non-WGS84 responses. These checks do not provide a transactional
snapshot: edits to existing records during loading may not be detected.

For in-page integrations, `window.crimeAnalysisDataFoundation.getSnapshot()`
returns copies of the **applied** records, mappings, filters, status and revision.
Unapplied edits to filter controls do not change the snapshot. Listen for the
payload-free document `working-set-changed` event and re-read the snapshot;
loading or failed states have no records. Records can be sensitive and must not
be logged, persisted, or sent to external services without approval.

