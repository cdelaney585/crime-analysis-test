# Notebook web tools

These notebooks contain synthetic-data analysis methods. The temporal profile,
80/20 concentration, descriptive statistics, narrative search, and aoristic
prototypes have been published as owner-private ArcGIS Online web tools and tested
with synthetic fixtures, as has a configured copy of the near-repeat Notebook.
The square-grid, spatial-proximity, asserted-link graph, before/after count, response-time,
CAD-workload, and weighted-displacement Notebooks are local, unpublished prototypes; they are
not yet integrated into the app.

| Notebook | Inputs | Output |
| --- | --- | --- |
| `temporal_profile.ipynb` | `incidents_json` (String), `timezone_offset_minutes` (Long) | `profile_json` (String) |
| `aoristic_profile.ipynb` | `intervals_json` (String), `timezone_offset_minutes` (Long) | `profile_json` (String) |
| `descriptive_statistics.ipynb` | `records_json` (String), `attribute` (String) | `statistics_json` (String) |
| `near_repeat.ipynb` | `records_json`, `distance_edges_json`, `time_edges_seconds_json`, `distance_unit` (String); `permutations`, `random_seed` (Long) | `analysis_json` (String) |
| `narrative_search.ipynb` | Narrative records, literal include and exclude phrases, whole-word option, context length | `search_results_json` (String) |
| `concentration_80_20.ipynb` | Synthetic records and explicit group attribute | `concentration_json` (String) |
| `spatial_grid_aggregation.ipynb` | Projected-meter synthetic points, cell size, grid origin | `aggregation_json` (String) |
| `spatial_proximity.ipynb` | Synthetic incident and reference points on a caller-asserted projected-meter plane; distance and match limit | `proximity_json` (String) |
| `link_graph.ipynb` | Synthetic nodes and caller-asserted links with source-record IDs | `result_json` (String) |
| `before_after_counts.ipynb` | Synthetic records, group field, equal-duration UTC periods, declared observation coverage | `result_json` (String) |
| `response_time_summary.ipynb` | Synthetic call-received, first-dispatch, and first-arrival timestamps | `result_json` (String) |
| `cad_workload.ipynb` | Synthetic unit assignments, exact group labels, assigned and cleared timestamps | `result_json` (String) |
| `weighted_displacement.ipynb` | Synthetic before/after counts in intervention, buffer, and comparison areas; equal exposures | Descriptive difference and per-exposure difference |

Each notebook describes its input schema, output, and assumptions; the
web-tool notebooks also describe publication steps. Configure the matching
parameters in the ArcGIS Online notebook editor, insert its generated
output-writing code, and test the published tool with synthetic fixtures
before sharing it with authorized users. Do not copy credentials or sensitive
records into notebooks or their parameters.

