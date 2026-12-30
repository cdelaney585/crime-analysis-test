# Crime Analysis Workbench Deployment Guide

## Prerequisites

- GitHub Desktop or Git command line
- GitHub Pages-enabled repository
- A browser with ArcGIS SDK support
- An ArcGIS Online account authorized to register browser apps
- ArcGIS publishing and storage privileges when testing hosted outputs
- ArcGIS Maps SDK for JavaScript 5.1 loaded from its CDN

## Local test

Serve the repository over localhost with a permitted static HTTP server. Do not open
the HTML through `file://`.

```text
python -m http.server 8080
```

Open `http://localhost:8080/`.

## OAuth registration

Register an OAuth-enabled browser app in ArcGIS Online. Add:

- `http://localhost:8080/index.html`
- `https://cdelaney585.github.io/crime-analysis-test/index.html`

The public OAuth client ID is configured in `config.js`. Do not put a client
secret, password, access token, or API key in browser files.

## GitHub Pages

1. On GitHub, open Repository Settings > Pages.
2. Select GitHub Actions as the deployment source.
3. Push to `main` or run the Pages workflow manually.

Pages assets have been observed with a ten-minute cache lifetime. A normal
reload immediately after deployment can mix newly served HTML with older
JavaScript. Use a hard refresh or clear the site's browser cache when verifying a
new release, and check its actual functionality; immediate propagation is not
guaranteed.
4. Verify the deployed URL and redirect callbacks.

The workflow requires `pages: write`, `id-token: write`, and read access to the
repository contents.

## Configuration

Update `config.js` for the organization URL and OAuth client ID. The theme is
defined in `styles.css`. Dark mode is the initial mode.

The configured temporal prototype points to an owner-private ArcGIS Online
Notebook web tool. Its synthetic known-result, failure, and cancellation jobs
have been checked; other organization members cannot use it unless it is shared
with them and their privileges permit execution. Execution identity and
second-account access have not been independently verified. Web-tool runs consume
credits. The prototype accepts only built-in synthetic timestamps and uses a
fixed UTC offset, not daylight-saving rules.

For another deployment, set `temporalProfileWebToolUrl` to its verified HTTPS GP
task URL and add its exact HTTPS origin to `trustedWebToolOrigins`. Do not put
credentials in either value. See `notebooks/README.md` for the tool contract and
publication steps. A configured URL alone does not verify access or results.
The current analysis notebooks do not create portal items. A separate
Notebook-created output probe is disabled after an unverified-HTTPS warning.
Notebook TLS verification, output ownership, and sharing remain unverified; the
user has deferred further investigation during development. See
`notebooks/README.md`.

The configured 80/20 group concentration tool is also owner-private. A
synthetic known-result job, including a cutoff tie and missing value, was
verified, as were invalid-input failure and cancellation; execution identity and
second-account access have not been independently verified for this tool. Runs
consume credits.
The browser submits only the selected `district`, `crime_type`, or `offense`
values from a ready built-in synthetic working set, and reconciles the complete
`concentration_json` result against those records before display. For another
deployment, set `concentration8020WebToolUrl` and the shared
`trustedWebToolOrigins` to the verified task URL and exact HTTPS origin; never
put credentials in configuration. See `notebooks/README.md`.

The synthetic descriptive-statistics prototype uses an owner-private Notebook web
tool. A known-result synthetic fixture, invalid-input failure, and cancellation
were verified; second-account access remains unverified. For another deployment,
set `descriptiveStatisticsWebToolUrl` to the verified HTTPS task URL and add its
exact origin to `trustedWebToolOrigins`. It submits only synthetic victim or
suspect counts and reconciles the results. Publishing and running the web tool
consumes ArcGIS credits.

The synthetic narrative-search prototype uses an owner-private Notebook web
tool. A synthetic known-result fixture was verified and anonymous access was
denied; cross-account access remains unverified. Set
`narrativeSearchWebToolUrl` to the verified HTTPS task URL and add its origin to
`trustedWebToolOrigins` for another deployment. It submits only built-in
synthetic incident IDs and M.O. text and independently reconciles results.
Runs consume credits.

