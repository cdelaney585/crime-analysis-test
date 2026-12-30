import functools
import http.server
import math
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalCountStatisticsTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_local_count_statistics.py")
        self.page.evaluate("""async () => {
          window.calculate = (await import('/local-count-statistics.js')).localCountStatistics;
        }""")

    def tearDown(self):
        self.page.close()

    def test_statistics_and_input_accounting(self):
        result = self.page.evaluate("""() => calculate([
          ...[1, 2, 3, 4, null, '', '2', false, -1, 1.5, 1000000001]
            .map(victim_count => ({victim_count})), {}, null
        ], 'victim_count')""")
        self.assertEqual((result["valid_count"], result["missing_count"],
                          result["invalid_count"]), (4, 3, 6))
        metrics = result["metrics"]
        expected = {"sum": 10, "minimum": 1, "maximum": 4, "range": 3,
                    "mean": 2.5, "median": 2.5, "first_quartile": 1.75,
                    "third_quartile": 3.25, "interquartile_range": 1.5,
                    "sample_variance": 5 / 3, "sample_standard_deviation": math.sqrt(5 / 3)}
        for key, value in expected.items():
            with self.subTest(key=key):
                self.assertAlmostEqual(metrics[key], value)

    def test_empty_singleton_constant_and_bounded_extremes(self):
        result = self.page.evaluate("""() => ({
          empty: calculate([], 'suspect_count'),
          one: calculate([{suspect_count:0}], 'suspect_count'),
          same: calculate([{suspect_count:1000000000}, {suspect_count:1000000000}], 'suspect_count'),
          extreme: calculate(Array.from({length:10000}, (_, i) =>
            ({suspect_count:i % 2 ? 1000000000 : 0})), 'suspect_count')
        })""")
        self.assertTrue(all(value is None for value in result["empty"]["metrics"].values()))
        self.assertIsNone(result["one"]["metrics"]["sample_variance"])
        self.assertEqual(result["same"]["metrics"]["sample_variance"], 0)
        self.assertEqual(result["extreme"]["metrics"]["sum"], 5_000_000_000_000)
        self.assertEqual(result["extreme"]["metrics"]["mean"], 500_000_000)
        self.assertAlmostEqual(result["extreme"]["metrics"]["sample_variance"],
                               10_000 * 500_000_000 ** 2 / 9_999, delta=1000)

    def test_invalid_requests_fail_without_results(self):
        errors = self.page.evaluate("""() => {
          const cases = [[null, 'victim_count'], [[], 'other'], [[], '__proto__'],
            [Array.from({length:10001}, () => ({})), 'victim_count']];
          return cases.map(([records, field]) => {
            try { calculate(records, field); return false; } catch (error) { return !!error.message; }
          });
        }""")
        self.assertEqual(errors, [True] * 4)


if __name__ == "__main__":
    unittest.main()
