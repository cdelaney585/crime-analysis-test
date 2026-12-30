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


class FrequencyTableTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_frequency_table.py")
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<select id="field"><option value="crime_type">Crime type</option>
            <option value="district">District</option><option value="location">Location</option></select><button id="run">Run</button>
            <p id="status"></p><div id="results"></div>`;
          window.snapshot = {status: 'ready', revision: 1, sourceLabel: 'Fixture',
            mapping: {crimeType: 'category', district: 'district', location: 'address'},
            records: [{crime_type:' A '}, {crime_type:'A'}, {crime_type:'a'},
              {crime_type:'<img src=x>'}, {crime_type:null}, {crime_type:'  '}]};
          const {initializeFrequencyTable} = await import('/frequency-table.js');
          window.workflow = initializeFrequencyTable({
            getSnapshot: () => window.snapshot,
            fieldInput: document.querySelector('#field'), runButton: document.querySelector('#run'),
            status: document.querySelector('#status'), results: document.querySelector('#results')
          });
        }""")

    def tearDown(self):
        self.page.close()

    def test_counts_trim_case_missing_and_escapes_values(self):
        self.page.locator("#run").click()
        self.assertIn("4 of 6 applied records", self.page.locator("#results").inner_text())
        self.assertIn("2 are missing or blank", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").all_inner_texts(),
                         ["A\t2\t50%\t50%", "<img src=x>\t1\t25%\t75%", "a\t1\t25%\t100%"])
        self.assertEqual(self.page.locator("#results img").count(), 0)
        self.assertIn("requires 3 highest-count values covering 4 records (100%)",
                      self.page.locator("#results").inner_text())
        self.assertEqual(self.page.evaluate("window.workflow.getReport().content.rows.length"), 3)

    def test_reports_and_results_clear_on_scope_or_field_change(self):
        self.page.locator("#run").click()
        self.page.locator("#field").select_option("district")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#run").click()
        self.assertIn("0 of 6", self.page.locator("#results").inner_text())
        self.page.evaluate("""() => {
          window.snapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
        }""")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_rejects_missing_mapping_invalid_records_and_incomplete_scope(self):
        self.page.evaluate("window.snapshot.mapping.crimeType = null")
        self.page.locator("#run").click()
        self.assertIn("no mapped field", self.page.locator("#status").inner_text())
        self.page.evaluate("""() => {
          window.snapshot.mapping.crimeType = 'category';
          window.snapshot.records[0].crime_type = 123;
        }""")
        self.page.locator("#run").click()
        self.assertIn("non-text value", self.page.locator("#status").inner_text())
        self.page.evaluate("window.snapshot.incomplete = true")
        self.page.locator("#run").click()
        self.assertIn("No complete applied working set", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))

    def test_counts_all_records_but_caps_display_and_reports_small_percentages(self):
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 10000}, (_, i) =>
            ({crime_type: i < 9800 ? 'common' : 'value-' + i}));
        }""")
        self.page.locator("#run").click()
        text = self.page.locator("#results").inner_text()
        self.assertIn("201 distinct values; showing 200", text)
        self.assertIn("A tie spans the display cutoff", text)
        self.assertEqual(self.page.locator("#results tbody tr").count(), 200)
        self.assertEqual(self.page.locator("#results tbody tr").nth(1).locator("td").nth(1).inner_text(), "<0.1%")
        self.page.evaluate("window.snapshot.records.push({crime_type:'overflow'})")
        self.page.locator("#run").click()
        self.assertIn("at most 10,000", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_rejects_unsupported_field_names(self):
        message = self.page.evaluate("""async () => {
          const {calculateFrequencies} = await import('/frequency-table.js');
          try { calculateFrequencies(window.snapshot, '__proto__'); }
          catch (error) { return error.message; }
        }""")
        self.assertIn("supported frequency field", message)

    def test_group_concentration_counts_ties_and_location_text(self):
        self.page.evaluate("""() => {
          window.snapshot.records = ['A','A','A','B','B','C','C','D','E','F', null]
            .map(location => ({location}));
        }""")
        self.page.locator("#field").select_option("location")
        self.page.locator("#run").click()
        text = self.page.locator("#results").inner_text()
        self.assertIn("10 of 11 applied records", text)
        self.assertIn("top fifth is 2 of 6 distinct values", text)
        self.assertIn("5 records (50% of nonblank records)", text)
        self.assertIn("requires 4 highest-count values covering 8 records (80%)", text)
        self.assertIn("A tie spans the top-fifth and 80% coverage cutoffs", text)
        self.assertIn("not verified places", text)
        self.assertIn("A tie spans the top-fifth and 80% coverage cutoffs",
                      self.page.evaluate("window.workflow.getReport().content.notes.join(' ')"))

    def test_all_missing_values_do_not_produce_concentration(self):
        self.page.locator("#field").select_option("district")
        self.page.locator("#run").click()
        self.assertIn("No nonblank values; group concentration cannot be calculated.",
                      self.page.locator("#results").inner_text())

    def test_rounding_does_not_display_a_partial_share_as_complete(self):
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 10000}, (_, i) =>
            ({crime_type: i < 9999 ? 'common' : 'rare'}));
        }""")
        self.page.locator("#run").click()
        self.assertEqual(self.page.locator("#results tbody tr").first.locator("td").all_inner_texts(),
                         ["9,999", ">99.9%", ">99.9%"])
        self.assertEqual(self.page.locator("#results tbody tr").last.locator("td").last.inner_text(), "100%")
