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


class LocalSyntheticGridWorkflowTests(unittest.TestCase):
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
        self.page.route(
            "**/*",
            lambda route: route.continue_()
            if route.request.url.startswith(
                f"http://127.0.0.1:{self.server.server_port}/"
            )
            else route.abort(),
        )
        self.page.goto(
            f"http://127.0.0.1:{self.server.server_port}/tests/test_local_synthetic_grid_workflow.py"
        )
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<input id="size" value="10">
            <button id="run" disabled>Run</button><p id="status"></p><div id="results"></div>`;
          window.snapshot = {
            source: "synthetic", sourceLabel: "Caller fixture", status: "ready",
            incomplete: false, revision: 1, records: []
          };
          window.projectionCalls = 0;
          window.projectionLoadsComplete = 0;
          const loadProjection = async () => {
            window.projectionCalls++;
            if (window.projectionError) throw new Error(window.projectionError);
            if (window.projectionGate) await window.projectionGate;
            window.projectionLoadsComplete++;
            class Point {
              constructor({longitude, latitude}) {
                this.longitude = longitude;
                this.latitude = latitude;
              }
            }
            class SpatialReference {
              constructor({wkid}) { this.wkid = wkid; }
            }
            return {
              Point, SpatialReference,
              projectOperator: {
                isLoaded: () => true,
                execute: (point, target) => ({
                  type: 'point', spatialReference: target,
                  x: Math.round((point.longitude + 90) * 1000),
                  y: Math.round(point.latitude * 1000)
                })
              }
            };
          };
          const {initializeLocalSyntheticGridWorkflow} =
            await import('/local-synthetic-grid-workflow.js');
          window.workflow = initializeLocalSyntheticGridWorkflow({
            getSnapshot: () => ({
              ...window.snapshot,
              records: window.snapshot.records.map(record => ({...record}))
            }),
            loadProjection,
            sizeInput: document.querySelector('#size'),
            runButton: document.querySelector('#run'),
            status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")

    def tearDown(self):
        self.page.close()

    def run_and_wait(self):
        self.page.locator("#run").click()
        self.page.wait_for_function(
            """() => document.querySelector('#status').textContent.includes(
              'completed') || document.querySelector('#status').textContent.includes('failed:')"""
        )

    def test_initialization_enables_initially_disabled_run_button(self):
        self.assertFalse(self.page.locator("#run").is_disabled())
        self.assertIsNone(self.page.locator("#results").get_attribute("tabindex"))
        self.run_and_wait()
        self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))

    def test_cached_markup_missing_any_control_returns_null_report(self):
        outcomes = self.page.evaluate("""async () => {
          const {initializeLocalSyntheticGridWorkflow} =
            await import('/local-synthetic-grid-workflow.js');
          return ['sizeInput', 'runButton', 'status', 'results'].map(missing => {
            const controls = {
              sizeInput: document.createElement('input'),
              runButton: document.createElement('button'),
              status: document.createElement('p'),
              results: document.createElement('div')
            };
            const button = controls.runButton;
            const status = controls.status;
            let snapshotCalls = 0;
            controls[missing] = null;
            const workflow = initializeLocalSyntheticGridWorkflow({
              ...controls,
              getSnapshot: () => { snapshotCalls++; throw new Error('Must not read data'); },
              loadProjection: () => { throw new Error('Must not load projection'); }
            });
            document.dispatchEvent(new CustomEvent('working-set-changed'));
            button.click();
            return {
              report: workflow.getReport(), snapshotCalls,
              disabled: controls.runButton ? button.disabled : true,
              explained: missing === 'status' || status.textContent.includes('required controls are missing')
            };
          });
        }""")
        for outcome in outcomes:
            self.assertEqual(outcome, {
                "report": None, "snapshotCalls": 0, "disabled": True, "explained": True
            })

    def test_empty_singleton_and_multiple_applied_records(self):
        self.run_and_wait()
        self.assertEqual(self.page.locator("#results").get_attribute("role"), "region")
        self.assertEqual(self.page.locator("#results").get_attribute("tabindex"), "0")
        self.assertIn("Scroll horizontally to view all grid columns.",
                      self.page.locator("#results").inner_text())
        empty = self.page.evaluate("window.workflow.getReport()")
        self.assertEqual(empty["source"], "synthetic")
        self.assertEqual(empty["field"], "grid")
        self.assertTrue(empty["createdAt"])
        self.assertEqual(empty["content"]["rows"], [])
        self.assertEqual(self.page.locator("#results table tbody tr").count(), 0)
        self.assertIn("0 applied records projected; 0 cells", self.page.locator("#results").inner_text())

        self.page.evaluate("window.snapshot.records = [{longitude: -89.996, latitude: 0.005}]")
        self.run_and_wait()
        singleton = self.page.evaluate("window.workflow.getReport()")
        self.assertEqual(len(singleton["content"]["rows"]), 1)
        self.assertEqual(singleton["content"]["rows"][0][2], "1")

        self.page.evaluate("""window.snapshot.records = [
          {longitude: -90, latitude: 0},
          {longitude: -89.998, latitude: 0.003},
          {longitude: -89.99, latitude: 0},
          {longitude: -89.989, latitude: 0.002}
        ]""")
        self.run_and_wait()
        multiple = self.page.evaluate("window.workflow.getReport()")
        self.assertEqual(len(multiple["content"]["rows"]), 2)
        self.assertEqual([row[2] for row in multiple["content"]["rows"]], ["2", "2"])
        self.assertIn("4 applied records projected; 2 cells", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.evaluate("window.projectionCalls"), 2)

    def test_invalid_size_source_incomplete_and_record_limit_fail_explicitly(self):
        for value in ("", "9", "10001", "10m", "NaN", "-10"):
            with self.subTest(value=value):
                self.page.locator("#size").fill(value)
                self.run_and_wait()
                self.assertIn("failed:", self.page.locator("#status").inner_text())
                self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
                self.assertEqual(self.page.locator("#results table").count(), 0)
                self.assertIsNone(self.page.locator("#results").get_attribute("tabindex"))
                self.page.locator("#size").fill("10")

        self.page.evaluate("window.snapshot.source = 'portal'")
        self.run_and_wait()
        self.assertIn("portal sources are not accepted", self.page.locator("#status").inner_text())
        self.page.evaluate("window.snapshot.source = 'synthetic'; window.snapshot.incomplete = true")
        self.run_and_wait()
        self.assertIn("No complete applied working set", self.page.locator("#status").inner_text())
        self.page.evaluate("""window.snapshot.incomplete = false;
          window.snapshot.records = Array(10001).fill({x: 0, y: 0})""")
        self.run_and_wait()
        self.assertIn("10,000-record projection limit", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))

    def test_cell_size_decimal_scientific_forms_and_range_boundaries(self):
        for value in ("10", "1e1", "10.0001", ".1e3", "1e2", "+100",
                      "1.E2", "9999.9999", "10000", "1e+4"):
            with self.subTest(valid=value):
                self.page.locator("#size").fill(value)
                self.run_and_wait()
                self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))
                self.assertIn("completed", self.page.locator("#status").inner_text())
        for value in (" ", "9.9999", "9.9999e0", "10000.0001", "1.00001e4",
                      "0", "-1e2", "1e309", "Infinity", "0x64", "1e", "1,000"):
            with self.subTest(invalid=value):
                self.page.locator("#size").fill(value)
                self.run_and_wait()
                self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
                self.assertIn("failed:", self.page.locator("#status").inner_text())
                self.assertEqual(self.page.locator("#results table").count(), 0)

    def test_projection_loader_failure_is_explicit_redacted_and_bounded(self):
        self.page.evaluate(
            "window.snapshot.records = [{longitude: -89.999, latitude: 0.002}]"
        )
        self.run_and_wait()
        self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.evaluate("""() => {
          window.projectionError = 'Projection module unavailable: ' +
            'https://fixture.invalid/module?token=url-secret ' +
            'token=token-secret access_token:access-secret code=code-secret ' +
            'Diagnostic context. ' + 'x'.repeat(1000);
        }""")
        self.run_and_wait()
        message = self.page.locator("#status").inner_text()
        self.assertIn("Local synthetic grid failed: Projection module unavailable:", message)
        self.assertIn("[URL omitted]", message)
        self.assertIn("token=[redacted]", message)
        self.assertIn("access_token:[redacted]", message)
        self.assertIn("code=[redacted]", message)
        self.assertIn("Diagnostic context.", message)
        for secret in ("fixture.invalid", "url-secret", "token-secret",
                       "access-secret", "code-secret"):
            self.assertNotIn(secret, message)
        self.assertLessEqual(len(message), len("Local synthetic grid failed: ") + 500)
        self.assertEqual(self.page.locator("#results table").count(), 0)
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))

    def test_display_is_capped_and_reports_cutoff_ties_and_omissions(self):
        self.page.evaluate("""window.snapshot.records = Array.from({length: 10000}, (_, index) => ({
        longitude: -90 + (index % 100) * 0.01,
        latitude: Math.floor(index / 100) * 0.01
        }))""")
        self.run_and_wait()
        report = self.page.evaluate("window.workflow.getReport()")
        self.assertEqual(len(report["content"]["rows"]), 200)
        self.assertEqual(self.page.locator("#results table tbody tr").count(), 200)
        self.assertIn("200 shown of 10000; 9800 omitted", report["content"]["caption"])
        cutoff_note = next(note for note in report["content"]["notes"] if "cutoff count" in note)
        self.assertIn("10000 cells tie at the cutoff count of 1; 200 are shown and 9800 are omitted",
                      cutoff_note)
        self.assertIn(cutoff_note, self.page.locator("#results").inner_text())

    def test_input_scope_and_report_changes_invalidate_results(self):
        self.page.evaluate("window.snapshot.records = [{longitude: -89.999, latitude: 0.002}]")
        self.run_and_wait()
        self.page.locator("#size").fill("20")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results table").count(), 0)

        self.run_and_wait()
        self.page.evaluate("""() => {
          window.snapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
        }""")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results table").count(), 0)

        self.run_and_wait()
        self.page.evaluate("window.snapshot.revision++")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results table").count(), 0)

    def test_stale_projection_is_discarded_after_input_or_scope_change(self):
        for change in ("input", "scope"):
            with self.subTest(change=change):
                self.page.evaluate(
                    "window.snapshot.records = [{longitude: -89.999, latitude: 0.002}]"
                )
                self.page.evaluate("""() => {
                  window.projectionGate = new Promise(resolve => { window.resolveProjection = resolve; });
                }""")
                calls_before = self.page.evaluate("window.projectionCalls")
                completed_before = self.page.evaluate("window.projectionLoadsComplete")
                self.page.locator("#run").click()
                # The gate is awaited by the loader, so delay it before projection completes.
                self.page.wait_for_function(
                    "(callsBefore) => window.projectionCalls > callsBefore", arg=calls_before
                )
                if change == "input":
                    self.page.locator("#size").fill("20")
                else:
                    self.page.evaluate("window.snapshot.revision++")
                self.page.evaluate("""() => {
                  window.resolveProjection();
                  delete window.projectionGate;
                  delete window.resolveProjection;
                }""")
                self.page.wait_for_function(
                    "(completedBefore) => window.projectionLoadsComplete > completedBefore",
                    arg=completed_before,
                )
                if change == "scope":
                    self.page.wait_for_function(
                        "() => document.querySelector('#status').textContent.includes('snapshot changed during projection')"
                    )
                self.assertEqual(self.page.locator("#results table").count(), 0)
                self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
                if change == "scope":
                    self.assertIn("snapshot changed during projection",
                                  self.page.locator("#status").inner_text())
                self.page.locator("#size").fill("10")

    def test_content_is_rendered_as_text_without_injection(self):
        self.page.evaluate("""() => {
          window.snapshot.sourceLabel = '<img src=x onerror=window.injected=true>';
          window.snapshot.records = [{longitude: -90, latitude: 0}];
        }""")
        self.run_and_wait()
        self.assertEqual(self.page.locator("#results img").count(), 0)
        self.assertIn("<img src=x", self.page.locator("#results").inner_text())
        self.assertFalse(self.page.evaluate("window.injected === true"))


if __name__ == "__main__":
    unittest.main()
