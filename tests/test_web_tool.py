import functools
import http.server
import json
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class WebToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT))
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True, executable_path=str(CHROME) if CHROME.is_file() else None
        )
        cls.page = cls.browser.new_page()

    def setUp(self):
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_web_tool.py")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def run_js(self, body):
        return self.page.evaluate(
            """async body => {
                const api = await import('/web-tool.js');
                return await new Function('api', `return (async () => { ${body} })()`)(api);
            }""",
            body,
        )

    def test_submit_status_and_outputs(self):
        result = self.run_js("""
            const events = [];
            const job = {
              jobId: 'job-1',
              async waitForJobCompletion(options) {
                options.statusCallback({jobStatus: 'job-executing'});
                return this;
              },
              jobStatus: 'job-succeeded',
              async fetchResultData(name) { return {value: name === 'count' ? 0 : 'ok'}; }
            };
            const result = await api.runWebTool({
              geoprocessor: {async submitJob(url, parameters) {
                events.push([url, parameters]);
                return job;
              }},
              url: 'https://tools.example.test/task/',
              trustedOrigins: ['https://tools.example.test'],
              parameters: {input: 'sample'},
              outputNames: ['count', 'description'],
              onSubmitted: submitted => events.push(submitted.jobId),
              onStatus: info => events.push(info.jobStatus)
            });
            return {result, events};
        """)
        self.assertEqual(result["result"], {
            "jobId": "job-1", "outputs": {"count": 0, "description": "ok"}
        })
        self.assertEqual(result["events"], [
            ["https://tools.example.test/task", {"input": "sample"}],
            "job-1", "job-executing"
        ])

    def test_rejects_failed_job_and_missing_output(self):
        result = self.run_js("""
            const outcomes = [];
            for (const status of ['job-failed', 'job-cancelled', 'job-succeeded']) {
              try {
                await api.runWebTool({
                  geoprocessor: {async submitJob() { return {
                    jobStatus: status,
                    async waitForJobCompletion() { return this; },
                    async fetchResultData() { return {value: null}; }
                  }; }},
                  url: 'https://tools.example.test/task',
                  trustedOrigins: ['https://tools.example.test'],
                  parameters: {}, outputNames: ['result']
                });
              } catch (error) { outcomes.push(error.message); }
            }
            return outcomes;
        """)
        self.assertIn("job-failed", result[0])
        self.assertIn("job-cancelled", result[1])
        self.assertIn("required output", result[2])

    def test_rejects_untrusted_or_credential_bearing_urls(self):
        result = self.run_js("""
            const values = ['http://tools.example.test/task',
              'https://user:pass@tools.example.test/task',
              'https://tools.example.test/task?token=secret',
              'https://other.example.test/task', 'not a url'];
            return values.map(value => {
              try { api.validateWebToolUrl(value, ['https://tools.example.test']); return false; }
              catch { return true; }
            });
        """)
        self.assertEqual(result, [True] * 5)

    def test_rejects_invalid_output_names_before_submission(self):
        result = self.run_js("""
            let submitted = false;
            try {
              await api.runWebTool({
                geoprocessor: {submitJob() { submitted = true; }},
                url: 'https://tools.example.test/task',
                trustedOrigins: ['https://tools.example.test'],
                parameters: {}, outputNames: ['same', 'same']
              });
            } catch (error) { return {submitted, message: error.message}; }
        """)
        self.assertFalse(result["submitted"])
        self.assertIn("output names", result["message"])

    def test_temporal_inputs_keep_missing_and_invalid_records(self):
        result = self.page.evaluate("""async () => {
          const api = await import('/temporal-profile.js');
          const records = [{date: 1704067200000}, {date: null}, {date: 'bad'}];
          return api.temporalParameters(records, record => record.date, -60);
        }""")
        self.assertEqual(result["timezone_offset_minutes"], -60)
        self.assertEqual(json.loads(result["incidents_json"]), [
            {"timestamp": "2024-01-01T00:00:00.000Z"},
            {"timestamp": None},
            {"timestamp": "bad"},
        ])

    def test_temporal_result_rejects_incomplete_or_inconsistent_grids(self):
        result = self.page.evaluate("""async () => {
          const api = await import('/temporal-profile.js');
          const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
          const counts = days.flatMap((weekday, weekday_index) =>
            Array.from({length: 24}, (_, hour) => ({weekday, weekday_index, hour, count: 0})));
          counts[0].count = 1;
          const profile = {timezone_offset_minutes: 0, counts, daily_counts: [{date: '2024-01-01', count: 1}], summary: {
            total_records: 2, valid_records: 1, missing_timestamps: 1, invalid_records: 0
          }};
          const valid = api.parseTemporalProfile(JSON.stringify(profile), 2, 0).counts.length;
          const errors = [];
          for (const mutate of [
            p => p.counts.pop(),
            p => {p.counts[0].count = 3;},
            p => {p.counts[0].weekday = 'Sunday';},
            p => {p.timezone_offset_minutes = 60;},
            p => {p.daily_counts[0].date = '2024-02-30';},
            p => {p.daily_counts[0].count = 2;},
            p => {p.daily_counts.push({...p.daily_counts[0]});},
            p => {delete p.daily_counts;}
          ]) {
            const copy = JSON.parse(JSON.stringify(profile));
            mutate(copy);
            try { api.parseTemporalProfile(JSON.stringify(copy), 2, 0); }
            catch (error) { errors.push(error.message); }
          }
          return {valid, errors};
        }""")
        self.assertEqual(result["valid"], 168)
        self.assertEqual(len(result["errors"]), 8)

    def test_temporal_result_accepts_empty_daily_timeline(self):
        result = self.page.evaluate("""async () => {
          const api = await import('/temporal-profile.js');
          const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
          const counts = days.flatMap((weekday, weekday_index) =>
            Array.from({length: 24}, (_, hour) => ({weekday, weekday_index, hour, count: 0})));
          return api.parseTemporalProfile(JSON.stringify({timezone_offset_minutes: 0, counts,
            daily_counts: [], summary: {total_records: 0, valid_records: 0,
              missing_timestamps: 0, invalid_records: 0}}), 0, 0).daily_counts;
        }""")
        self.assertEqual(result, [])

    def test_temporal_workflow_runs_and_discards_stale_results(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `
            <button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
          const counts = days.flatMap((weekday, weekday_index) =>
            Array.from({length: 24}, (_, hour) => ({weekday, weekday_index, hour, count: 0})));
          counts[0].count = 1;
          const profile = {timezone_offset_minutes: 0, counts, daily_counts: [{date: '2024-01-01', count: 1}], summary: {
            total_records: 1, valid_records: 1, missing_timestamps: 0, invalid_records: 0
          }};
          window.testSnapshot = {revision: 1, status: 'ready', source: 'synthetic', sourceLabel: 'synthetic', records: [
            {incident_date: '2024-01-01T00:00:00Z'}
          ]};
          window.jobReady = false;
          window.holdJob = false;
          const job = {
            jobId: 'test', jobStatus: 'job-succeeded',
            async waitForJobCompletion() {
              window.jobReady = true;
              if (window.holdJob) await new Promise(resolve => {window.releaseJob = resolve;});
              return this;
            },
            async fetchResultData() { return {value: JSON.stringify(profile)}; }
          };
          initializeTemporalWorkflow({
            getSnapshot: () => window.testSnapshot,
            isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => job}),
            toolUrl: 'https://tools.example.test/task',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            offsetInput: document.querySelector('#offset'), status: document.querySelector('#status'),
            summary: document.querySelector('#summary'), grid: document.querySelector('#grid'),
            timeline: document.querySelector('#timeline')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 168)
        self.assertIn("2024-01-01", self.page.locator("#timeline").inner_text())
        self.assertIn("1 valid", self.page.locator("#summary").inner_text())

        self.page.evaluate("window.holdJob = true; window.jobReady = false;")
        self.page.locator("#run").click()
        self.page.wait_for_function("window.jobReady")
        self.page.evaluate("""() => {
          window.testSnapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
          window.releaseJob();
        }""")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('discarded')")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.assertEqual(self.page.locator("#timeline tbody tr").count(), 0)

    def test_temporal_workflow_refuses_an_unready_snapshot(self):
        result = self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          let submissions = 0;
          initializeTemporalWorkflow({
            getSnapshot: () => ({status: 'loading', source: 'synthetic', revision: 1, records: []}),
            isSignedIn: () => true,
            loadGeoprocessor: async () => { submissions++; },
            toolUrl: 'https://tools.example.test/task',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            offsetInput: document.querySelector('#offset'), status: document.querySelector('#status'),
            summary: document.querySelector('#summary'), grid: document.querySelector('#grid'),
            timeline: document.querySelector('#timeline')
          });
          document.querySelector('#run').click();
          return {submissions, status: document.querySelector('#status').textContent};
        }""")
        self.assertEqual(result["submissions"], 0)
        self.assertIn("No complete applied working set", result["status"])

    def test_temporal_workflow_disables_untrusted_configuration(self):
        result = self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          initializeTemporalWorkflow({
            getSnapshot: () => null, isSignedIn: () => true,
            loadGeoprocessor: async () => null,
            toolUrl: 'https://other.example.test/task',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            offsetInput: document.querySelector('#offset'), status: document.querySelector('#status'),
            summary: document.querySelector('#summary'), grid: document.querySelector('#grid'),
            timeline: document.querySelector('#timeline')
          });
          return {disabled: document.querySelector('#run').disabled,
            status: document.querySelector('#status').textContent};
        }""")
        self.assertTrue(result["disabled"])
        self.assertIn("not in the configured trusted origins", result["status"])

    def test_temporal_workflow_does_not_submit_after_working_set_changes(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `
            <button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          window.testSnapshot = {revision: 1, status: 'ready', source: 'synthetic', sourceLabel: 'synthetic', records: [
            {incident_date: '2024-01-01T00:00:00Z'}
          ]};
          window.submissionCount = 0;
          initializeTemporalWorkflow({
            getSnapshot: () => window.testSnapshot,
            isSignedIn: () => true,
            loadGeoprocessor: () => new Promise(resolve => {
              window.releaseLoader = () => resolve({
                submitJob: async () => { window.submissionCount++; }
              });
            }),
            toolUrl: 'https://tools.example.test/task',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            offsetInput: document.querySelector('#offset'), status: document.querySelector('#status'),
            summary: document.querySelector('#summary'), grid: document.querySelector('#grid'),
            timeline: document.querySelector('#timeline')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseLoader === 'function'")
        self.page.evaluate("""() => {
          window.testSnapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
          window.releaseLoader();
        }""")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('before the job was submitted')")
        self.assertEqual(self.page.evaluate("window.submissionCount"), 0)

    def test_temporal_workflow_rejects_portal_records_in_prototype(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `
            <button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          window.submissionCount = 0;
          initializeTemporalWorkflow({
            getSnapshot: () => ({status: 'ready', source: 'portal', revision: 1, records: [{incident_date: null}]}),
            isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => { window.submissionCount++; }}),
            toolUrl: 'https://tools.example.test/task',
            trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            offsetInput: document.querySelector('#offset'), status: document.querySelector('#status'),
            summary: document.querySelector('#summary'), grid: document.querySelector('#grid'),
            timeline: document.querySelector('#timeline')
          });
        }""")
        self.page.locator("#run").click()
        self.assertIn("only the built-in synthetic dataset", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.submissionCount"), 0)


if __name__ == "__main__":
    unittest.main()
