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


class BeforeAfterWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT)))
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_before_after_workflow.py")
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<input id="bs" value="2024-01-01T00:00:00Z">
            <input id="be" value="2024-01-02T00:00:00Z">
            <input id="as" value="2024-01-03T00:00:00Z">
            <input id="ae" value="2024-01-04T00:00:00Z">
            <button id="run">Run</button><p id="status"></p><div id="results"></div>`;
          window.snapshot = {status:'ready', revision:1, sourceLabel:'Fixture',
            mapping:{incidentDate:'event_date'}, filters:{start:'2024-01-01', crime:'all'},
            records: [
              '2023-12-31T23:59:59Z', '2024-01-01T00:00:00Z',
              '2024-01-01T23:59:59.999999Z', '2024-01-02T00:00:00Z',
              '2024-01-03T00:00:00Z', '2024-01-04T00:00:00Z',
              '2024-01-03T01:00:00+01:00', null, ' ', '2024-02-30T00:00:00Z'
            ].map(incident_date => ({incident_date}))};
          const {initializeBeforeAfterWorkflow} = await import('/before-after-workflow.js');
          window.workflow = initializeBeforeAfterWorkflow({
            getSnapshot: () => window.snapshot, beforeStart: document.querySelector('#bs'),
            beforeEnd: document.querySelector('#be'), afterStart: document.querySelector('#as'),
            afterEnd: document.querySelector('#ae'), runButton: document.querySelector('#run'),
            status: document.querySelector('#status'), results: document.querySelector('#results')
          });
        }""")

    def tearDown(self):
        self.page.close()

    def test_boundaries_gap_offsets_and_quality_are_reported(self):
        self.page.evaluate("""() => {
          window.snapshot.filters.startTime = '22:00';
          window.snapshot.filters.endTime = '02:00';
        }""")
        self.page.locator("#run").click()
        counts = self.page.evaluate("window.workflow.getReport().counts")
        self.assertEqual(counts, {"total": 10, "before": 2, "after": 2, "outside": 3,
                                  "missing": 2, "invalid": 1, "durationSeconds": 86400,
                                  "difference": 0, "percentChange": 0})
        text = self.page.locator("#results").inner_text()
        for expected in ("event_date", "browser-local", "coverage and completeness are not verified",
                         "normalization can turn invalid dates into blanks", "not rates",
                         "22:00 to 02:00 (start inclusive, end exclusive; crosses midnight)"):
            self.assertIn(expected, text)

    def test_zero_baseline_empty_and_adjacent_periods(self):
        self.page.evaluate("""() => {
          document.querySelector('#as').value = '2024-01-02T00:00:00Z';
          document.querySelector('#ae').value = '2024-01-03T00:00:00Z';
          window.snapshot.records = [{incident_date:'2024-01-02T00:00:00Z'}];
        }""")
        self.page.locator("#run").click()
        self.assertIn("undefined (before count is zero)", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.evaluate("window.workflow.getReport().counts.after"), 1)
        self.page.evaluate("window.snapshot.records = []")
        self.page.locator("#run").click()
        self.assertEqual(self.page.evaluate("window.workflow.getReport().counts.total"), 0)

    def test_period_validation_and_invalidation(self):
        self.page.locator("#run").click()
        self.page.locator("#ae").fill("2024-01-05T00:00:00Z")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results").inner_text(), "")
        self.page.locator("#run").click()
        self.assertIn("equal duration", self.page.locator("#status").inner_text())
        for field, value, message in (
            ("#as", "2024-01-01T12:00:00Z", "positive duration"),
            ("#bs", "2024-02-30T00:00:00Z", "valid UTC timestamps"),
            ("#bs", "2024-01-01T00:00:00+00:00", "valid UTC timestamps"),
            ("#bs", "", "valid UTC timestamps"),
        ):
            self.page.locator(field).fill(value)
            self.page.locator("#run").click()
            self.assertIn(message, self.page.locator("#status").inner_text())
            self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#bs").fill("2024-01-01T00:00:00Z")
        self.page.locator("#as").fill("2024-01-03T00:00:00Z")
        self.page.locator("#ae").fill("2024-01-04T00:00:00Z")
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.evaluate("""() => {
          window.snapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
        }""")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results").inner_text(), "")

    def test_rejects_unavailable_incomplete_unmapped_and_oversize_sets(self):
        for mutation, message in (
            ("window.snapshot.status = 'loading'", "No complete applied"),
            ("window.snapshot.status = 'ready'; window.snapshot.incomplete = true", "No complete applied"),
            ("window.snapshot.incomplete = false; window.snapshot.mapping.incidentDate = null", "no mapped field"),
            ("window.snapshot.mapping.incidentDate = 'date'; window.snapshot.records = Array(10001).fill({})", "at most 10,000"),
        ):
            self.page.evaluate(mutation)
            self.page.locator("#run").click()
            self.assertIn(message, self.page.locator("#status").inner_text())
            self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))

    def test_actual_app_uses_applied_records_and_clears_on_filter_apply(self):
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html",
                       wait_until="domcontentloaded")
        self.page.wait_for_function("window.crimeAnalysisDataFoundation", timeout=30000)
        expected = self.page.evaluate("""() => {
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
          const records = window.crimeAnalysisDataFoundation.getSnapshot().records;
          const first = new Date(records[0].incident_date);
          const day = Date.UTC(first.getUTCFullYear(), first.getUTCMonth(), first.getUTCDate());
          const bounds = [day - 86400000, day, day, day + 86400000];
          ['before-after-before-start', 'before-after-before-end',
           'before-after-after-start', 'before-after-after-end'].forEach((id, i) => {
            document.getElementById(id).value = new Date(bounds[i]).toISOString().replace('.000Z', 'Z');
          });
          document.getElementById('before-after-run').click();
          return {
            before: records.filter(r => Date.parse(r.incident_date) >= bounds[0] &&
              Date.parse(r.incident_date) < bounds[1]).length,
            after: records.filter(r => Date.parse(r.incident_date) >= bounds[2] &&
              Date.parse(r.incident_date) < bounds[3]).length,
            total: records.length
          };
        }""")
        text = self.page.locator("#before-after-results").text_content()
        self.assertIn(f": {expected['before']} incidents.", text)
        self.assertIn(f": {expected['after']} incidents.", text)
        self.assertIn(f"Applied records: {expected['total']:,}", text)
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          return new DOMParser().parseFromString(window.reportHtml, 'text/html').body.textContent;
        }""")
        self.assertIn("Before/after incident counts (local descriptive)", report)
        self.assertIn(f": {expected['before']} incidents.", report)
        self.assertIn(f": {expected['after']} incidents.", report)
        self.assertIn("Source coverage and completeness are not verified", report)
        zero_report = self.page.evaluate("""() => {
          ['before-after-before-start', 'before-after-before-end',
           'before-after-after-start', 'before-after-after-end'].forEach((id, i) => {
            const input = document.getElementById(id);
            input.value = ['1900-01-01T00:00:00Z', '1900-01-02T00:00:00Z',
              '1900-01-02T00:00:00Z', '1900-01-03T00:00:00Z'][i];
            input.dispatchEvent(new Event('input'));
          });
          document.getElementById('export-pdf').click();
          const invalidated = window.reportHtml.includes('No completed local before/after comparison is included.');
          document.getElementById('before-after-run').click();
          document.getElementById('export-pdf').click();
          return {invalidated, text:new DOMParser().parseFromString(window.reportHtml, 'text/html').body.textContent};
        }""")
        self.assertTrue(zero_report["invalidated"])
        self.assertIn("Percent change: undefined (before count is zero)", zero_report["text"])
        self.page.evaluate("""() => {
          document.getElementById('start-date').value = '2000-01-01';
          document.getElementById('end-date').value = '2000-12-31';
          document.getElementById('apply-filter').click();
        }""")
        self.assertEqual(self.page.locator("#before-after-results").text_content(), "")
        self.page.evaluate("document.getElementById('export-pdf').click()")
        self.assertIn("No completed local before/after comparison is included.",
                      self.page.evaluate("window.reportHtml"))


if __name__ == "__main__":
    unittest.main()
