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


class LocalDailyTrendTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_local_daily_trend.py")
        self.page.evaluate("""async () => {
          window.trend = (await import('/local-daily-trend.js')).localDailyTrend;
          window.snapshot = records => ({
            status:'ready', incomplete:false, mapping:{incidentDate:'event_date'}, records
          });
        }""")

    def tearDown(self):
        self.page.close()

    def test_utc_boundaries_offsets_and_all_record_categories(self):
        result = self.page.evaluate("""() => trend(snapshot([
          '2024-02-28T23:59:59.999999Z', '2024-02-29T00:00:00Z',
          '2024-03-01T00:59:59.999999+01:00', '2024-03-01T00:00:00Z',
          '2024-03-02T00:00:00Z', '2024-03-01T23:00:00-01:00',
          null, '', ' \\t', '2024-02-30T00:00:00Z',
          '2024-03-01', '2024-03-01T00:00:00', 1709251200000
        ].map(incident_date => ({incident_date})).concat([{}])),
          '2024-02-29', '2024-03-01')""")
        self.assertEqual(result["bins"], [
            {"date": "2024-02-29", "count": 2},
            {"date": "2024-03-01", "count": 1},
        ])
        self.assertEqual(result["summary"], {
            "total_records": 14, "in_range": 3, "outside_range": 3,
            "missing_timestamps": 4, "invalid_timestamps": 4,
        })
        self.assertEqual(result["slope_incidents_per_day_per_day"], -1)
        for phrase in ("zero count does not establish true absence",
                       "coverage completeness cannot be verified",
                       "not a forecast", "normalized applied records"):
            self.assertIn(phrase, result["interpretation"])

    def test_zero_days_and_independently_calculated_slope(self):
        result = self.page.evaluate("""() => {
          const counts = [2, 0, 1, 5];
          const records = counts.flatMap((count, i) => Array.from({length:count}, () =>
            ({incident_date:`2024-01-0${i + 1}T12:00:00Z`})));
          return trend(snapshot(records), '2024-01-01', '2024-01-04');
        }""")
        self.assertEqual([b["count"] for b in result["bins"]], [2, 0, 1, 5])
        # With x = 0,1,2,3 and mean x = 1.5: covariance sum 5 / x squared sum 5.
        self.assertEqual(result["slope_incidents_per_day_per_day"], 1)
        self.assertEqual(result["summary"]["in_range"], 8)

    def test_empty_one_day_and_year_extremes(self):
        result = self.page.evaluate("""() => ({
          one: trend(snapshot([]), '2024-02-29', '2024-02-29'),
          earliest: trend(snapshot([{incident_date:'0001-01-01T00:00:00Z'}]),
            '0001-01-01', '0001-01-01'),
          latest: trend(snapshot([{incident_date:'9999-12-31T23:59:59.999999Z'}]),
            '9999-12-30', '9999-12-31')
        })""")
        self.assertEqual(result["one"]["bins"], [{"date": "2024-02-29", "count": 0}])
        self.assertIsNone(result["one"]["slope_incidents_per_day_per_day"])
        self.assertEqual(result["earliest"]["summary"]["in_range"], 1)
        self.assertEqual([b["count"] for b in result["latest"]["bins"]], [0, 1])
        self.assertEqual(result["latest"]["slope_incidents_per_day_per_day"], 1)

    def test_date_validation_and_inclusive_cap(self):
        result = self.page.evaluate("""() => {
          const invalid = [
            ['', '2024-01-01'], ['2024-02-30', '2024-03-01'],
            ['2023-02-29', '2023-03-01'], ['0000-01-01', '0000-01-01'],
            ['2024-1-01', '2024-01-02'], ['2024-01-01 ', '2024-01-02'],
            ['2024-01-01T00:00:00Z', '2024-01-02'],
            ['2024-01-02', '2024-01-01'], ['2024-01-01', '2025-01-01']
          ];
          return {
            rejected: invalid.map(([a,b]) => {
              try { trend(snapshot([]), a, b); return false; } catch { return true; }
            }),
            allowed: trend(snapshot([]), '2024-01-01', '2024-12-31')
          };
        }""")
        self.assertEqual(result["rejected"], [True] * 9)
        self.assertEqual(len(result["allowed"]["bins"]), 366)
        self.assertEqual(result["allowed"]["bins"][-1]["date"], "2024-12-31")
        self.assertEqual(result["allowed"]["slope_incidents_per_day_per_day"], 0)

    def test_record_cap_and_snapshot_validation(self):
        result = self.page.evaluate("""() => {
          const complete = snapshot(Array.from({length:10000}, () => ({incident_date:null})));
          const bad = [
            null, {...complete, status:'loading'}, {...complete, incomplete:true},
            {...complete, incomplete:undefined}, {...complete, records:null},
            {...complete, mapping:{}}, snapshot(Array(10001).fill({})),
            snapshot([null]), snapshot([[]]), snapshot(Array(1))
          ];
          return {
            rejected: bad.map(value => {
              try { trend(value, '2024-01-01', '2024-01-01'); return false; }
              catch { return true; }
            }),
            allowed: trend(complete, '2024-01-01', '2024-01-01').summary
          };
        }""")
        self.assertEqual(result["rejected"], [True] * 10)
        self.assertEqual(result["allowed"]["total_records"], 10000)
        self.assertEqual(result["allowed"]["missing_timestamps"], 10000)


if __name__ == "__main__":
    unittest.main()
