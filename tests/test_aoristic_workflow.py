import functools
import http.server
import json
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright

from notebooks.aoristic_profile import aoristic_profile


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class AoristicWorkflowTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_aoristic_workflow.py")

    def tearDown(self):
        self.page.close()

    def install_workflow(self, configured=True):
        records = [
            {"OBJECTID": 1, "incident_date": "2024-01-01T00:00:00.000Z"},
            {"OBJECTID": 2, "incident_date": "2024-01-01T00:30:00.000Z"},
            {"OBJECTID": 3, "incident_date": "2024-01-01T01:00:00.000Z"},
        ]
        intervals = [
            {"start": records[0]["incident_date"], "end": "2024-01-01T00:30:00.000Z"},
            {"start": records[1]["incident_date"], "end": "2024-01-01T01:30:00.000Z"},
            {"start": records[2]["incident_date"], "end": "2024-01-01T02:30:00.000Z"},
        ]
        result = aoristic_profile(json.dumps(intervals))
        self.page.evaluate("""async ({records, result, configured}) => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><div id="results"></div>`;
          const {initializeAoristicWorkflow} = await import('/aoristic-workflow.js');
          window.snapshot = {revision: 1, status: 'ready', source: 'synthetic', sourceLabel: 'Synthetic', records};
          window.signedIn = true;
          window.submissions = [];
          window.output = result;
          window.holdLoad = false;
          window.holdJob = false;
          initializeAoristicWorkflow({
            getSnapshot: () => window.snapshot, isSignedIn: () => window.signedIn,
            loadGeoprocessor: async () => {
              if (window.holdLoad) await new Promise(resolve => {window.releaseLoad = resolve;});
              return {submitJob: async (url, parameters) => {
                window.submissions.push({url, parameters});
                return {jobStatus: 'job-succeeded',
                  async waitForJobCompletion() {
                    if (window.holdJob) await new Promise(resolve => {window.releaseJob = resolve;});
                    return this;
                  },
                  async fetchResultData() { return {value: JSON.stringify(window.output)}; },
                  async cancelJob() { window.cancelled = true; }};
              }};
            },
            toolUrl: configured ? 'https://tools.example.test/task' : '',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            offsetInput: document.querySelector('#offset'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""", {"records": records, "result": result, "configured": configured})

    def test_unpublished_tool_is_disabled(self):
        self.install_workflow(configured=False)
        self.assertTrue(self.page.locator("#run").is_disabled())
        self.assertIn("published and configured", self.page.locator("#status").inner_text())

    def test_success_renders_reconciled_synthetic_windows_and_clears_on_edit(self):
        self.install_workflow()
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        params = self.page.evaluate("window.submissions[0].parameters")
        self.assertEqual(len(json.loads(params["intervals_json"])), 3)
        self.assertEqual(params["timezone_offset_minutes"], 0)
        self.assertEqual(self.page.locator("#results tbody tr").count(), 7)
        self.assertEqual(self.page.locator("#results tbody tr").first.locator("td").count(), 24)
        text = self.page.locator("#results").inner_text()
        self.assertIn("invented windows are not real incident intervals", text)
        self.assertIn("unrounded weights were checked", text)
        self.page.locator("#offset").fill("60")
        self.assertEqual(self.page.locator("#results table").count(), 0)

    def test_portal_and_unsigned_inputs_never_reach_the_service(self):
        self.install_workflow()
        self.page.evaluate("window.snapshot.source = 'portal'")
        self.page.locator("#run").click()
        self.assertIn("portal records are not sent", self.page.locator("#status").inner_text())
        self.page.evaluate("window.snapshot.source = 'synthetic'; window.signedIn = false")
        self.page.locator("#run").click()
        self.assertIn("Sign in", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.submissions.length"), 0)

    def test_stale_and_cancelled_jobs_never_render(self):
        self.install_workflow()
        self.page.evaluate("window.holdLoad = true")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseLoad === 'function'")
        self.page.locator("#offset").fill("60")
        self.page.evaluate("window.releaseLoad()")
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertIn("before the job was submitted", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.submissions.length"), 0)

        self.page.evaluate("window.holdLoad = false; window.holdJob = true")
        self.page.locator("#offset").fill("0")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseJob === 'function'")
        self.page.locator("#cancel").click()
        self.page.wait_for_function("window.cancelled")
        self.page.evaluate("window.releaseJob()")
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertIn("no result was used", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results table").count(), 0)

    def test_working_set_change_discards_inflight_result(self):
        self.install_workflow()
        self.page.evaluate("window.holdJob = true")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseJob === 'function'")
        self.page.evaluate("""() => {
          window.snapshot.revision++;
          document.dispatchEvent(new Event('working-set-changed'));
          window.releaseJob();
        }""")
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertIn("discarded", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results table").count(), 0)

    def test_inconsistent_output_is_not_displayed(self):
        self.install_workflow()
        self.page.evaluate("window.output.weights[0].weight += 0.1")
        self.page.locator("#run").click()
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertIn("do not match", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results table").count(), 0)


if __name__ == "__main__":
    unittest.main()
