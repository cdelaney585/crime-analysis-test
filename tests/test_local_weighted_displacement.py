import functools
import http.server
import pathlib
import random
import sys
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from weighted_displacement import weighted_displacement


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalWeightedDisplacementTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_local_weighted_displacement.py")
        self.page.evaluate("""async () => {
          window.calculate = (await import('/local-weighted-displacement.js')).localWeightedDisplacement;
        }""")

    def tearDown(self):
        self.page.close()

    def calculate(self, args):
        return self.page.evaluate("(args) => calculate(...args)", args)

    def test_independent_hand_calculated_examples_and_limitations(self):
        cases = [
            ([[30, 20], [10, 12], [30, 25], 2, 2],
             (-10, 2, -5, -5, 7, 2, 1)),
            ([[40, 20], [10, 14], [30, 30], 2, 2],
             (-20, 4, 0, -20, 4, -16, -8)),
            ([[9, 8], [5, 6], [7, 7], 3, 3],
             (-1, 1, 0, -1, 1, 0, 0)),
            ([[0, 1], [0, 0], [0, 0], 3, 3],
             (1, 0, 0, 1, 0, 1, 1 / 3)),
        ]
        keys = ("intervention_change", "buffer_change", "comparison_change",
                "local_difference", "buffer_difference", "wdd", "wdd_per_exposure_unit")
        for args, expected in cases:
            with self.subTest(args=args):
                result = self.calculate(args)
                self.assertEqual(tuple(result[k] for k in keys), expected)
                self.assertEqual(result["exposure"], args[3])
                self.assertEqual(result["wdd_per_exposure_unit_exact"],
                                 {"numerator": expected[5], "denominator": args[3]})
                limitations = " ".join(result["limitations"]).lower()
                for phrase in ("synthetic", "disjoint", "suitable", "absolute change",
                               "significance", "causal", "coverage", "vendor",
                               "membership", "same unit", "floating-point"):
                    self.assertIn(phrase, limitations)

    def test_boundaries_and_exact_integer_arithmetic(self):
        maximum = 1_000_000_000
        cases = [
            ([[0, maximum], [0, maximum], [maximum, 0], 1, 1], 4_000_000_000),
            ([[maximum, 0], [maximum, 0], [0, maximum], maximum, maximum], -4_000_000_000),
            ([[0, 0], [0, 0], [0, 0], maximum, maximum], 0),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                result = self.calculate(args)
                self.assertEqual(result["wdd"], expected)
                self.assertEqual(result["wdd_per_exposure_unit_exact"],
                                 {"numerator": expected, "denominator": args[3]})
                self.assertEqual(result["wdd_per_exposure_unit"], expected / args[3])

    def test_invalid_inputs_fail_closed(self):
        failures = self.page.evaluate("""() => {
          const invalidCounts = [
            null, undefined, '12', {}, [], [1], [1, 2, 3],
            [-1, 1], [1, -1], [true, 1], [1, false], [1.5, 1],
            ['1', 1], [null, 1], [undefined, 1], [NaN, 1], [Infinity, 1],
            [1000000001, 1], [1, 1000000001], new Array(2),
            new Int32Array([1, 2])
          ];
          const invalidExposure = [0, -1, true, '1', null, undefined, 1.5,
                                   NaN, Infinity, 1000000001];
          const cases = [];
          for (let area = 0; area < 3; area++) {
            for (const counts of invalidCounts) {
              const args = [[1, 2], [1, 2], [1, 2], 1, 1];
              args[area] = counts;
              cases.push(args);
            }
          }
          for (const value of invalidExposure) {
            cases.push([[1, 2], [1, 2], [1, 2], value, 1]);
            cases.push([[1, 2], [1, 2], [1, 2], 1, value]);
          }
          cases.push([[1, 2], [1, 2], [1, 2], 1, 2]);
          return cases.map(args => {
            try { calculate(...args); return false; }
            catch (error) { return error instanceof Error && !!error.message; }
          });
        }""")
        self.assertTrue(all(failures), failures)
        self.assertGreater(len(failures), 75)

    def test_reconciles_with_python_prototype_for_synthetic_cases(self):
        rng = random.Random(83041)
        cases = [
            [[0, 1_000_000_000], [0, 1_000_000_000],
             [1_000_000_000, 0], 1, 1],
            [[1, 0], [0, 0], [0, 0], 3, 3],
        ]
        for _ in range(250):
            areas = [[rng.randrange(1_000_000_001) for _ in range(2)]
                     for _ in range(3)]
            exposure = rng.randrange(1, 1_000_000_001)
            cases.append([*areas, exposure, exposure])
        actual = self.page.evaluate("(cases) => cases.map(args => calculate(...args))", cases)
        for args, result in zip(cases, actual):
            with self.subTest(args=args):
                expected = weighted_displacement(*args)
                self.assertEqual({key: result[key] for key in expected}, expected)
                self.assertEqual(result["wdd_per_exposure_unit_exact"],
                                 {"numerator": expected["wdd"], "denominator": args[3]})


if __name__ == "__main__":
    unittest.main()
