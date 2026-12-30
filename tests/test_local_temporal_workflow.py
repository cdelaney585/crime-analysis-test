import functools
import http.server
import json
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright

from notebooks.temporal_profile import temporal_profile


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalTemporalWorkflowTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_local_temporal_workflow.py")
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<input id="offset" value="-60"><button id="run">Run</button>
            <p id="status"></p><p id="summary"></p><div id="grid"></div><div id="timeline"></div>`;
          window.snapshot = {status: 'ready', revision: 1, sourceLabel: 'Fixture',
            mapping: {incidentDate:'event_date'}, records: [
              {incident_date:'2024-01-01T00:30:00Z'},
              {incident_date:'2024-01-01T06:00:00+05:30'},
              {incident_date:'2023-12-31T19:30:00-05:00'},
              {incident_date:null}, {incident_date:' '},
              {incident_date:'2024-02-30T12:00:00Z'}
            ]};
          const {initializeLocalTemporalWorkflow} = await import('/local-temporal-workflow.js');
          window.workflow = initializeLocalTemporalWorkflow({
            getSnapshot: () => window.snapshot, offsetInput: document.querySelector('#offset'),
            runButton: document.querySelector('#run'), status: document.querySelector('#status'),
            summary: document.querySelector('#summary'), grid: document.querySelector('#grid'),
            timeline: document.querySelector('#timeline')
          });
        }""")

    def tearDown(self):
        self.page.close()

    def test_local_counts_match_independent_notebook_across_offset_boundary(self):
        self.page.locator("#run").click()
        actual = self.page.evaluate("window.workflow.getReport().profile")
        incidents = self.page.evaluate("window.snapshot.records.map(record => ({timestamp: record.incident_date}))")
        expected = temporal_profile(json.dumps(incidents), -60)
        self.assertEqual(actual["counts"], expected["counts"])
        self.assertEqual(actual["daily_counts"], expected["daily_counts"])
        for field in ("total_records", "valid_records", "missing_timestamps", "invalid_records"):
            self.assertEqual(actual["summary"][field], expected["summary"][field])
        self.assertEqual(self.page.locator("#grid tbody td").count(), 168)
        self.assertEqual(self.page.locator("#grid tbody td").last.inner_text(), "3")
        self.assertIn("3 valid; 2 missing and 1 invalid", self.page.locator("#summary").inner_text())
        self.assertIn("event_date", self.page.locator("#summary").inner_text())
        self.assertEqual(self.page.locator("#timeline tbody tr").all_inner_texts(), ["2023-12-31\t3"])

    def test_offset_and_scope_changes_invalidate_result_and_report(self):
        self.page.locator("#run").click()
        self.page.locator("#offset").fill("0")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#run").click()
        self.page.evaluate("""() => {
          window.snapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
        }""")
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))

    def test_calendar_boundaries_match_independent_notebook(self):
        timestamps = [
            "2024-02-29T23:59:59.999999Z", "2024-03-01T00:00:00Z",
            "0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z",
            "2024-01-01T00:00:00+14:00", "2024-01-01T00:00:00-14:00",
            "2024-02-30T12:00:00Z", "2024-01-01T12:00:00+14:01",
            None, ""
        ]
        for offset in (-840, 0, 330, 840):
            with self.subTest(offset=offset):
                actual = self.page.evaluate("""async ({timestamps, offset}) => {
                  const {localTemporalProfile} = await import('/temporal-profile.js');
                  return localTemporalProfile(timestamps.map(incident_date => ({incident_date})), offset);
                }""", {"timestamps": timestamps, "offset": offset})
                expected = temporal_profile(json.dumps([{"timestamp": t} for t in timestamps]), offset)
                self.assertEqual(actual["counts"], expected["counts"])
                self.assertEqual(actual["daily_counts"], expected["daily_counts"])
                for field in ("total_records", "valid_records", "missing_timestamps", "invalid_records"):
                    self.assertEqual(actual["summary"][field], expected["summary"][field])

    def test_invalid_scope_mapping_and_offset_are_explicit(self):
        self.page.evaluate("window.snapshot.incomplete = true")
        self.page.locator("#run").click()
        self.assertIn("No complete applied working set", self.page.locator("#status").inner_text())
        self.page.evaluate("window.snapshot.incomplete = false; window.snapshot.mapping.incidentDate = null")
        self.page.locator("#run").click()
        self.assertIn("no mapped field", self.page.locator("#status").inner_text())
        self.page.evaluate("window.snapshot.mapping.incidentDate = 'event_date'")
        self.page.locator("#offset").fill("841")
        self.page.locator("#run").click()
        self.assertIn("from -840 to 840", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))

    def test_timeline_caps_display_but_counts_all_records(self):
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 400}, (_, i) => ({
            incident_date: new Date(Date.UTC(2020, 0, 1 + i)).toISOString()
          }));
        }""")
        self.page.locator("#run").click()
        self.assertEqual(self.page.locator("#timeline tbody tr").count(), 366)
        self.assertIn("first 366 of 400 dates", self.page.locator("#timeline caption").inner_text())
        self.assertEqual(self.page.evaluate("""() =>
          window.workflow.getReport().profile.counts.reduce((sum, bin) => sum + bin.count, 0)"""), 400)
        self.page.evaluate("window.snapshot.records = Array(10001).fill({incident_date:null})")
        self.page.locator("#run").click()
        self.assertIn("at most 10,000", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