The temporal profile uses a fixed UTC offset and does not apply daylight-saving
rules. Its daily timeline omits dates without incidents. The statistical tool documents its quantile and variance definitions
and reports invalid or unrepresentable values. The aoristic profile
allocates each valid `[start, end)` interval over fixed-offset weekday/hour bins
in proportion to duration, assuming a uniform event time within the interval.
It counts missing, invalid, and over-366-day intervals separately and fails
without partial results above its work limit. It does not adjust for daylight
saving. The app's synthetic-only interface fabricates demo windows rather than
collecting real incident time windows.
The near-repeat prototype uses
explicitly projected coordinates and a conditional permutation test; its
notebook documents pair counting, limits, and interpretation. These tools do
not make predictions. The narrative search is a bounded literal-search
prototype; it does not implement regex, extraction, or identity resolution.
The concentration prototype counts supplied groups and explicitly reports
rounding and ties; it does not infer geography or establish vendor parity.
The square-grid prototype counts points in occupied, fixed-origin, half-open
cells, without inferring geographic coverage or statistical hot spots. Its
indices and counts use exact decimal arithmetic; fractional cell size, origin,
and bounds in JSON may be rounded to floating-point precision and should not
be used to reconstruct exact cell membership. The before/after
prototype compares equal-duration intervals and relies on caller-declared
complete coverage; it cannot verify that coverage or establish causation.
The spatial-proximity prototype compares multiple incidents with supplied
reference points using planar Euclidean distances, not geodesic or travel
distances. It does not verify or transform the caller-asserted coordinate system.
Membership uses exact decimal arithmetic; reported floating-point distances
must not be used to reconstruct boundary membership or ordering.
The asserted-link graph prototype describes only caller-supplied synthetic
nodes and links, preserving each source-record ID without verifying it. IDs
alone do not identify a source layer or provide a navigable source link. It
does not resolve identity or infer relationships, guilt, causation, or risk.
The response-time prototype reports descriptive elapsed intervals and separately
counts missing, invalid, negative, and over-seven-day values. The caller must
select and deduplicate events; no operational performance claim is implied.
The CAD-workload prototype summarizes assignment counts and valid elapsed
seconds per exact group. Overlapping assignments are summed, not deduplicated;
these totals do not establish staffing, availability, or coverage.
The weighted-displacement difference prototype uses the single-comparison
variant described by [Wheeler and Ratcliffe](https://doi.org/10.1186/s40163-018-0085-5):
the comparison's absolute change is subtracted from each of the other two
changes. It assumes that comparison is appropriate for both areas and does not
compute significance or prove causation. The separate
[ArcGIS Pro tool](https://doc.arcgis.com/en/arcgis-solutions/latest/reference/weighted-displacement-difference-tool-reference.htm)
also uses a control displacement area and reports inferential statistics and
control suitability; this prototype does not implement that workflow.
The experimental browser calculation in `../local-weighted-displacement.js`
reconciles with that prototype on synthetic counts; it is not integrated into
the app or deployed by the allowlisted Pages workflow. It does not derive area
membership or counts from the applied working set, establish source coverage, or
verify that areas are disjoint. No vendor equivalence is asserted.

The browser calculation `../local-synthetic-grid.js` accepts
synthetic point JSON with numeric `x_m` and `y_m` fields and requires
`{synthetic: true}`. Optional numeric `cellSizeM`, `originXM`, and `originYM`
default to 1,000, 0, and 0. It reproduces the fixed-origin projected-meter grid
using exact decimal cell membership for the JSON tokens and decimal forms of
the JavaScript-number options; numeric outputs are rounded. The standalone
declaration, projection, and units are not verified. The app uses this
calculation only with its built-in synthetic working set after local
projection to EPSG:32616; it does not accept portal records. The browser
modules are deployed by the allowlisted Pages workflow, but the Notebook
remains unpublished. Neither establishes hot spots, rates, geographic
coverage, or vendor equivalence.

The standalone `series_candidates.py` module is an unpublished synthetic-only
prototype, not a Notebook web tool or app feature. Callers must explicitly
declare `synthetic_data=True`; that declaration and the projected-meter
coordinate system are not verified. Each JSON record must contain exactly a
unique `source_record_id`, UTC `timestamp` ending in `Z`, and numeric `x` and
`y` projected-meter coordinates. For example, call
`series_candidates(records_json, 10, 5, synthetic_data=True)` for thresholds of
10 seconds and 5 meters. It groups incidents by transitive connected
components of pairs within caller-supplied time and planar-distance thresholds.
Members of a group need not be directly similar, and floating-point conversion
can affect threshold boundaries. The result is not validated series detection,
identity resolution, evidence of relationships, significance, or a prediction.
Do not use real records or interpret its groups operationally.

The browser counterpart `../local-series-candidates.js` is also
synthetic-only. Its standalone calculation requires the caller to
declare `{synthetic: true}` and provide `maxRecords`, `maxTimeSeconds`, and
`maxDistanceMeters`. UTC timestamps retain up to six fractional digits; time
inclusion uses integer microseconds and the decimal representation of the
JavaScript threshold. Coordinates and distances use floating-point numbers,
which can affect boundary membership. The synthetic declaration, projection,
and units remain unverified by the standalone calculation. The app uses it
only with the built-in synthetic working set after local EPSG:32616 projection;
the same interpretation limits apply.

Each notebook embeds its corresponding Python implementation so it does not
depend on the author's workspace. After changing an implementation, update its
notebook implementation cell and run:

```text
python -m unittest discover -s tests -p test_temporal_profile.py -v
python -m unittest discover -s tests -p test_aoristic_profile.py -v
python -m unittest discover -s tests -p test_descriptive_statistics.py -v
python -m unittest discover -s tests -p test_near_repeat.py -v
python -m unittest discover -s tests -p test_narrative_search.py -v
python -m unittest discover -s tests -p test_concentration_80_20.py -v
python -m unittest discover -s tests -p test_spatial_grid_aggregation.py -v
python -m unittest discover -s tests -p test_spatial_proximity.py -v
python -m unittest discover -s tests -p test_link_graph.py -v
python -m unittest discover -s tests -p test_before_after_counts.py -v
python -m unittest discover -s tests -p test_response_time_summary.py -v
python -m unittest discover -s tests -p test_cad_workload.py -v
python -m unittest discover -s tests -p test_weighted_displacement.py -v
python -m unittest discover -s tests -p test_series_candidates.py -v
```

From the repository root, test the experimental browser calculation with
`python -m unittest discover -s tests -p test_local_weighted_displacement.py -v`.
Test the standalone browser grid with
`python -m unittest discover -s tests -p test_local_synthetic_grid.py -v`.

These local tests do not establish that a web tool is published, that its
parameters are configured correctly, or that its execution and outputs have the
intended ArcGIS identity and sharing.

## Connecting the aoristic prototype

The configured owner-private web tool passed a known-result fixture, invalid-input
failure, cancellation, anonymous-access denial, and a live app-workflow check.
Cross-account access and execution identity remain unverified. For another
deployment, set `aoristicProfileWebToolUrl` in `config.js` to its verified
HTTPS task URL and add its exact origin to `trustedWebToolOrigins`. The app
submits only fabricated windows derived from the built-in synthetic incident
timestamps and checks all returned weights and counts. It does not send portal
records, collect real incident time windows, or include this result in reports.
Runs consume credits and require authorized access.

## Notebook-created portal outputs

A separate same-account identity probe logged the expected user, but its
attempt to create a synthetic portal item failed and emitted an
`InsecureRequestWarning`. A read-only check in the hosted Notebook reported
ArcGIS API for Python 2.4.4 and confirmed that its hosted-notebook `home`
initialization source includes `self._verify_cert = False`. The effective
transport configuration for each request has not been independently verified.
The probe is disabled. The user has elected to defer further investigation
during development; TLS verification, output ownership, and effective sharing,
including with a different caller, remain unverified. See
[Esri bug BUG-000187012](https://support.esri.com/en-us/bug/arcgis-api-for-python-intermittently-generates-the-inse-bug-000187012);
suppressing the warning would not resolve the underlying question.

The asynchronous web-tool client also has browser tests in
`tests/test_web_tool.py`; these require Python Playwright and an available
Chromium browser.

## Connecting the narrative search prototype

The configured narrative-search tool is owner-private. A synthetic
known-result job with inclusion, exclusion, whole-word matching, and missing
text, invalid-input failure, and cancellation were verified; anonymous access
was denied. Access by a second account remains unverified. For another deployment,
publish and verify the Notebook, set `narrativeSearchWebToolUrl` in `config.js`
to its HTTPS task URL, and add its exact origin to `trustedWebToolOrigins`. The
app submits only built-in synthetic incident IDs and M.O. text, uses up to 20
ASCII include phrases and 20 exclusions, and reconciles every returned match.
The interface shows at most 200 matches and reports the total. Runs consume credits.

## Connecting the descriptive statistics prototype

The configured descriptive-statistics tool is owner-private. A synthetic
known-result job with four values and one missing value was verified, and
anonymous service access was denied. Invalid-input failure and cancellation
were also verified; access by a second account remains unverified. For another
deployment, publish and verify
the Notebook, set `descriptiveStatisticsWebToolUrl` in `config.js` to its HTTPS
task URL, and add its exact origin to `trustedWebToolOrigins`. The app submits
only built-in synthetic victim or suspect count values and reconciles every
returned statistic. Runs consume credits.

## Connecting the temporal prototype

The configured temporal tool is private to its owner. A known-result synthetic
job and failure/cancellation jobs were verified; execution identity and
second-account access remain unverified. For another deployment, publish and
verify the tool, then set `temporalProfileWebToolUrl` in `config.js` to its HTTPS
GP task URL and add its exact HTTPS origin (without a path or trailing slash) to
`trustedWebToolOrigins`. These values are public configuration, not credentials.
The app's temporal job prototype accepts the built-in synthetic dataset only.
It sends timestamps to the configured tool, not the other incident attributes.
Web-tool executions consume credits.

## Connecting the 80/20 concentration prototype

The configured concentration tool is private to its owner. A synthetic
known-result job including a tie and a missing value, an invalid-input failure,
and cancellation were verified; execution identity and second-account access
remain unverified. For another deployment, publish and verify the tool, then set
`concentration8020WebToolUrl` in `config.js` to its HTTPS GP task URL. Add the
exact HTTPS origin (without a path or trailing slash) to
`trustedWebToolOrigins`, which is also used by the temporal tool. These public
configuration values are not credentials. The Analyze-pane control remains
disabled when the URL is missing or its origin is not trusted.

The browser accepts only a ready, signed-in, built-in synthetic working set and
submits only the selected `district`, `crime_type`, or `offense` group values as
`records_json`, plus `group_attribute`. It does not submit portal records or
credentials. The required String output is `concentration_json`; the browser
validates its complete structure and reconciles every group and coverage count
with the submitted synthetic records before showing a result. The UI explains
cutoff ties, the top-fifth and 80% methods, and limitations. Web-tool executions
consume credits. This prototype does not establish vendor equivalence.

## Connecting the near-repeat prototype

The configured near-repeat tool is owner-private. A synthetic known-result job,
invalid-input failure, cancellation, anonymous-access denial, and a live
20-event app-workflow check were verified. Access by a second account remains
unverified. For another deployment, publish and verify the Notebook privately
using its documented six-input, one-output contract, then set
`nearRepeatWebToolUrl` in `config.js` to its HTTPS task URL and add its exact
origin to `trustedWebToolOrigins`. Remove local parameter defaults that would
overwrite injected job values, insert the editor-generated output-writing cell,
and verify that the notebook save completed before publication. Do not copy
credentials into the Notebook or configuration.

The app only accepts 2–250 complete built-in synthetic events in UTM zone 16N.
It projects WGS 84 coordinates to EPSG:32616 meters and sends only projected
x/y and UTC timestamps, plus bin edges and permutation parameters. It checks
observed pair counts and p-value arithmetic against the submitted events, but
does not independently rerun the permutation draws. The conditional null,
unadjusted multiple comparisons, coordinate distortion, and other limitations
in the Notebook must be considered; this is not a forecast or verified
vendor-equivalent method. Runs consume credits. Cross-account access and
effective execution identity remain unverified.
