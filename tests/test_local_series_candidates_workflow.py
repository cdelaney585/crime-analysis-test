import functools
import http.server
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalSeriesCandidatesWorkflowTests(unittest.TestCase):
    """Offline wiring tests; the injected planar operator is not a projection oracle."""

    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT))
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.page = self.browser.new_page()
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.unexpected_requests = []

        def offline_only(route):
            if route.request.url.startswith(self.origin + "/") and route.request.method == "GET":
                route.continue_()
            else:
                self.unexpected_requests.append(route.request.url)
                route.abort()

        self.page.route("**/*", offline_only)
        self.page.goto(self.origin + "/tests/test_local_series_candidates_workflow.py")
        self.page.evaluate("""async selectionEnabled => {
          document.body.innerHTML = `
            <calcite-input id="synthetic-series-time"></calcite-input>
            <calcite-input id="synthetic-series-distance"></calcite-input>
            <button id="synthetic-series-run" disabled>Run</button>
            <p id="synthetic-series-status"></p><div id="synthetic-series-results"></div>`;
          // Local custom-element stand-ins expose the same value/event interface;
          // loading the Calcite CDN would violate these offline tests.
          window.timeInput = document.querySelector('#synthetic-series-time');
          window.distanceInput = document.querySelector('#synthetic-series-distance');
          timeInput.value = '10';
          distanceInput.value = '1';
          timeInput.disabled = true;
          distanceInput.disabled = true;
          window.runButton = document.querySelector('#synthetic-series-run');
          window.statusElement = document.querySelector('#synthetic-series-status');
          window.results = document.querySelector('#synthetic-series-results');
          window.makeRecords = count => Array.from({length: count}, (_, index) => ({
            OBJECTID: index + 1, incident_id: `SYN-${String(index + 1).padStart(5, '0')}`,
            incident_date: new Date(Date.UTC(2024, 0, 1) + index * 1000).toISOString(),
            longitude: -87 + index / 1024, latitude: 41
          }));
          window.snapshot = {
            source: 'synthetic', status: 'ready', incomplete: false, revision: 1,
            itemId: null, sublayerId: null, provenance: null, excludedMissingDate: 0,
            sourceLabel: 'Built-in synthetic dataset', records: makeRecords(3)
          };
          window.projectionCalls = 0;
          window.operatorLoads = 0;
          window.projectedPoints = [];
          window.projectionTargets = [];
          window.holdProjection = false;
          window.projectionError = '';
          window.throwSnapshot = false;
          window.outputMode = 'valid';
          window.projectionScale = 1024;
          class Point { constructor(values) { Object.assign(this, values); } }
          class SpatialReference { constructor(values) { Object.assign(this, values); } }
          window.operatorLoaded = true;
          const projectOperator = {
            isLoaded: () => window.operatorLoaded,
            async load() { window.operatorLoads++; window.operatorLoaded = true; },
            execute(point, target) {
              window.projectedPoints.push(point);
              window.projectionTargets.push(target.wkid);
              if (outputMode === 'null') return null;
              return {
                type: outputMode === 'polygon' ? 'polygon' : 'point',
                spatialReference: {wkid: outputMode === 'wrong-crs' ? 4326 : target.wkid},
                x: outputMode === 'nan' ? NaN : outputMode === 'huge' ? 1e10 :
                  (point.longitude + 87) * projectionScale,
                y: (point.latitude - 41) * projectionScale
              };
            }
          };
          window.projectionLoader = async () => {
            window.projectionCalls++;
            if (holdProjection) await new Promise(resolve => {window.releaseProjection = resolve;});
            if (projectionError) throw new Error(projectionError);
            return {Point, SpatialReference, projectOperator};
          };
          window.selectionCalls = [];
          window.selectionMode = 'success';
          window.selectionError = 'Unable to select';
          window.selectIncident = (objectId, revision, isCurrent) => {
            const call = {objectId, revision, isCurrent};
            selectionCalls.push(call);
            if (selectionMode === 'throw') throw new Error(selectionError);
            if (selectionMode === 'reject') return Promise.reject(new Error(selectionError));
            if (selectionMode === 'pending') {
              return new Promise((resolve, reject) => {
                call.resolve = resolve; call.reject = reject;
              });
            }
            return Promise.resolve(selectionMode === 'success');
          };
          window.initializeWorkflow = (await import('/local-series-candidates-workflow.js'))
            .initializeLocalSeriesCandidatesWorkflow;
          window.workflow = initializeWorkflow({
            getSnapshot: () => {
              if (throwSnapshot) throw new Error('Snapshot unavailable');
              return snapshot;
            },
            loadProjection: projectionLoader, timeInput, distanceInput, runButton,
            status: statusElement, results,
            selectIncident: selectionEnabled ? selectIncident : undefined
          });
        }""", self._testMethodName.startswith("test_selection"))

    def tearDown(self):
        try:
            self.assertEqual(self.unexpected_requests, [], "Unexpected network activity")
        finally:
            self.page.close()

    def run_workflow(self):
        self.page.evaluate("runButton.click()")
        self.page.wait_for_function(
            "!runButton.disabled && /completed|failed/.test(statusElement.textContent)"
        )

    def report(self):
        return self.page.evaluate("workflow.getReport()")

    def status(self):
        return self.page.locator("#synthetic-series-status").inner_text()

    def test_api_controls_fail_closed(self):
        result = self.page.evaluate("""() => {
          const valid = {getSnapshot: () => snapshot, loadProjection: projectionLoader,
            timeInput, distanceInput, runButton, status: statusElement, results};
          const errors = [];
          for (const options of [null, {}, [], 3,
              {...valid, getSnapshot: null}, {...valid, loadProjection: null},
              ...['timeInput', 'distanceInput', 'runButton', 'status', 'results'].map(key =>
                ({...valid, [key]: {}})),
              {...valid, timeInput: document.createElement('p')},
              {...valid, timeInput: null, distanceInput: {}},
              {...valid, selectIncident: 42},
              {...valid, timeInput: null, selectIncident: {}}]) {
            try { initializeWorkflow(options); }
            catch (error) { errors.push(error.message); }
          }
          return errors;
        }""")
        self.assertEqual(len(result), 15)
        self.assertTrue(all("Local series candidates require" in error for error in result))
        self.assertIsNone(self.report())

    def test_missing_cached_controls_return_inert_workflow_without_side_effects(self):
        result = self.page.evaluate("""() => {
          const valid = {getSnapshot: () => { throw new Error('must not read'); },
            loadProjection: () => { throw new Error('must not load'); },
            timeInput, distanceInput, runButton, status: statusElement, results};
          const reports = [];
          runButton.disabled = true;
          timeInput.disabled = true;
          distanceInput.disabled = true;
          statusElement.textContent = 'Old markup';
          results.textContent = 'Unchanged';
          for (const key of ['timeInput', 'distanceInput', 'runButton', 'status', 'results']) {
            for (const value of [null, undefined]) {
              const workflow = initializeWorkflow({...valid, [key]: value});
              reports.push(workflow.getReport());
            }
          }
          return {reports, disabled: runButton.disabled,
            inputsDisabled: [timeInput.disabled, distanceInput.disabled], status: statusElement.textContent,
            results: results.textContent};
        }""")
        self.assertEqual(result["reports"], [None] * 10)
        self.assertTrue(result["disabled"])
        self.assertEqual(result["inputsDisabled"], [True, True])
        self.assertEqual(result["status"], "Old markup")
        self.assertEqual(result["results"], "Unchanged")
        self.assertEqual(self.page.evaluate("projectionCalls"), 0)

    def test_initializer_enables_inputs_and_run_control_shipped_disabled(self):
        self.assertFalse(self.page.locator("#synthetic-series-run").is_disabled())
        self.assertEqual(self.page.evaluate("[timeInput.disabled, distanceInput.disabled]"),
                         [False, False])
        self.run_workflow()
        self.assertIsNotNone(self.report())

    def test_transitive_inclusive_groups_projection_and_generic_report(self):
        self.page.evaluate("operatorLoaded = false")
        self.run_workflow()
        report = self.report()
        self.assertEqual(report["revision"], 1)
        self.assertEqual(report["field"], "space_time")
        self.assertIn("EPSG:32616", report["fieldLabel"])
        self.assertIn("transitive", report["fieldLabel"])
        self.assertEqual(report["sourceLabel"], "Built-in synthetic dataset")
        self.assertRegex(report["createdAt"], r"Z$")
        self.assertEqual(report["content"]["rows"], [[
            "Candidate group", "1", "3", "2",
            '["SYN-00001","SYN-00002","SYN-00003"]', "0"
        ]])
        notes = " ".join(report["content"]["notes"])
        for text in [
            "3 complete records", "2 qualifying unordered pairs", "1 candidate groups",
            "0 unmatched singletons", "seconds <= 10", "meters <= 1",
            "EPSG:4326", "EPSG:32616", "distortion", "transitive connected components",
            "need not directly satisfy", "not validated series", "identity resolution",
            "relationship evidence", "statistical significance", "risk assessment",
            "prediction", "No geographic validity or vendor parity", "no network submission",
            "Display omissions: 0 group rows; 0 grouped source IDs", "integer microseconds",
            "binary floating-point", "not displayed or exported"
        ]:
            self.assertIn(text, notes)
        self.assertEqual(self.page.evaluate("projectionCalls"), 1)
        self.assertEqual(self.page.evaluate("operatorLoads"), 1)
        self.assertEqual(self.page.evaluate("projectionTargets"), [32616] * 3)
        self.assertEqual(self.page.evaluate("projectedPoints.map(p => p.spatialReference.wkid)"),
                         [4326] * 3)
        self.assertEqual(self.page.locator("#synthetic-series-results tbody tr").count(), 1)
        self.assertIn("EPSG:32616", report["content"]["caption"])
        # A detached report cannot be mutated to poison subsequent exports.
        self.page.evaluate("const copy = workflow.getReport(); copy.content.rows[0][0] = 'poison'")
        self.assertEqual(self.report()["content"]["rows"][0][0], "Candidate group")

    def test_time_and_distance_boundaries_and_microseconds(self):
        self.page.evaluate("""() => {
          snapshot.records = makeRecords(2);
          snapshot.records[1].incident_date = '2024-01-01T00:00:10.000001Z';
        }""")
        self.run_workflow()
        self.assertEqual(len(self.report()["content"]["rows"]), 2)
        self.page.evaluate("snapshot.records[1].incident_date = '2024-01-01T00:00:10Z'")
        self.run_workflow()
        self.assertEqual(self.report()["content"]["rows"][0][0], "Candidate group")
        self.page.evaluate("distanceInput.value = '0.9999999999999999'")
        self.run_workflow()
        self.assertEqual(len(self.report()["content"]["rows"]), 2)
        self.page.evaluate("""() => {
          distanceInput.value = '100000'; timeInput.value = '31536000';
          snapshot.records = makeRecords(0);
        }""")
        self.run_workflow()
        self.assertIsNotNone(self.report())

    def test_threshold_rejections_before_projection(self):
        for field, values in [
            ("timeInput", ["", " ", "0", "-1", "Infinity", "NaN", "31536000.1",
                           "0x10", "1_000", "1e999", "1e-999", "1" * 65]),
            ("distanceInput", ["", "0", "-1", "100000.00001", "5 meters", "NaN"])
        ]:
            for value in values:
                with self.subTest(field=field, value=value):
                    self.page.evaluate("""([field, value]) => {
                      timeInput.value = '10'; distanceInput.value = '1';
                      window[field].value = value;
                    }""", [field, value])
                    self.run_workflow()
                    self.assertIn("failed", self.status())
                    self.assertIsNone(self.report())
        self.assertEqual(self.page.evaluate("projectionCalls"), 0)

    def test_ready_provenance_and_complete_snapshot_gates(self):
        cases = [
            "snapshot = null",
            "snapshot.status = 'loading'",
            "snapshot.incomplete = true",
            "delete snapshot.incomplete",
            "snapshot.records = null",
            "snapshot.source = 'portal'",
            "snapshot.source = 'Synthetic'",
            "snapshot.itemId = 'portal-item'",
            "snapshot.sublayerId = 0",
            "snapshot.provenance = {}",
            "snapshot.revision = -1",
            "snapshot.revision = NaN",
            "snapshot.revision = '1'",
            "snapshot.revision = Number.MAX_SAFE_INTEGER + 1",
            "snapshot.records[0].source_object_id = 1",
            "snapshot.records = makeRecords(251)"
        ]
        self.page.evaluate("window.original = structuredClone(snapshot)")
        for code in cases:
            with self.subTest(code=code):
                self.page.evaluate("snapshot = structuredClone(original); " + code)
                self.run_workflow()
                self.assertIn("failed", self.status())
                self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)
                self.assertIsNone(self.report())
        self.assertEqual(self.page.evaluate("projectionCalls"), 0)

    def test_invalid_duplicate_ids_invalid_timestamps_and_coordinates_reject_all(self):
        cases = [
            "snapshot.records[0] = null",
            "snapshot.records[0].incident_id = ''",
            "snapshot.records[0].incident_id = 3",
            "snapshot.records[0].incident_id = ' spaced '",
            "snapshot.records[0].incident_id = 'control\\u0000'",
            "snapshot.records[0].incident_id = 'a'.repeat(129)",
            "snapshot.records[1].incident_id = snapshot.records[0].incident_id",
            "snapshot.records[1].OBJECTID = snapshot.records[0].OBJECTID",
            "snapshot.records[0].OBJECTID = 0",
            "snapshot.records[0].OBJECTID = '1'",
            "snapshot.records[0].OBJECTID = Number.MAX_SAFE_INTEGER + 1",
            "snapshot.records[0].incident_date = null",
            "snapshot.records[0].incident_date = '2024-02-30T00:00:00Z'",
            "snapshot.records[0].incident_date = '0000-01-01T00:00:00Z'",
            "snapshot.records[0].incident_date = '2024-01-01T00:00:00+00:00'",
            "snapshot.records[0].incident_date = '2024-01-01T00:00:00.1234567Z'",
            "snapshot.records[0].incident_date = '2024-01-01T24:00:00Z'",
            "snapshot.records[0].longitude = -90.00001",
            "snapshot.records[0].longitude = -84",
            "snapshot.records[0].longitude = '-87'",
            "snapshot.records[0].latitude = -0.01",
            "snapshot.records[0].latitude = 84.01",
            "snapshot.records[0].latitude = NaN"
        ]
        self.page.evaluate("window.original = structuredClone(snapshot)")
        for code in cases:
            with self.subTest(code=code):
                self.page.evaluate("snapshot = structuredClone(original); " + code)
                self.run_workflow()
                self.assertIn("failed", self.status())
                self.assertIsNone(self.report())
        self.assertEqual(self.page.evaluate("projectionCalls"), 0)

    def test_simultaneous_events_including_equivalent_utc_spellings_qualify(self):
        self.page.evaluate("""() => {
          snapshot.records = makeRecords(3);
          const timestamps = [
            '2024-01-01T00:00:00Z',
            '2024-01-01T00:00:00.000Z',
            '2024-01-01T00:00:00.000000Z'
          ];
          snapshot.records.forEach((record, index) => {
            record.incident_date = timestamps[index];
            record.longitude = -87;
          });
          timeInput.value = '.000001';
          distanceInput.value = '.000001';
        }""")
        self.run_workflow()
        report = self.report()
        self.assertEqual(report["content"]["rows"][0][2:4], ["3", "3"])
        self.assertIn("valid simultaneous UTC timestamps", " ".join(report["content"]["notes"]))
        self.page.evaluate("""() => {
          snapshot.records.forEach(record => {
            record.incident_date = '2024-01-01T00:00:00.123456Z';
          });
        }""")
        self.run_workflow()
        self.assertEqual(self.report()["content"]["rows"][0][2:4], ["3", "3"])

    def test_previously_filtered_missing_dates_do_not_make_applied_snapshot_partial(self):
        self.page.evaluate("snapshot.excludedMissingDate = 12")
        self.run_workflow()
        report = self.report()
        self.assertIsNotNone(report)
        notes = " ".join(report["content"]["notes"])
        self.assertIn("3 complete records", notes)
        self.assertIn("Applied filters may already exclude records", notes)
        self.assertIn("no records are sampled or dropped by this workflow", notes)
        self.assertEqual(self.page.evaluate("projectedPoints.length"), 3)

    def test_valid_coordinate_id_and_calendar_edges(self):
        self.page.evaluate("""() => {
          snapshot.records = [
            {...makeRecords(1)[0], incident_id: '😀'.repeat(128), longitude: -90,
              latitude: 0, incident_date: '0001-01-01T00:00:00Z'},
            {...makeRecords(2)[1], longitude: -84.0000001, latitude: 84,
              incident_date: '2024-02-29T23:59:59.123456Z'}
          ];
        }""")
        self.run_workflow()
        self.assertIsNotNone(self.report())
        self.assertEqual(self.page.evaluate("projectedPoints.length"), 2)

    def test_summary_and_table_precede_expandable_method_details(self):
        self.run_workflow()
        results = self.page.locator("#synthetic-series-results")
        self.assertIn("not validated series", results.inner_text())
        self.assertTrue(results.locator("table").evaluate(
            "(table) => !!(table.compareDocumentPosition(table.parentElement.querySelector('details')) & Node.DOCUMENT_POSITION_FOLLOWING)"))
        details = results.locator("details")
        self.assertFalse(details.evaluate("(element) => element.open"))
        details.locator("summary").focus()
        self.page.keyboard.press("Enter")
        self.assertTrue(details.evaluate("(element) => element.open"))
        self.assertIn("Projected distances have distortion", details.inner_text())
        self.assertTrue(any("Projected distances have distortion" in note
                            for note in self.report()["content"]["notes"]))

    def test_over_limit_guides_analyst_to_apply_filters(self):
        self.page.evaluate("snapshot.records = makeRecords(251)")
        self.run_workflow()
        self.assertIn("Apply filters to reduce the complete synthetic working set to 250 records or fewer",
                      self.status())
        self.assertIsNone(self.report())

    def test_empty_singleton_and_no_matches(self):
        for count in [0, 1, 3]:
            with self.subTest(count=count):
                self.page.evaluate("""count => {
                  snapshot.records = makeRecords(count);
                  distanceInput.value = '.00001';
                }""", count)
                self.run_workflow()
                report = self.report()
                self.assertEqual(len(report["content"]["rows"]), count)
                self.assertTrue(all(row[0] == "Unmatched singleton"
                                    for row in report["content"]["rows"]))
                self.assertIn(f"{count} complete records", " ".join(report["content"]["notes"]))
        self.assertEqual(self.page.evaluate("projectionCalls"), 2)

    def test_native_calcite_and_working_set_events_clear_report_and_dom(self):
        for target, event in [
            ("timeInput", "input"), ("timeInput", "change"),
            ("timeInput", "calciteInputInput"), ("timeInput", "calciteInputChange"),
            ("distanceInput", "calciteInputInput"), ("distanceInput", "calciteInputChange"),
            ("document", "working-set-changed")
        ]:
            with self.subTest(event=event, target=target):
                self.run_workflow()
                self.assertIsNotNone(self.report())
                self.page.evaluate(f"{target}.dispatchEvent(new Event('{event}'))")
                self.assertIsNone(self.report())
                self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)
                self.assertIn("discarded", self.status())

    def test_report_reads_invalidate_silent_changes_and_snapshot_errors(self):
        changes = [
            "timeInput.value = '11'",
            "distanceInput.value = '2'",
            "snapshot.revision++",
            "snapshot.status = 'loading'",
            "snapshot.incomplete = true",
            "snapshot.source = 'portal'",
            "snapshot.itemId = 'portal-item'",
            "snapshot.records[0].longitude += .0001",
            "snapshot.records[0].incident_id = 'new-id'",
            "throwSnapshot = true"
        ]
        self.page.evaluate("window.original = structuredClone(snapshot)")
        for code in changes:
            with self.subTest(code=code):
                self.page.evaluate("""() => {
                  snapshot = structuredClone(original); throwSnapshot = false;
                  timeInput.value = '10'; distanceInput.value = '1';
                }""")
                self.run_workflow()
                self.assertIsNotNone(self.report())
                self.page.evaluate(code)
                self.assertIsNone(self.report())
                self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)
                self.assertRegex(self.status(), r"discarded|Could not verify")

    def test_async_stale_projection_cannot_render_or_restore_report(self):
        cases = [
            "timeInput.value = '11'",
            "distanceInput.value = '2'",
            "snapshot.revision++",
            "snapshot.records[0].incident_date = '2024-01-02T00:00:00Z'",
            "snapshot.source = 'portal'",
            "throwSnapshot = true",
            "timeInput.dispatchEvent(new Event('calciteInputInput'))",
            "document.dispatchEvent(new Event('working-set-changed'))"
        ]
        self.page.evaluate("window.original = structuredClone(snapshot)")
        for code in cases:
            with self.subTest(code=code):
                self.page.evaluate("""() => {
                  snapshot = structuredClone(original); throwSnapshot = false;
                  timeInput.value = '10'; distanceInput.value = '1';
                  holdProjection = true; window.releaseProjection = null;
                  runButton.click();
                }""")
                self.page.wait_for_function("typeof releaseProjection === 'function'")
                self.assertTrue(self.page.locator("#synthetic-series-run").is_disabled())
                self.page.evaluate(code)
                self.page.evaluate("releaseProjection()")
                self.page.wait_for_function("!runButton.disabled")
                self.assertIsNone(self.report())
                self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)
                self.assertRegex(self.status(), r"discarded|failed")
        self.page.evaluate("""() => {
          snapshot = structuredClone(original); throwSnapshot = false;
          holdProjection = false; timeInput.value = '10'; distanceInput.value = '1';
        }""")
        self.run_workflow()
        self.assertIsNotNone(self.report())

    def test_report_read_during_pending_work_invalidates_even_if_input_is_restored(self):
        self.page.evaluate("holdProjection = true; runButton.click()")
        self.page.wait_for_function("typeof releaseProjection === 'function'")
        self.page.evaluate("timeInput.value = '11'")
        self.assertIsNone(self.report())
        self.assertIn("discarded", self.status())
        self.page.evaluate("timeInput.value = '10'; releaseProjection()")
        self.page.wait_for_function("!runButton.disabled")
        self.assertIsNone(self.report())
        self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)

    def test_projection_errors_are_visible_and_fail_closed(self):
        for mode in ["null", "polygon", "wrong-crs", "nan", "huge"]:
            with self.subTest(mode=mode):
                self.page.evaluate("mode => {outputMode = mode;}", mode)
                self.run_workflow()
                self.assertIn("failed", self.status())
                self.assertIsNone(self.report())
                self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)
        self.page.evaluate("""() => {
          outputMode = 'valid';
          projectionError = 'Unable to load https://example.invalid/path?token=secret token=secret';
        }""")
        self.run_workflow()
        self.assertIn("Unable to load", self.status())
        self.assertNotIn("secret", self.status())
        self.assertNotIn("https://", self.status())

    def test_group_row_member_and_singleton_omissions_are_explicit(self):
        self.page.evaluate("""() => {
          snapshot.records = makeRecords(250);
          for (let i = 0; i < 250; i++) {
            snapshot.records[i].longitude = -87 + (Math.floor(i / 2) * 4 + i % 2) / 1024;
          }
        }""")
        self.run_workflow()
        report = self.report()
        self.assertEqual(len(report["content"]["rows"]), 50)
        notes = " ".join(report["content"]["notes"])
        self.assertIn("125 candidate groups", notes)
        self.assertIn("75 group rows; 150 grouped source IDs", notes)
        self.page.evaluate("""() => {
          snapshot.records = makeRecords(250); distanceInput.value = '1000';
        }""")
        self.run_workflow()
        report = self.report()
        self.assertEqual(report["content"]["rows"][0][2], "250")
        self.assertEqual(report["content"]["rows"][0][-1], "225")
        self.assertIn("0 group rows; 225 grouped source IDs", " ".join(report["content"]["notes"]))
        self.page.evaluate("distanceInput.value = '.00001'")
        self.run_workflow()
        report = self.report()
        self.assertEqual(len(report["content"]["rows"]), 50)
        self.assertIn("200 singleton rows/source IDs", " ".join(report["content"]["notes"]))

    def test_source_ids_are_literal_text_not_html(self):
        self.page.evaluate("""() => {
          snapshot.records[0].incident_id = '<img src=x onerror="window.injected=true">';
          snapshot.records[1].incident_id = '<script>window.injected=true</script>';
        }""")
        self.run_workflow()
        self.assertEqual(self.page.locator("#synthetic-series-results img, "
                                           "#synthetic-series-results script").count(), 0)
        self.assertIsNone(self.page.evaluate("window.injected"))
        row = self.report()["content"]["rows"][0]
        self.assertIn("<img", row[4])
        self.assertIn("<script>", row[4])
        self.assertIn("<img", self.page.locator("#synthetic-series-results tbody").inner_text())
        self.assertEqual(self.page.locator("#synthetic-series-results button").count(), 0)

    def test_selection_group_and_singleton_buttons_use_object_ids_and_keyboard(self):
        self.page.evaluate("""() => {
          snapshot.records[0].OBJECTID = 40;
          snapshot.records[1].OBJECTID = 80;
          snapshot.records[2].OBJECTID = 120;
        }""")
        self.run_workflow()
        report_before = self.report()
        buttons = self.page.locator("#synthetic-series-results button.narrative-result-link")
        self.assertEqual(buttons.count(), 3)
        self.assertEqual(buttons.nth(1).get_attribute("type"), "button")
        self.assertEqual(buttons.nth(1).get_attribute("aria-label"), "View incident SYN-00002")
        buttons.nth(1).focus()
        self.page.keyboard.press("Enter")
        self.page.wait_for_function("statusElement.textContent === 'Incident details opened.'")
        self.assertEqual(self.page.evaluate(
            "selectionCalls.map(call => [call.objectId, call.revision, call.isCurrent()])"
        ), [[80, 1, True]])
        self.assertEqual(self.report(), report_before)
        self.page.evaluate("distanceInput.value = '.00001'")
        self.run_workflow()
        self.assertTrue(all(row[0] == "Unmatched singleton"
                            for row in self.report()["content"]["rows"]))
        buttons.nth(2).focus()
        self.page.keyboard.press("Space")
        self.page.wait_for_function("selectionCalls.length === 2")
        self.assertEqual(self.page.evaluate("selectionCalls[1].objectId"), 120)
        self.assertEqual(self.report()["content"]["rows"][2][4], '["SYN-00003"]')

    def test_selection_overlapping_and_duplicate_attempts_only_latest_is_current(self):
        self.run_workflow()
        self.page.evaluate("""() => {
          selectionMode = 'pending';
          const buttons = results.querySelectorAll('button');
          buttons[0].click();
          buttons[0].click();
          buttons[1].click();
        }""")
        self.assertEqual(self.page.evaluate("selectionCalls.map(call => call.isCurrent())"),
                         [False, False, True])
        self.assertEqual(self.page.evaluate("selectionCalls.map(call => call.objectId)"), [1, 1, 2])
        self.page.evaluate("selectionCalls[2].resolve(true)")
        self.page.wait_for_function("statusElement.textContent === 'Incident details opened.'")
        self.page.evaluate("""() => {
          selectionCalls[0].resolve(false);
          selectionCalls[1].reject(new Error('old rejected selection'));
        }""")
        self.assertEqual(self.status(), "Incident details opened.")
        self.assertIsNotNone(self.report())

    def test_selection_silent_changes_and_events_reject_pending_results(self):
        self.page.evaluate("window.original = structuredClone(snapshot)")
        for code in [
            "timeInput.value = '11'",
            "distanceInput.value = '2'",
            "snapshot.revision++",
            "snapshot.source = 'portal'",
            "snapshot.records[0].OBJECTID = 99",
            "snapshot.records[0].incident_id = 'replacement'",
            "snapshot.records[0].longitude += .0001",
            "snapshot.status = 'loading'",
            "snapshot.incomplete = true",
            "throwSnapshot = true",
            "timeInput.dispatchEvent(new Event('calciteInputInput'))",
            "document.dispatchEvent(new Event('working-set-changed'))"
        ]:
            with self.subTest(code=code):
                self.page.evaluate("""() => {
                  snapshot = structuredClone(original); throwSnapshot = false;
                  timeInput.value = '10'; distanceInput.value = '1';
                  selectionCalls = []; selectionMode = 'pending';
                }""")
                self.run_workflow()
                self.page.locator("#synthetic-series-results button").first.click()
                self.page.evaluate(code)
                self.page.evaluate("selectionCalls[0].resolve(true)")
                self.page.wait_for_function(
                    "statusElement.textContent !== 'Opening incident details...'"
                )
                self.assertNotEqual(self.status(), "Incident details opened.")
                self.assertIsNone(self.report())
                self.assertEqual(self.page.locator("#synthetic-series-results button").count(), 0)
                self.assertFalse(self.page.evaluate("selectionCalls[0].isCurrent()"))

    def test_selection_stale_before_click_and_old_buttons_do_not_cancel_new_attempts(self):
        self.run_workflow()
        self.page.evaluate("""() => {
          window.oldButton = results.querySelector('button');
          snapshot.revision++;
          oldButton.click();
        }""")
        self.assertEqual(self.page.evaluate("selectionCalls.length"), 0)
        self.assertIsNone(self.report())
        self.run_workflow()
        self.page.evaluate("""() => {
          selectionMode = 'pending';
          results.querySelector('button').click();
          oldButton.click();
        }""")
        self.assertEqual(self.page.evaluate("selectionCalls.length"), 1)
        self.assertTrue(self.page.evaluate("selectionCalls[0].isCurrent()"))
        self.page.evaluate("selectionCalls[0].resolve(true)")
        self.page.wait_for_function("statusElement.textContent === 'Incident details opened.'")

    def test_selection_removed_controls_block_pending_callbacks(self):
        self.run_workflow()
        self.page.evaluate("""() => {
          selectionMode = 'pending';
          results.querySelector('button').click();
          distanceInput.remove();
        }""")
        self.assertFalse(self.page.evaluate("selectionCalls[0].isCurrent()"))
        self.page.evaluate("selectionCalls[0].resolve(true)")
        self.assertIn("discarded", self.status())
        self.assertIsNone(self.report())
        self.assertEqual(self.page.locator("#synthetic-series-results button").count(), 0)

    def test_selection_removed_button_is_not_actionable(self):
        self.run_workflow()
        self.page.evaluate("""() => {
          window.oldButton = results.querySelector('button');
          oldButton.remove();
          oldButton.click();
        }""")
        self.assertEqual(self.page.evaluate("selectionCalls.length"), 0)
        self.assertIn("were not opened", self.status())
        self.assertIsNone(self.report())

    def test_selection_detached_results_container_does_not_open_incident(self):
        self.run_workflow()
        self.page.evaluate("""() => {
          window.oldButton = results.querySelector('button');
          results.replaceWith(document.createElement('div'));
          oldButton.click();
        }""")
        self.assertEqual(self.page.evaluate("selectionCalls.length"), 0)
        self.assertIn("discarded", self.status())
        self.assertIsNone(self.report())

    def test_selection_errors_false_returns_and_snapshot_errors_are_safe(self):
        self.run_workflow()
        for mode in ["throw", "reject", "false"]:
            with self.subTest(mode=mode):
                self.page.evaluate("""mode => {
                  selectionMode = mode;
                  selectionError = 'Cannot open https://example.invalid/path?token=secret token=secret';
                }""", mode)
                self.page.locator("#synthetic-series-results button").first.click()
                self.page.wait_for_function(
                    "statusElement.textContent !== 'Opening incident details...'"
                )
                self.assertRegex(self.status(), r"could not be opened|were not opened")
                self.assertNotIn("secret", self.status())
                self.assertNotIn("https://", self.status())
                self.assertIsNotNone(self.report())
        self.page.evaluate("""() => {
          throwSnapshot = true;
          results.querySelector('button').click();
        }""")
        self.assertIn("Could not verify incident selection", self.status())
        self.assertIn("Snapshot unavailable", self.status())
        self.assertEqual(self.page.evaluate("selectionCalls.length"), 3)

    def test_selection_labels_are_text_safe_and_reports_remain_plain_text(self):
        self.page.evaluate("""() => {
          snapshot.records[0].incident_id = '<img src=x onerror="window.injected=true">';
          snapshot.records[1].incident_id = '<script>window.injected=true</script>';
        }""")
        self.run_workflow()
        buttons = self.page.locator("#synthetic-series-results button")
        self.assertEqual(buttons.nth(0).inner_text(),
                         '<img src=x onerror="window.injected=true">')
        self.assertEqual(buttons.nth(1).get_attribute("aria-label"),
                         "View incident <script>window.injected=true</script>")
        self.assertEqual(self.page.locator("#synthetic-series-results img, "
                                           "#synthetic-series-results script").count(), 0)
        buttons.nth(0).click()
        self.page.wait_for_function("statusElement.textContent === 'Incident details opened.'")
        self.assertEqual(self.page.evaluate("selectionCalls[0].objectId"), 1)
        self.assertIsNone(self.page.evaluate("window.injected"))
        report = self.report()
        self.assertIn("<img", report["content"]["rows"][0][4])
        self.assertNotIn("<button", report["content"]["rows"][0][4])

    def test_calculator_output_cap_rejects_dense_large_result_without_partial_ui(self):
        self.run_workflow()
        self.assertIsNotNone(self.report())
        self.page.evaluate("""() => {
          snapshot.records = makeRecords(250);
          snapshot.records.forEach((record, index) => {
            record.incident_id = `SYN-${index}-` + 'x'.repeat(110);
          });
          timeInput.value = '31536000'; distanceInput.value = '100000';
        }""")
        self.run_workflow()
        self.assertIn("output exceeds the character limit; no partial result", self.status())
        self.assertIsNone(self.report())
        self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)
        self.assertEqual(self.page.evaluate("projectedPoints.length"), 253)


if __name__ == "__main__":
    unittest.main()
