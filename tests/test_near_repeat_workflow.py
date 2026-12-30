import functools
import http.server
import json
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright

from notebooks.near_repeat import near_repeat_analysis


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class NearRepeatWorkflowTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_near_repeat_workflow.py")

    def tearDown(self):
        self.page.close()

    def install_workflow(self, configured=True):
        records = [
            {"longitude": -87.0, "latitude": 41.0, "incident_date": "2024-01-01T00:00:00.000Z"},
            {"longitude": -86.999, "latitude": 41.0, "incident_date": "2024-01-02T00:00:00.000Z"},
            {"longitude": -86.998, "latitude": 41.0, "incident_date": "2024-01-03T00:00:00.000Z"},
        ]
        projected = [{"x": (r["longitude"] + 90) * 1000, "y": r["latitude"] * 1000,
                      "timestamp": r["incident_date"]} for r in records]
        result = near_repeat_analysis(json.dumps(projected), "[0,1.5,3]", "[0,86400,259200]",
                                      "meters", 5, 2026)
        self.page.evaluate("""async ({records, result, configured}) => {
          document.body.innerHTML = `
            <button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="distance" value="[0,1.5,3]"><input id="time" value="[0,86400,259200]">
            <input id="permutations" value="5"><input id="seed" value="2026">
            <p id="status"></p><div id="results"></div>`;
          const {initializeNearRepeatWorkflow} = await import('/near-repeat-workflow.js');
          window.snapshot = {revision: 1, status: 'ready', source: 'synthetic',
            sourceLabel: 'Synthetic', records};
          window.submissions = [];
          window.nearRepeatOutput = result;
          window.holdProjection = false;
          window.holdJob = false;
          class Point { constructor(values) { Object.assign(this, values); } }
          class SpatialReference { constructor(values) { Object.assign(this, values); } }
          const operator = {isLoaded: () => true, async load() {},
            execute(point, target) {
              return {type: 'point', spatialReference: target,
                x: (point.longitude + 90) * 1000, y: point.latitude * 1000};
            }};
          initializeNearRepeatWorkflow({
            getSnapshot: () => window.snapshot, isSignedIn: () => true,
            loadProjection: async () => {
              if (window.holdProjection) await new Promise(resolve => {window.releaseProjection = resolve;});
              return {Point, SpatialReference, projectOperator: operator};
            },
            loadGeoprocessor: async () => ({submitJob: async (url, parameters) => {
              window.submissions.push({url, parameters});
              return {jobStatus: 'job-succeeded',
                async waitForJobCompletion() {
                  if (window.holdJob) await new Promise(resolve => {window.releaseJob = resolve;});
                  return this;
                },
                async fetchResultData() { return {value: JSON.stringify(window.nearRepeatOutput)}; },
                async cancelJob() { window.cancelled = true; }};
            }}),
            toolUrl: configured ? 'https://tools.example.test/task' : '',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            distanceInput: document.querySelector('#distance'), timeInput: document.querySelector('#time'),
            permutationsInput: document.querySelector('#permutations'), seedInput: document.querySelector('#seed'),
            status: document.querySelector('#status'), results: document.querySelector('#results')
          });
        }""", {"records": records, "result": result, "configured": configured})

    def test_unpublished_tool_is_disabled(self):
        self.install_workflow(configured=False)
        self.assertTrue(self.page.locator("#run").is_disabled())
        self.assertIn("published and configured", self.page.locator("#status").inner_text())

    def test_success_and_parameter_invalidation(self):
        self.install_workflow()
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        submission = self.page.evaluate("window.submissions[0]")
        self.assertEqual(submission["parameters"]["distance_unit"], "meters")
        self.assertEqual(len(json.loads(submission["parameters"]["records_json"])), 3)
        self.assertEqual(self.page.locator("#results tbody tr").count(), 4)
        self.assertIn("permutation draws are not independently rerun", self.page.locator("#results").inner_text())
        self.page.locator("#seed").fill("7")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_changed_parameters_before_submission_and_during_job_are_discarded(self):
        self.install_workflow()
        self.page.evaluate("window.holdProjection = true")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseProjection === 'function'")
        self.page.locator("#seed").fill("7")
        self.page.evaluate("window.releaseProjection()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('before the job was submitted')")
        self.assertEqual(self.page.evaluate("window.submissions.length"), 0)

        self.page.evaluate("window.holdProjection = false; window.holdJob = true")
        self.page.locator("#seed").fill("2026")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseJob === 'function'")
        self.page.locator("#seed").fill("8")
        self.page.evaluate("window.releaseJob()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('discarded')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_cancellation_does_not_render_a_successful_job(self):
        self.install_workflow()
        self.page.evaluate("window.holdJob = true")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseJob === 'function'")
        self.page.locator("#cancel").click()
        self.page.wait_for_function("window.cancelled")
        self.page.evaluate("window.releaseJob()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('no result was used')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_inconsistent_tool_result_is_not_displayed(self):
        self.install_workflow()
        self.page.evaluate("window.nearRepeatOutput.cells[0].observed_pairs++")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('failed')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_portal_records_are_rejected_before_projection_or_submission(self):
        self.install_workflow()
        self.page.evaluate("window.snapshot.source = 'portal'; window.holdProjection = true")
        self.page.locator("#run").click()
        self.assertIn("only the built-in synthetic dataset", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.submissions.length"), 0)
        self.assertIsNone(self.page.evaluate("window.releaseProjection"))

    def test_projection_rejects_bad_input_without_sampling(self):
        result = self.page.evaluate("""async () => {
          const {projectNearRepeatRecords} = await import('/near-repeat-workflow.js');
          const valid = {longitude: -87, latitude: 41, incident_date: '2024-01-01T00:00:00.000Z'};
          let loaded = 0;
          const projection = async () => { loaded++; throw new Error('must not load'); };
          const cases = [
            [valid], Array.from({length: 251}, () => valid),
            [valid, {...valid, longitude: -84}], [valid, {...valid, latitude: 84.01}],
            [valid, {...valid, incident_date: '2024-02-30T00:00:00.000Z'}],
            [valid, {...valid, incident_date: null}]
          ];
          const errors = [];
          for (const records of cases) {
            try { await projectNearRepeatRecords(records, projection); }
            catch (error) { errors.push(error.message); }
          }
          return {errors, loaded};
        }""")
        self.assertEqual(len(result["errors"]), 6)
        self.assertEqual(result["loaded"], 0)

    def test_arcgis_projects_chicago_wgs84_to_utm_16n(self):
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html")
        self.page.wait_for_function("!!window.$arcgis", timeout=30000)
        result = self.page.evaluate("""async () => {
          const {projectNearRepeatRecords} = await import('/near-repeat-workflow.js');
          const [Point, SpatialReference, projectOperator] = await window.$arcgis.import([
            '@arcgis/core/geometry/Point.js', '@arcgis/core/geometry/SpatialReference.js',
            '@arcgis/core/geometry/operators/projectOperator.js']);
          return projectNearRepeatRecords([
            {longitude: -87, latitude: 0, incident_date: '2024-01-01T00:00:00.000Z'},
            {longitude: -87.6501, latitude: 41.85, incident_date: '2024-01-01T00:00:00.000Z'}
          ], async () => ({Point, SpatialReference, projectOperator}));
        }""")
        self.assertAlmostEqual(result[0]["x"], 500000, delta=0.01)
        self.assertAlmostEqual(result[0]["y"], 0, delta=0.01)
        # Published Chicago coordinates are rounded: https://measuringmasters.com/en/tools/world-cities/us/chicago/
        self.assertAlmostEqual(result[1]["x"], 446038, delta=10)
        self.assertAlmostEqual(result[1]["y"], 4633330, delta=10)


if __name__ == "__main__":
    unittest.main()
