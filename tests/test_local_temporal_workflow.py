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
          document.body.innerHTML = `<input id="offset" value="-60"><select id="interval">
            <option value="hour">Hour</option><option value="day" selected>Day</option>
            <option value="week">Week</option><option value="month">Month</option>
            <option value="quarter">Quarter</option><option value="year">Year</option>
          </select><button id="run">Run</button>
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
            intervalInput: document.querySelector('#interval'),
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

    def test_calendar_intervals_respect_boundaries_and_invalidate_previous_result(self):
        self.page.evaluate("""() => {
          window.snapshot.records = [
            '2023-12-31T23:30:00Z', '2024-01-01T00:00:00Z',
            '2024-03-31T23:00:00Z', '2024-04-01T00:00:00Z',
            '2025-01-01T00:00:00Z'
          ].map(incident_date => ({incident_date}));
        }""")
        self.page.locator("#offset").fill("0")
        expected = {
            "hour": ["2023-12-31 23:00\t1", "2024-01-01 00:00\t1",
                     "2024-03-31 23:00\t1", "2024-04-01 00:00\t1", "2025-01-01 00:00\t1"],
            "day": ["2023-12-31\t1", "2024-01-01\t1", "2024-03-31\t1",
                    "2024-04-01\t1", "2025-01-01\t1"],
            "week": ["2023-12-25\t1", "2024-01-01\t1", "2024-03-25\t1",
                     "2024-04-01\t1", "2024-12-30\t1"],
            "month": ["2023-12\t1", "2024-01\t1", "2024-03\t1", "2024-04\t1", "2025-01\t1"],
            "quarter": ["2023-Q4\t1", "2024-Q1\t2", "2024-Q2\t1", "2025-Q1\t1"],
            "year": ["2023\t1", "2024\t3", "2025\t1"]
        }
        for interval, rows in expected.items():
            with self.subTest(interval=interval):
                self.page.locator("#interval").select_option(interval)
                self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
                self.page.locator("#run").click()
                self.assertEqual(self.page.locator("#timeline tbody tr").all_inner_texts(), rows)
                self.assertEqual(self.page.evaluate("window.workflow.getReport().interval"), interval)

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

    def test_grid_intensity_preserves_counts_and_contrast_in_both_themes(self):
        self.page.evaluate("""async () => {
          const sheet = document.createElement('link');
          sheet.rel = 'stylesheet'; sheet.href = '/styles.css';
          await new Promise((resolve, reject) => {
            sheet.onload = resolve; sheet.onerror = reject; document.head.append(sheet);
          });
          window.snapshot.records = [0, 1, 2, 3].flatMap(hour =>
            Array.from({length: hour + 1}, () =>
              ({incident_date:`2024-01-01T0${hour}:00:00Z`})));
        }""")
        self.page.locator("#offset").fill("0")
        self.page.locator("#run").click()
        self.assertIn("peak of 4 incidents per cell", self.page.locator("#grid").inner_text())
        self.assertEqual(self.page.locator("#grid .temporal-legend span").all_inner_texts(),
                         ["≤25%", ">25–50%", ">50–75%", ">75–100%"])
        self.assertEqual(self.page.locator("#grid tbody td").count(), 168)
        for index in range(4):
            cell = self.page.locator("#grid tbody td").nth(index)
            self.assertEqual(cell.inner_text(), str(index + 1))
            self.assertIn(f"temporal-count-level-{index + 1}", cell.get_attribute("class"))
        for theme in ("calcite-mode-light", "calcite-mode-dark"):
            ratios = self.page.evaluate("""theme => {
              document.documentElement.className = theme;
              const lum = rgb => {
                const values = rgb.match(/\\d+/g).slice(0, 3).map(Number).map(value => {
                  value /= 255;
                  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
                });
                return values[0] * 0.2126 + values[1] * 0.7152 + values[2] * 0.0722;
              };
              return [...document.querySelectorAll('#grid tbody td')].slice(0, 4).map(cell => {
                const style = getComputedStyle(cell);
                const a = lum(style.color), b = lum(style.backgroundColor);
                return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
              });
            }""", theme)
            self.assertTrue(all(ratio >= 4.5 for ratio in ratios), (theme, ratios))
        self.page.evaluate("window.snapshot.records = [{incident_date:null}]")
        self.page.locator("#run").click()
        self.assertIn("no intensity shading", self.page.locator("#grid").inner_text())
        self.assertEqual(self.page.locator("#grid td[class]").count(), 0)

    def test_timeline_caps_display_but_counts_all_records(self):
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 400}, (_, i) => ({
            incident_date: new Date(Date.UTC(2020, 0, 1 + i)).toISOString()
          }));
        }""")
        self.page.locator("#run").click()
        self.assertEqual(self.page.locator("#timeline tbody tr").count(), 366)
        self.assertIn("first 366 of 400 periods", self.page.locator("#timeline caption").inner_text())
        self.assertEqual(self.page.evaluate("""() =>
          window.workflow.getReport().profile.counts.reduce((sum, bin) => sum + bin.count, 0)"""), 400)
        self.page.evaluate("window.snapshot.records = Array(10001).fill({incident_date:null})")
        self.page.locator("#run").click()
        self.assertIn("at most 10,000", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#grid tbody td").count(), 0)
