import functools
import http.server
import json
import pathlib
import random
import sys
import threading
import unittest
from decimal import Decimal

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from spatial_grid_aggregation import spatial_grid_aggregation


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalSyntheticGridTests(unittest.TestCase):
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
        self.page.route("**/*", lambda route: route.continue_()
                        if route.request.url.startswith(
                            f"http://127.0.0.1:{self.server.server_port}/")
                        else route.abort())
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_local_synthetic_grid.py")
        self.page.evaluate("""async () => {
          window.grid = (await import('/local-synthetic-grid.js')).localSyntheticGrid;
        }""")

    def tearDown(self):
        self.page.close()

    def grid(self, text, **options):
        return self.page.evaluate(
            "([text, options]) => grid(text, options)",
            [text, {"synthetic": True, **options}])

    def outcomes(self, cases):
        return self.page.evaluate("""cases => cases.map(([text, options]) => {
          try { grid(text, options); return false; } catch (error) { return !!error.message; }
        })""", cases)

    def test_hand_calculated_half_open_negative_and_origin(self):
        text = ('[{"x_m":-4.5,"y_m":2},{"x_m":-4.5,"y_m":2},'
                '{"x_m":5.5,"y_m":12},{"x_m":-4.5001,"y_m":1.9999},'
                '{"x_m":15.5,"y_m":-8}]')
        result = self.grid(text, cellSizeM=10, originXM=5.5, originYM=2)
        self.assertEqual(result["cells"], [
            {"column_index": -2, "row_index": -1, "count": 1,
             "bounds": {"min_x_m": -14.5, "min_y_m": -8, "max_x_m": -4.5, "max_y_m": 2}},
            {"column_index": -1, "row_index": 0, "count": 2,
             "bounds": {"min_x_m": -4.5, "min_y_m": 2, "max_x_m": 5.5, "max_y_m": 12}},
            {"column_index": 0, "row_index": 1, "count": 1,
             "bounds": {"min_x_m": 5.5, "min_y_m": 12, "max_x_m": 15.5, "max_y_m": 22}},
            {"column_index": 1, "row_index": -1, "count": 1,
             "bounds": {"min_x_m": 15.5, "min_y_m": -8, "max_x_m": 25.5, "max_y_m": 2}},
        ])
        self.assertEqual((result["total_points"], result["aggregated_points"],
                          result["cell_count"]), (5, 5, 4))
        self.assertTrue(result["synthetic_only"])
        for phrase in ("not verified", "exact decimal arithmetic", "numeric outputs",
                       "rounded JavaScript Numbers", "hot spots", "rates",
                       "geographic coverage", "vendor-equivalent"):
            self.assertIn(phrase, result["limitations"])
        self.assertEqual(self.grid("[]")["cells"], [])

    def test_exact_decimal_boundaries_and_extreme_indices(self):
        text = ('[{"x_m":0.2999999999999999999999999999999,"y_m":0},'
                '{"x_m":0.3,"y_m":0},{"x_m":-0.3,"y_m":0},'
                '{"x_m":-0.3000000000000000000000000000001,"y_m":0}]')
        result = self.grid(text, cellSizeM=0.1)
        self.assertEqual([(c["column_index"], c["count"]) for c in result["cells"]],
                         [(-4, 1), (-3, 1), (2, 1), (3, 1)])
        self.assertEqual(result["cells"][0]["bounds"]["min_x_m"], -0.4)
        result = self.grid('[{"x_m":-1000000000,"y_m":1000000000}]',
                           cellSizeM=0.001, originXM=1000000000,
                           originYM=-1000000000)
        cell = result["cells"][0]
        self.assertEqual((cell["column_index"], cell["row_index"]),
                         (-2_000_000_000_000, 2_000_000_000_000))
        self.assertEqual(cell["bounds"], {
            "min_x_m": -1000000000, "min_y_m": 1000000000,
            "max_x_m": -999999999.999, "max_y_m": 1000000000.001})

    def test_declaration_malformed_limits_and_atomic_failure(self):
        invalid = [
            None, [], "", "{}", "null", "[", "[NaN]", "[Infinity]",
            '[{"x_m":1,"x_m":2,"y_m":0}]',
            '[{"x_m":1,"\\u0078_m":2,"y_m":0}]',
            '[{"x_m":0,"y_m":0,"extra":{"a":1,"a":2}}]',
            "[null]", "[1]", '[{"x_m":0}]', '[{"y_m":0}]',
            '[{"x_m":"1","y_m":0}]', '[{"x_m":true,"y_m":0}]',
            '[{"x_m":0,"y_m":false}]', '[{"x_m":0,"y_m":1e1001}]',
            '[{"x_m":1e-999999999,"y_m":0}]',
            '[{"x_m":1000000000.00000000000000000001,"y_m":0}]',
            '[{"x_m":' + "9" * 65 + ',"y_m":0}]',
            '[{"x_m":0.' + "1" * 32 + "e" + "0" * 31 + ',"y_m":0}]',
            '[{"x_m":1e' + "9" * 100_000 + ',"y_m":0}]',
            '[{"x_m":' + "9" * 100_000 + ',"y_m":0}]',
            '[{"x_m":0,"y_m":0,"unused":1e65}]',
            '[{"x_m":0,"y_m":0}, {"x_m":0}]',
            " " * 1_000_001, json.dumps([{"x_m": 0, "y_m": 0}] * 10_001),
        ]
        cases = [[text, {"synthetic": True}] for text in invalid]
        cases += [["[]", option] for option in ({}, {"synthetic": False},
                  {"synthetic": 1}, {"synthetic": "true"}, None)]
        for value in (None, "10", True, 0, -1, 0.0009, 1_000_000_001):
            cases.append(["[]", {"synthetic": True, "cellSizeM": value}])
        for name, value in (("originXM", True), ("originYM", 1_000_000_001),
                            ("originXM", -1_000_000_001)):
            cases.append(["[]", {"synthetic": True, name: value}])
        self.assertEqual(self.outcomes(cases), [True] * len(cases))
        nonfinite = self.page.evaluate("""() => [NaN, Infinity, -Infinity].map(value => {
          try { grid('[]', {synthetic:true, cellSizeM:value}); return false; }
          catch (error) { return true; }
        })""")
        self.assertEqual(nonfinite, [True, True, True])
        result = self.grid(json.dumps([{"x_m": 0, "y_m": 0}] * 10_000))
        self.assertEqual((result["aggregated_points"], result["cells"][0]["count"]),
                         (10_000, 10_000))
        self.assertEqual(self.grid(" " * 999_998 + "[]")["total_points"], 0)
        unchanged = self.page.evaluate("""() => {
          const options = Object.freeze({synthetic:true, cellSizeM:10, originXM:2});
          const input = '[{"x_m":0,"y_m":0},{"x_m":0}]';
          const before = JSON.stringify(options);
          let output = 'not returned';
          try { output = grid(input, options); } catch (_) {}
          const result = grid('[]', options);
          return [before === JSON.stringify(options), input, output, result.total_points];
        }""")
        self.assertEqual(unchanged, [True, '[{"x_m":0,"y_m":0},{"x_m":0}]',
                                     "not returned", 0])

    def test_differential_against_python_prototype(self):
        rng = random.Random(574)
        fixtures = [
            ("[]", 1000, 0, 0),
            ('[{"x_m":1e-64,"y_m":-1e-64},{"x_m":0,"y_m":0}]', 0.001, 0, 0),
            ('[{"x_m":0.3,"y_m":-0.3},{"x_m":0.299999999999999999,"y_m":-0.300000000000000001}]',
             0.1, 0, 0),
        ]
        for size, x_origin, y_origin in ((0.1, 0.2, -0.3), (0.001, -1, 1),
                                          (10, 5.5, 2), (1000000000, 0, 0)):
            points = []
            for _ in range(120):
                x = Decimal(rng.randrange(-100000, 100001)) / 1000
                y = Decimal(rng.randrange(-100000, 100001)) / 1000
                points.append('{"x_m":%s,"y_m":%s}' % (x, y))
            fixtures.append(("[" + ",".join(points) + "]", size, x_origin, y_origin))
        for text, size, x_origin, y_origin in fixtures:
            with self.subTest(size=size, x_origin=x_origin, y_origin=y_origin):
                expected = spatial_grid_aggregation(text, size, x_origin, y_origin)
                actual = self.grid(text, cellSizeM=size, originXM=x_origin, originYM=y_origin)
                actual.pop("synthetic_only")
                actual.pop("limitations")
                self.assertEqual(actual, expected)

    def test_differential_decimal_and_json_rejection(self):
        samples = [
            '[{"x_m":0e+64,"y_m":0e-64}]',
            '[{"x_m":1e' + "0" * 60 + '0,"y_m":0}]',
            '[{"x_m":1e-64,"y_m":-1e-64}]',
            '[{"x_m":0.' + "0" * 62 + '1,"y_m":0}]',
            '[{"x_m":0.' + "0" * 63 + '1,"y_m":0}]',
            '[{"x_m":1e65,"y_m":0}]',
            '[{"x_m":1e-65,"y_m":0}]',
            '[{"x_m":' + "9" * 64 + ',"y_m":0}]',
            '[{"x_m":' + "9" * 65 + ',"y_m":0}]',
            '[{"x_m":0,"y_m":0,"nested":[1e-65]}]',
            '[{"x_m":0,"y_m":0,"nested":{"a":1,"\\u0061":2}}]',
            '[{"x_m":0,"y_m":0,}]', '[{"x_m":01,"y_m":0}]',
            '[{"x_m":0,"y_m":0}] trailing',
        ]
        browser_errors = self.outcomes([[sample, {"synthetic": True}] for sample in samples])
        for sample, browser_error in zip(samples, browser_errors):
            with self.subTest(sample=sample):
                try:
                    expected = spatial_grid_aggregation(sample)
                except ValueError:
                    self.assertTrue(browser_error)
                else:
                    self.assertFalse(browser_error)
                    actual = self.grid(sample)
                    actual.pop("synthetic_only")
                    actual.pop("limitations")
                    self.assertEqual(actual, expected)

    def test_escaped_keys_and_prototype_named_metadata_are_safe(self):
        result = self.page.evaluate(r"""() => {
          const text = '[{"\\u0078_m":0,"y_m":0,"__proto__":{"polluted":true}}]';
          const result = grid(text, {synthetic:true});
          return {count:result.aggregated_points, polluted:({}).polluted === true};
        }""")
        self.assertEqual(result, {"count": 1, "polluted": False})


if __name__ == "__main__":
    unittest.main()