The synthetic near-repeat prototype uses an owner-private Notebook web tool.
A known-result fixture, invalid-input failure, cancellation, anonymous-access
denial, and a live app-workflow check were verified. Cross-account access and
execution identity remain unverified. For another deployment, set
`nearRepeatWebToolUrl` to the verified task URL and add its origin to
`trustedWebToolOrigins`. It submits only built-in synthetic coordinates and
timestamps and checks observed pair counts and p-value arithmetic, not the
permutation draws. Runs consume credits.

The synthetic aoristic prototype uses an owner-private Notebook web tool. A
known-result fixture, invalid-input failure, cancellation, anonymous-access
denial, and a live app-workflow check were verified. Cross-account access and
execution identity remain unverified. Set `aoristicProfileWebToolUrl` and its
trusted origin for another deployment. The app sends fabricated windows from
built-in synthetic timestamps and checks returned counts and weights. Runs
consume credits.

The map uses SDK components for its basemap gallery, layer list, feature details,
home, zoom, and sketch tools. Sketch graphics are temporary and are not published
or used as feature edits. Verify these controls and feature selection when upgrading
the SDK.

Calcite shell panels and action bars provide the left and right rails. At widths
of 1,100 pixels or less, panes overlay the map and only one can be open at a time.
The left rail includes local and synthetic analysis and narrative search; the right rail
separates feature details, exploratory charts and patterns, and report export.
Verify keyboard navigation and pane switching after upgrading Calcite.

## Hosted output publishing

The app publishes a private hosted feature service under the signed-in user.
Name conflicts are resolved with a timestamp. The prototype uses the REST
create-service and addToDefinition workflow. It checks each edit result, the
item owner and private item-access property, and the hosted feature count.
These checks do not replace independent verification of service access, schema,
sharing, and map appearance before reuse. A failed operation may leave an item;
the app reports its ID when known and does not automatically delete it.

No destructive cleanup is performed automatically.

## Milestone 1 portal verification

Test portal loading with a point hosted fixture, including an item with more than
one query page, an empty result, end/start date and browser-local weekday boundaries
(including daylight-saving changes), missing timestamps, missing and ambiguous
fields, and a sublayer with incompatible geometry or unsupported object-ID queries.
Verify that the map, accessible feature table, incident count, charts, patterns,
selected-feature details, and report all show the same filtered record set.
Verify that unapplied weekday edits do not change the report, and Reset restores All days.
Verify inclusive/exclusive local-time boundaries, overnight ranges, repeated
daylight-saving hours, invalid inputs, and Reset restoring all hours.
Confirm that the report records the browser time-zone identifier captured when
filters were applied, or explicitly says when the browser did not report one.
For local count statistics, verify a mapped numeric fixture with valid, missing,
and invalid counts, and confirm the result and report clear after filter changes.
For local daily trends, verify UTC day boundaries, zero-count days, missing
timestamps, the calculated slope, and clearing after input or filter changes.
For grouped before/after counts, reconcile both period totals and missing group
values with a synthetic fixture; verify the 200-row display limit, report
provenance, and clearing after inputs or applied filters change.
For local M.O. search, verify that optional literal exclusions remove the
entire matching record, count exclusions once, and clear results on either edit.
For the local field summary, verify mapped, unmapped, missing, invalid, and zero
values against a synthetic fixture; confirm filter changes clear its report.
The app reports incomplete transfer or missing required mappings instead of
combining a portal count with synthetic summaries.
Verify table selection and map highlighting in the target browser and SDK version.
The map uses the feature-table component's `highlightIds` and
`arcgisSelectionChange`; cluster aggregates do not select individual table rows.
Hosted-service, authentication, and concurrent-edit checks require an authorized
fixture; mock browser tests are not a substitute.

## Operations

- Review ArcGIS privileges and credit/storage use before publishing.
- Review access and sharing at release.
- Keep test records synthetic.
- Update SDK and Calcite dependencies intentionally and test both themes.
- Use browser and ArcGIS authentication logs only for approved troubleshooting.
