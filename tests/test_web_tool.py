import functools
import http.server
import json
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright
from notebooks.narrative_search import narrative_search
from notebooks.temporal_profile import temporal_profile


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

    def test_sdk_job_status_rejections_report_failure_and_preserve_other_errors(self):
        result = self.run_js("""
            const outcomes = [];
            for (const status of ['job-failed', 'job-cancelled', 'job-timed-out', null]) {
              const networkError = new Error('network unavailable');
              const job = {
                jobStatus: status || 'job-executing',
                async waitForJobCompletion() {
                  if (status === 'job-failed') throw {jobStatus: status};
                  if (status) throw this;
                  throw networkError;
                }
              };
              try {
                await api.runWebTool({
                  geoprocessor: {async submitJob() { return job; }},
                  url: 'https://tools.example.test/task',
                  trustedOrigins: ['https://tools.example.test'],
                  parameters: {}, outputNames: ['result']
                });
              } catch (error) {
                outcomes.push({message: error.message, preserved: error === networkError});
              }
            }
            return outcomes;
        """)
        for outcome, status in zip(result[:3], ["job-failed", "job-cancelled", "job-timed-out"]):
            self.assertIn(status, outcome["message"])
        self.assertEqual(result[3], {"message": "network unavailable", "preserved": True})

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

    def test_temporal_reconciliation_checks_bins_and_timestamp_edges(self):
        records = [{"timestamp": value} for value in [
            "2024-02-29T23:30:00+01:00", "2024-03-01T01:15:00.123456+02:00",
            "2024-03-01T00:00:00Z", "2000-02-29T00:00:00-14:00",
            "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00",
            "2024-02-30T00:00:00Z", "2024-01-01T00:00:00+14:01",
            "2024-01-01T24:00:00Z", None, "\u0085", "\ufeff",
        ]]
        incidents_json = json.dumps(records)
        for offset in (-840, 0, 60, 840):
            profile = temporal_profile(incidents_json, offset)
            if offset == 60:
                self.assertEqual(
                    [(row["date"], row["count"]) for row in profile["daily_counts"]],
                    [("2000-02-29", 1), ("2024-02-29", 1), ("2024-03-01", 2)],
                )
                self.assertEqual(profile["summary"]["valid_records"], 4)
                self.assertEqual(profile["summary"]["missing_timestamps"], 2)
                self.assertEqual(profile["summary"]["invalid_records"], 6)
            outcomes = self.page.evaluate("""async ({profile, incidentsJson, offset}) => {
              const api = await import('/temporal-profile.js');
              const count = JSON.parse(incidentsJson).length;
              const verify = candidate => {
                try {
                  const parsed = api.parseTemporalProfile(JSON.stringify(candidate), count, offset);
                  api.reconcileTemporalProfile(parsed, incidentsJson, offset);
                  return 'accepted';
                } catch (error) { return error.message; }
              };
              const changedHour = structuredClone(profile);
              const first = changedHour.counts.findIndex(bin => bin.count > 0);
              changedHour.counts[first].count--;
              changedHour.counts[(first + 1) % 168].count++;
              const changedDate = structuredClone(profile);
              changedDate.daily_counts[0].date = '0001-01-01';
              const changedSummary = structuredClone(profile);
              changedSummary.summary.missing_timestamps--;
              changedSummary.summary.invalid_records++;
              return [verify(profile), verify(changedHour), verify(changedDate), verify(changedSummary)];
            }""", {"profile": profile, "incidentsJson": incidents_json, "offset": offset})
            self.assertEqual(outcomes[0], "accepted")
            for error in outcomes[1:]:
                self.assertIn("do not match the submitted timestamps", error)

    def test_temporal_reconciliation_handles_representable_year_boundaries(self):
        records = [{"timestamp": value} for value in [
            "0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z",
            "0099-12-31T23:59:59.999999Z", "0100-01-01T00:00:00Z",
        ]]
        incidents_json = json.dumps(records)
        for offset in (-840, 0, 840):
            profile = temporal_profile(incidents_json, offset)
            result = self.page.evaluate("""async ({profile, incidentsJson, offset}) => {
              const api = await import('/temporal-profile.js');
              const parsed = api.parseTemporalProfile(JSON.stringify(profile), 4, offset);
              api.reconcileTemporalProfile(parsed, incidentsJson, offset);
              return parsed.summary.valid_records;
            }""", {"profile": profile, "incidentsJson": incidents_json, "offset": offset})
            self.assertEqual(result, 4 if offset == 0 else 3)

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
          window.outputProfile = profile;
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
            async fetchResultData() { return {value: JSON.stringify(window.outputProfile)}; }
          };
          window.temporalWorkflow = initializeTemporalWorkflow({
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
        self.page.evaluate("window.outputProfile.counts[0].count = 0; window.outputProfile.counts[1].count = 1")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('failed')")
        self.assertIn("do not match the submitted timestamps", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.assertIsNone(self.page.evaluate("window.temporalWorkflow.getReport()"))
        self.page.evaluate("window.outputProfile.counts[0].count = 1; window.outputProfile.counts[1].count = 0")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 168)
        self.assertIn("2024-01-01", self.page.locator("#timeline").inner_text())
        self.assertIn("1 valid", self.page.locator("#summary").inner_text())
        self.assertEqual(self.page.evaluate("window.temporalWorkflow.getReport().profile.summary.valid_records"), 1)
        self.page.evaluate("window.testSnapshot.incomplete = true")
        self.assertIsNone(self.page.evaluate("window.temporalWorkflow.getReport()"))
        self.page.evaluate("window.testSnapshot.incomplete = false; window.testSnapshot.revision++")
        self.assertIsNone(self.page.evaluate("window.temporalWorkflow.getReport()"))
        self.page.evaluate("window.testSnapshot.revision--")

        self.page.locator("#offset").fill("60")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.assertEqual(self.page.locator("#timeline tbody tr").count(), 0)
        self.assertEqual(self.page.locator("#summary").inner_text(), "")
        self.assertIsNone(self.page.evaluate("window.temporalWorkflow.getReport()"))
        self.page.locator("#offset").fill("0")
        self.page.evaluate("window.holdJob = true; window.jobReady = false;")
        self.page.locator("#run").click()
        self.page.wait_for_function("window.jobReady")
        self.page.locator("#offset").fill("60")
        self.page.evaluate("window.releaseJob()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('discarded')")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.page.locator("#offset").fill("0")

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

    def test_temporal_workflow_discards_result_after_cancel_request(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `
            <button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          const job = {
            jobId: 'test', jobStatus: 'job-succeeded',
            async waitForJobCompletion() {
              await new Promise(resolve => {window.releaseJob = resolve;});
              return this;
            },
            async cancelJob() { window.cancelled = true; },
            async fetchResultData() { return {value: '{}'}; }
          };
          initializeTemporalWorkflow({
            getSnapshot: () => ({revision: 1, status: 'ready', source: 'synthetic',
              sourceLabel: 'synthetic', records: []}),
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
        self.page.wait_for_function("typeof window.releaseJob === 'function'")
        self.page.locator("#cancel").click()
        self.page.wait_for_function("window.cancelled")
        self.page.evaluate("window.releaseJob()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('no result was used')")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.assertEqual(self.page.locator("#summary").inner_text(), "")

    def test_temporal_workflow_displays_sdk_job_failure(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `
            <button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="offset" value="0"><p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          const {initializeTemporalWorkflow} = await import('/temporal-workflow.js');
          const job = {
            jobStatus: 'job-failed',
            async waitForJobCompletion() { throw this; }
          };
          initializeTemporalWorkflow({
            getSnapshot: () => ({revision: 1, status: 'ready', source: 'synthetic',
              sourceLabel: 'synthetic', records: []}),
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
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('job-failed')")
        self.assertIn("Temporal analysis failed", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)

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

    def test_statistics_workflow_submits_projection_and_renders_validated_result(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <select id="attribute"><option value="victim_count">Victims</option></select>
            <p id="status"></p><div id="results"></div>`;
          const {initializeDescriptiveStatisticsWorkflow} = await import('/descriptive-statistics-workflow.js');
          const snapshot = {revision: 1, status: 'ready', source: 'synthetic', sourceLabel: 'Synthetic',
            records: [{victim_count: 1, incident_id: 'private'}, {victim_count: 2},
                      {victim_count: 3}, {victim_count: null}]};
          const result = {attribute: 'victim_count', total_records: 4, valid_count: 3, missing_count: 1,
            invalid_count: 0, zero_variance: false, unrepresentable_metrics: [], metrics: {
              sum: 6, minimum: 1, maximum: 3, range: 2, mean: 2, median: 2,
              first_quartile: 1.5, third_quartile: 2.5, interquartile_range: 1,
              sample_variance: 1, sample_standard_deviation: 1
            }};
          initializeDescriptiveStatisticsWorkflow({
            getSnapshot: () => snapshot, isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async (url, params) => {
              window.statisticsParams = params;
              return {jobStatus: 'job-succeeded', async waitForJobCompletion() { return this; },
                async fetchResultData() { return {value: JSON.stringify(result)}; }};
            }}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            attributeInput: document.querySelector('#attribute'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        params = self.page.evaluate("window.statisticsParams")
        self.assertEqual(params["attribute"], "victim_count")
        self.assertEqual(json.loads(params["records_json"]),
                         [{"victim_count": 1}, {"victim_count": 2}, {"victim_count": 3},
                          {"victim_count": None}])
        self.assertIn("3 of 4 records", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 11)
        self.page.locator("#attribute").dispatch_event("change")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_statistics_workflow_discards_cancelled_and_stale_results(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <select id="attribute"><option value="victim_count">Victims</option></select>
            <p id="status"></p><div id="results"></div>`;
          const {initializeDescriptiveStatisticsWorkflow} = await import('/descriptive-statistics-workflow.js');
          window.statisticsSnapshot = {revision: 1, status: 'ready', source: 'synthetic',
            sourceLabel: 'Synthetic', records: [{victim_count: 1}]};
          window.statisticsCancelled = false;
          initializeDescriptiveStatisticsWorkflow({
            getSnapshot: () => window.statisticsSnapshot, isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => ({
              jobStatus: 'job-succeeded',
              async waitForJobCompletion() { await new Promise(resolve => { window.releaseStatistics = resolve; }); return this; },
              async fetchResultData() { return {value: '{}'}; },
              async cancelJob() { window.statisticsCancelled = true; }
            })}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            attributeInput: document.querySelector('#attribute'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseStatistics === 'function'")
        self.page.locator("#cancel").click()
        self.page.wait_for_function("window.statisticsCancelled")
        self.page.evaluate("window.releaseStatistics()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('no result was used')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

        self.page.evaluate("window.releaseStatistics = null")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseStatistics === 'function'")
        self.page.evaluate("""() => {
          window.statisticsSnapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
          window.releaseStatistics();
        }""")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('discarded')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_statistics_workflow_refuses_portal_data_and_untrusted_tools(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <select id="attribute"><option value="victim_count">Victims</option></select>
            <p id="status"></p><div id="results"></div>
            <button id="other-run">Run</button><button id="other-cancel">Cancel</button>
            <select id="other-attribute"><option value="victim_count">Victims</option></select>
            <p id="other-status"></p><div id="other-results"></div>`;
          const {initializeDescriptiveStatisticsWorkflow} = await import('/descriptive-statistics-workflow.js');
          window.statisticsSubmissions = 0;
          const common = {
            getSnapshot: () => ({revision: 1, status: 'ready', source: 'portal',
              records: [{victim_count: 1}]}),
            isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => { window.statisticsSubmissions++; }}),
            trustedOrigins: ['https://tools.example.test']
          };
          for (const [prefix, url] of [['', 'https://tools.example.test/task'],
                                       ['other-', 'https://untrusted.example.test/task']]) {
            initializeDescriptiveStatisticsWorkflow({...common, toolUrl: url,
              runButton: document.querySelector(`#${prefix}run`),
              cancelButton: document.querySelector(`#${prefix}cancel`),
              attributeInput: document.querySelector(`#${prefix}attribute`),
              status: document.querySelector(`#${prefix}status`),
              results: document.querySelector(`#${prefix}results`)});
          }
        }""")
        self.page.locator("#run").click()
        self.assertIn("portal records are not sent", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.statisticsSubmissions"), 0)
        self.assertTrue(self.page.locator("#other-run").is_disabled())
        self.assertIn("not in the configured trusted origins",
                      self.page.locator("#other-status").inner_text())

    def test_narrative_workflow_projects_records_and_invalidates_on_search_edit(self):
        records = [{"incident_id": "SYN-1", "mo": "Forced entry", "private": "do not send"},
                   {"incident_id": "SYN-2", "mo": "No force"},
                   {"incident_id": "SYN-3", "mo": None}]
        result = narrative_search(json.dumps([
            {"id": record["incident_id"], "narrative": record["mo"]} for record in records
        ]), '["force"]', '["no"]', False, 40)
        self.page.evaluate("""async ({records, result}) => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="include" value="force"><input id="exclude" value="no">
            <input id="whole" type="checkbox"><p id="status"></p><div id="results"></div>`;
          const {initializeNarrativeSearchWorkflow} = await import('/narrative-search-workflow.js');
          const snapshot = {revision: 1, status: 'ready', source: 'synthetic', sourceLabel: 'Synthetic', records};
          initializeNarrativeSearchWorkflow({
            getSnapshot: () => snapshot, isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async (url, params) => {
              window.narrativeParams = params;
              return {jobStatus: 'job-succeeded', async waitForJobCompletion() { return this; },
                async fetchResultData() { return {value: JSON.stringify(result)}; }};
            }}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            includeInput: document.querySelector('#include'), excludeInput: document.querySelector('#exclude'),
            wholeWordInput: document.querySelector('#whole'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""", {"records": records, "result": result})
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        parameters = self.page.evaluate("window.narrativeParams")
        self.assertEqual(json.loads(parameters["records_json"]),
                         [{"id": record["incident_id"], "narrative": record["mo"]} for record in records])
        self.assertEqual(json.loads(parameters["include_terms_json"]), ["force"])
        self.assertEqual(json.loads(parameters["exclude_terms_json"]), ["no"])
        self.assertIn("1 records matched", self.page.locator("#results").inner_text())
        self.assertIn("SYN-1", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 1)
        self.page.locator("#include").fill("entry")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_narrative_workflow_refuses_portal_and_discards_stale_results(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="include" value="entry"><input id="exclude">
            <input id="whole" type="checkbox"><p id="status"></p><div id="results"></div>`;
          const {initializeNarrativeSearchWorkflow} = await import('/narrative-search-workflow.js');
          window.narrativeSnapshot = {revision: 1, status: 'ready', source: 'portal',
            records: [{incident_id: 'SYN-1', mo: 'entry'}]};
          window.narrativeSubmissions = 0;
          initializeNarrativeSearchWorkflow({
            getSnapshot: () => window.narrativeSnapshot, isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => {
              window.narrativeSubmissions++;
              return {jobStatus: 'job-succeeded',
                async waitForJobCompletion() { await new Promise(resolve => {window.releaseNarrative = resolve;}); return this; },
                async fetchResultData() { return {value: '{}'}; }};
            }}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            includeInput: document.querySelector('#include'), excludeInput: document.querySelector('#exclude'),
            wholeWordInput: document.querySelector('#whole'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")
        self.page.locator("#run").click()
        self.assertIn("portal records are not sent", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.evaluate("window.narrativeSubmissions"), 0)
        self.page.evaluate("window.narrativeSnapshot.source = 'synthetic'")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseNarrative === 'function'")
        self.page.locator("#exclude").fill("other")
        self.page.evaluate("window.releaseNarrative()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('discarded')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_narrative_workflow_discards_result_after_cancel_request(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <input id="include" value="entry"><input id="exclude">
            <input id="whole" type="checkbox"><p id="status"></p><div id="results"></div>`;
          const {initializeNarrativeSearchWorkflow} = await import('/narrative-search-workflow.js');
          window.narrativeCancelled = false;
          initializeNarrativeSearchWorkflow({
            getSnapshot: () => ({revision: 1, status: 'ready', source: 'synthetic',
              records: [{incident_id: 'SYN-1', mo: 'entry'}]}),
            isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => ({
              jobStatus: 'job-succeeded',
              async waitForJobCompletion() { await new Promise(resolve => {window.releaseNarrative = resolve;}); return this; },
              async fetchResultData() { return {value: '{}'}; },
              async cancelJob() { window.narrativeCancelled = true; }
            })}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            includeInput: document.querySelector('#include'), excludeInput: document.querySelector('#exclude'),
            wholeWordInput: document.querySelector('#whole'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseNarrative === 'function'")
        self.page.locator("#cancel").click()
        self.page.wait_for_function("window.narrativeCancelled")
        self.page.evaluate("window.releaseNarrative()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('no result was used')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def mount_concentration_workflow(self, snapshot, result, signed_in=True, url="https://tools.example.test/task",
                                     origins=None):
        self.page.evaluate("""async ({snapshot, result, signedIn, url, origins}) => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <select id="group"><option value="district">District</option></select>
            <p id="status"></p><div id="results"></div>`;
          const {initializeConcentrationWorkflow} = await import('/concentration-80-20-workflow.js');
          window.concentrationSnapshot = snapshot;
          window.concentrationSubmissions = [];
          initializeConcentrationWorkflow({
            getSnapshot: () => window.concentrationSnapshot,
            isSignedIn: () => signedIn,
            loadGeoprocessor: async () => ({submitJob: async (taskUrl, parameters) => {
              window.concentrationSubmissions.push({taskUrl, parameters});
              return {
                jobId: 'concentration-test', jobStatus: 'job-succeeded',
                async waitForJobCompletion(options) {
                  options.statusCallback?.({jobStatus: 'job-executing'});
                  return this;
                },
                async fetchResultData() { return {value: JSON.stringify(result)}; },
                async cancelJob() {}
              };
            }}),
            toolUrl: url,
            trustedOrigins: origins || ['https://tools.example.test'],
            runButton: document.querySelector('#run'),
            cancelButton: document.querySelector('#cancel'),
            groupInput: document.querySelector('#group'),
            status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""", {"snapshot": snapshot, "result": result, "signedIn": signed_in,
               "url": url, "origins": origins})

    def test_concentration_workflow_submits_only_group_projection_and_renders_ties(self):
        records = [{"district": name, "incident_id": f"secret-{index}"}
                   for index, name in enumerate(["A", "A", "B", "B", "C", "C", "D", "E", "F"])]
        result = {
            "group_attribute": "district", "total_records": 9, "missing_count": 0, "valid_count": 9,
            "group_count": 6, "top_group_count": 2,
            "groups": [{"group": name, "count": count} for name, count in
                       [("A", 2), ("B", 2), ("C", 2), ("D", 1), ("E", 1), ("F", 1)]],
            "cutoff": {"count": 2, "groups_above": 0, "tied_groups": ["A", "B", "C"],
                       "slots_from_tie": 2, "tie_spans_boundary": True},
            "top_coverage": {"records": 4, "fraction": 4 / 9},
            "cutoff_coverage_range": {"lower_records": 0, "lower_fraction": 0,
                                      "upper_records": 6, "upper_fraction": 6 / 9},
            "eighty_percent": {
                "target_records": 8, "minimum_group_count": 5, "group_fraction": 5 / 6,
                "covered_records": 8, "covered_fraction": 8 / 9,
                "cutoff": {"count": 1, "groups_above": 3, "tied_groups": ["D", "E", "F"],
                           "slots_from_tie": 2, "tie_spans_boundary": True}
            }
        }
        self.mount_concentration_workflow({
            "revision": 7, "status": "ready", "source": "synthetic",
            "sourceLabel": "Synthetic dataset", "incomplete": False, "records": records
        }, result)
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        submission = self.page.evaluate("window.concentrationSubmissions[0]")
        self.assertEqual(submission["taskUrl"], "https://tools.example.test/task")
        self.assertEqual(submission["parameters"]["group_attribute"], "district")
        self.assertEqual(json.loads(submission["parameters"]["records_json"]),
                         [{"district": name} for name in ["A", "A", "B", "B", "C", "C", "D", "E", "F"]])
        self.assertNotIn("secret", submission["parameters"]["records_json"])
        self.assertIn("Tie ambiguity", self.page.locator("#results").inner_text())
        self.assertIn("no tied group is selected", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 6)
        self.page.locator("#group").select_option("district")
        self.page.locator("#group").evaluate(
            "element => { element.value = 'offense'; element.dispatchEvent(new Event('change')); }")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_concentration_workflow_rejects_unreconciled_result(self):
        records = [{"district": "A"}, {"district": "B"}]
        invalid = {
            "group_attribute": "district", "total_records": 2, "missing_count": 0, "valid_count": 2,
            "group_count": 2, "top_group_count": 1,
            "groups": [{"group": "A", "count": 2}, {"group": "B", "count": 1}],
            "cutoff": None, "top_coverage": None, "cutoff_coverage_range": None, "eighty_percent": None
        }
        self.mount_concentration_workflow({
            "revision": 1, "status": "ready", "source": "synthetic", "sourceLabel": "Synthetic",
            "incomplete": False, "records": records
        }, invalid)
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('failed')")
        self.assertIn("does not reconcile", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_concentration_workflow_rejects_loading_portal_and_signed_out_snapshots(self):
        for snapshot, signed_in, expected in [
            ({"revision": 1, "status": "loading", "source": "synthetic", "records": []},
             True, "No complete applied working set"),
            ({"revision": 1, "status": "ready", "source": "portal", "records": [{"district": "A"}]},
             True, "portal records are not sent"),
            ({"revision": 1, "status": "ready", "source": "synthetic", "records": [{"district": "A"}]},
             False, "Sign in before running")
        ]:
            self.mount_concentration_workflow(snapshot, {}, signed_in=signed_in)
            self.page.locator("#run").click()
            self.assertIn(expected, self.page.locator("#status").inner_text())
            self.assertEqual(self.page.evaluate("window.concentrationSubmissions"), [])

    def test_concentration_workflow_cancel_and_stale_result_invalidation(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <select id="group"><option value="district">District</option></select>
            <p id="status"></p><div id="results"></div>`;
          const {initializeConcentrationWorkflow} = await import('/concentration-80-20-workflow.js');
          window.concentrationSnapshot = {revision: 1, status: 'ready', source: 'synthetic',
            sourceLabel: 'Synthetic', records: [{district: 'A'}]};
          window.concentrationJobReady = false;
          window.concentrationCancelled = 0;
          const result = {group_attribute: 'district', total_records: 1, missing_count: 0, valid_count: 1,
            group_count: 1, top_group_count: 1, groups: [{group: 'A', count: 1}],
            cutoff: {count: 1, groups_above: 0, tied_groups: ['A'], slots_from_tie: 1, tie_spans_boundary: false},
            top_coverage: {records: 1, fraction: 1},
            cutoff_coverage_range: {lower_records: 0, lower_fraction: 0, upper_records: 1, upper_fraction: 1},
            eighty_percent: {target_records: 1, minimum_group_count: 1, group_fraction: 1,
              covered_records: 1, covered_fraction: 1,
              cutoff: {count: 1, groups_above: 0, tied_groups: ['A'], slots_from_tie: 1, tie_spans_boundary: false}}};
          initializeConcentrationWorkflow({
            getSnapshot: () => window.concentrationSnapshot, isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => ({
              jobId: 'held-job', jobStatus: 'job-executing',
              async waitForJobCompletion() {
                window.concentrationJobReady = true;
                await new Promise(resolve => {window.releaseConcentrationJob = resolve;});
                return this;
              },
              async fetchResultData() { return {value: JSON.stringify(result)}; },
              async cancelJob() { window.concentrationCancelled++; }
            })}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            groupInput: document.querySelector('#group'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("window.concentrationJobReady")
        self.page.locator("#cancel").click()
        self.page.wait_for_function("window.concentrationCancelled === 1")
        self.page.evaluate("window.releaseConcentrationJob()")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('cancelled')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_concentration_workflow_discards_stale_results_and_disables_untrusted_configuration(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Run</button><button id="cancel">Cancel</button>
            <select id="group"><option value="district">District</option></select>
            <p id="status"></p><div id="results"></div>`;
          const {initializeConcentrationWorkflow} = await import('/concentration-80-20-workflow.js');
          window.concentrationSnapshot = {revision: 1, status: 'ready', source: 'synthetic',
            sourceLabel: 'Synthetic', records: [{district: 'A'}]};
          window.releaseConcentrationJob = null;
          const result = {group_attribute: 'district', total_records: 1, missing_count: 0, valid_count: 1,
            group_count: 1, top_group_count: 1, groups: [{group: 'A', count: 1}],
            cutoff: {count: 1, groups_above: 0, tied_groups: ['A'], slots_from_tie: 1, tie_spans_boundary: false},
            top_coverage: {records: 1, fraction: 1},
            cutoff_coverage_range: {lower_records: 0, lower_fraction: 0, upper_records: 1, upper_fraction: 1},
            eighty_percent: {target_records: 1, minimum_group_count: 1, group_fraction: 1,
              covered_records: 1, covered_fraction: 1,
              cutoff: {count: 1, groups_above: 0, tied_groups: ['A'], slots_from_tie: 1, tie_spans_boundary: false}}};
          initializeConcentrationWorkflow({
            getSnapshot: () => window.concentrationSnapshot, isSignedIn: () => true,
            loadGeoprocessor: async () => ({submitJob: async () => ({
              jobStatus: 'job-succeeded',
              async waitForJobCompletion() {
                await new Promise(resolve => {window.releaseConcentrationJob = resolve;});
                return this;
              },
              async fetchResultData() { return {value: JSON.stringify(result)}; }
            })}),
            toolUrl: 'https://tools.example.test/task', trustedOrigins: ['https://tools.example.test'],
            runButton: document.querySelector('#run'), cancelButton: document.querySelector('#cancel'),
            groupInput: document.querySelector('#group'), status: document.querySelector('#status'),
            results: document.querySelector('#results')
          });
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseConcentrationJob === 'function'")
        self.page.evaluate("""() => {
          window.concentrationSnapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
          window.releaseConcentrationJob();
        }""")
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('discarded')")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

        self.mount_concentration_workflow(
            {"revision": 1, "status": "ready", "source": "synthetic", "records": [{"district": "A"}]},
            {}, url="https://untrusted.example.test/task"
        )
        self.assertTrue(self.page.locator("#run").is_disabled())
        self.assertIn("not in the configured trusted origins", self.page.locator("#status").inner_text())


if __name__ == "__main__":
    unittest.main()
