import functools
import http.server
import json
import math
import pathlib
import random
import sys
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
import series_candidates as reference


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalSeriesCandidatesTests(unittest.TestCase):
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
        self.page.route(
            "**/*",
            lambda route: route.continue_()
            if route.request.url.startswith(
                f"http://127.0.0.1:{self.server.server_port}/")
            else route.abort())
        self.page.goto(
            f"http://127.0.0.1:{self.server.server_port}/tests/test_local_series_candidates.py")
        self.page.evaluate("""async () => {
          window.seriesCandidates =
            (await import('/local-series-candidates.js')).localSeriesCandidates;
        }""")

    def tearDown(self):
        self.page.close()

    def calculate(self, text, **options):
        return self.page.evaluate(
            "([text, options]) => seriesCandidates(text, options)",
            [text, {"synthetic": True, "maxTimeSeconds": 10,
                    "maxDistanceMeters": 5, "maxRecords": 250, **options}])

    def outcomes(self, cases):
        return self.page.evaluate("""cases => cases.map(([text, options]) => {
          try { seriesCandidates(text, options); return false; }
          catch (error) { return !!error.message; }
        })""", cases)

    def test_inclusive_thresholds_negative_pairs_order_and_singletons(self):
        records = [
            {"source_record_id": "a", "timestamp": "2024-01-01T00:00:00Z", "x": 0, "y": 0},
            {"source_record_id": "b", "timestamp": "2024-01-01T00:00:10Z", "x": 5, "y": 0},
            {"source_record_id": "far", "timestamp": "2024-01-01T00:00:10Z", "x": 9, "y": 4.0001},
            {"source_record_id": "late", "timestamp": "2024-01-01T00:00:10.000001Z", "x": -5, "y": 0},
            {"source_record_id": "alone", "timestamp": "2024-01-01T00:00:00Z", "x": 100, "y": 100},
        ]
        result = self.calculate(json.dumps(records, separators=(",", ":")))
        self.assertEqual(result["pairs"], [{
            "left_input_index": 0, "right_input_index": 1,
            "left_source_record_id": "a", "right_source_record_id": "b",
            "elapsed_seconds": 10, "distance_meters": 5
        }])
        self.assertEqual(result["candidate_groups"], [{
            "candidate_group_index": 0, "source_record_ids": ["a", "b"],
            "member_count": 2, "qualifying_pair_count": 1
        }])
        self.assertEqual(result["unmatched_singletons"], ["far", "late", "alone"])
        self.assertEqual(result["input_counts"], {
            "records": 5, "qualifying_pairs": 1, "candidate_groups": 1,
            "unmatched_singletons": 3
        })

    def test_microsecond_time_and_transitive_components(self):
        records = [
            {"source_record_id": "a", "timestamp": "2024-01-01T00:00:00.000000Z", "x": 0, "y": 0},
            {"source_record_id": "b", "timestamp": "2024-01-01T00:00:00.000001Z", "x": 4, "y": 0},
            {"source_record_id": "c", "timestamp": "2024-01-01T00:00:00.000002Z", "x": 8, "y": 0},
        ]
        result = self.calculate(
            json.dumps(records, separators=(",", ":")),
            maxTimeSeconds=0.000001, maxDistanceMeters=4)
        self.assertEqual(
            [(pair["left_source_record_id"], pair["right_source_record_id"])
             for pair in result["pairs"]],
            [("a", "b"), ("b", "c")])
        self.assertEqual(result["candidate_groups"][0]["source_record_ids"],
                         ["a", "b", "c"])
        self.assertEqual(result["candidate_groups"][0]["qualifying_pair_count"], 2)
        self.assertTrue(any("millisecond precision" in warning
                            for warning in result["warnings"]))
        self.assertTrue(any("not directly similar" in warning
                            for warning in result["warnings"]))

    def test_match_reference_for_supported_hand_calculated_fixture(self):
        records = [
            {"source_record_id": "source-z", "timestamp": "2024-01-01T00:00:00.123456Z", "x": 0, "y": 0},
            {"source_record_id": "source-a", "timestamp": "2024-01-01T00:00:01.123456Z", "x": 1, "y": 0},
            {"source_record_id": "isolated", "timestamp": "2024-01-01T00:01:00Z", "x": 100, "y": 0},
        ]
        text = json.dumps(records, separators=(",", ":"))
        actual = self.calculate(text, maxTimeSeconds=2, maxDistanceMeters=1)
        expected = reference.series_candidates(
            text, 2, 1, synthetic_data=True)
        for key in ("pairs", "candidate_groups", "unmatched_singletons", "input_counts"):
            self.assertEqual(actual[key], expected[key])

    def test_deterministic_fixture_matches_reference_across_components(self):
        rng = random.Random(574)
        records = [
            {
                "source_record_id": f"syn-{index}",
                "timestamp": f"2024-01-01T00:{rng.randrange(5):02d}:{rng.randrange(60):02d}Z",
                "x": rng.randrange(-20, 21),
                "y": rng.randrange(-20, 21),
            }
            for index in range(24)
        ]
        text = json.dumps(records, separators=(",", ":"))
        actual = self.calculate(
            text, maxTimeSeconds=75, maxDistanceMeters=11)
        expected = reference.series_candidates(
            text, 75, 11, synthetic_data=True)
        for key in ("candidate_groups", "unmatched_singletons", "input_counts"):
            self.assertEqual(actual[key], expected[key])
        self.assertEqual(len(actual["pairs"]), len(expected["pairs"]))
        for actual_pair, expected_pair in zip(actual["pairs"], expected["pairs"]):
            for key in actual_pair:
                if key == "distance_meters":
                    self.assertTrue(math.isclose(
                        actual_pair[key], expected_pair[key],
                        rel_tol=0, abs_tol=1e-12))
                else:
                    self.assertEqual(actual_pair[key], expected_pair[key])
        self.assertEqual(self.calculate("[]", maxRecords=0)["input_counts"], {
            "records": 0, "qualifying_pairs": 0, "candidate_groups": 0,
            "unmatched_singletons": 0
        })

    def test_invalid_json_records_declarations_limits_and_resource_caps(self):
        valid = {"source_record_id": "syn-a", "timestamp": "2024-01-01T00:00:00Z", "x": 0, "y": 0}
        invalid_text = [
            None, "", "{}", "[", "[NaN]",
            '[{"source_record_id":"x","source_record_id":"y","timestamp":"2024-01-01T00:00:00Z","x":0,"y":0}]',
            '[{"source_record_id":"x","timestamp":"2024-01-01T00:00:00Z","x":0,"\\u0078":1,"y":0}]',
        ]
        cases = [[text, {"synthetic": True, "maxTimeSeconds": 1,
                         "maxDistanceMeters": 1, "maxRecords": 10}]
                 for text in invalid_text]
        for records in (
            [None], [1], [{key: value for key, value in valid.items() if key != "x"}],
            [dict(valid, extra=1)], [dict(valid, source_record_id=" padded ")],
            [dict(valid, source_record_id="bad\nid")],
            [dict(valid, timestamp="2024-01-01T00:00:00+00:00")],
            [dict(valid, timestamp="2024-02-30T00:00:00Z")],
            [dict(valid, timestamp="2024-01-01T00:00:00.1234567Z")],
            [dict(valid, x=True)], [dict(valid, x=1_000_000_001)],
            [valid, dict(valid)],
        ):
            cases.append([json.dumps(records), {
                "synthetic": True, "maxTimeSeconds": 1,
                "maxDistanceMeters": 1, "maxRecords": 10
            }])
        for options in (
            {}, {"synthetic": False, "maxTimeSeconds": 1, "maxDistanceMeters": 1, "maxRecords": 1},
            {"synthetic": 1, "maxTimeSeconds": 1, "maxDistanceMeters": 1, "maxRecords": 1},
            {"synthetic": True}, {"synthetic": True, "maxTimeSeconds": 1, "maxDistanceMeters": 1},
            {"synthetic": True, "maxTimeSeconds": 0, "maxDistanceMeters": 1, "maxRecords": 1},
            {"synthetic": True, "maxTimeSeconds": 1, "maxDistanceMeters": 100001, "maxRecords": 1},
            {"synthetic": True, "maxTimeSeconds": 1, "maxDistanceMeters": 1, "maxRecords": 251},
            {"synthetic": True, "maxTimeSeconds": 1, "maxDistanceMeters": 1, "maxRecords": 1.5},
        ):
            cases.append(["[]", options])
        cases.append([json.dumps([valid, valid]), {
            "synthetic": True, "maxTimeSeconds": 1,
            "maxDistanceMeters": 1, "maxRecords": 1
        }])
        self.assertEqual(self.outcomes(cases), [True] * len(cases))
        too_long = " " * 262145
        self.assertTrue(self.outcomes([[too_long, {
            "synthetic": True, "maxTimeSeconds": 1,
            "maxDistanceMeters": 1, "maxRecords": 0
        }]])[0])

    def test_determinism_and_result_limitations(self):
        text = '[{"source_record_id":"z","timestamp":"2024-01-01T00:00:00Z","x":0,"y":0},{"source_record_id":"a","timestamp":"2024-01-01T00:00:00Z","x":1,"y":0}]'
        first = self.calculate(text)
        self.assertEqual(first, self.calculate(text))
        self.assertEqual(first["candidate_groups"][0]["source_record_ids"], ["z", "a"])
        for phrase in ("not verified", "millisecond precision",
                       "binary floating-point", "identity resolution",
                       "statistical significance", "prediction",
                       "validated series detection", "vendor equivalence"):
            self.assertTrue(any(phrase.lower() in text.lower()
                                for text in first["warnings"] + [
                                    first["scope"], first["interpretation"],
                                    first["numeric_precision"]
                                ]))

    def test_dense_result_over_output_limit_fails_without_partial_output(self):
        error = self.page.evaluate("""() => {
          const records = Array.from({length: 250}, (_, index) => ({
            source_record_id: `synthetic-${index}`,
            timestamp: '2024-01-01T00:00:00Z', x: 0, y: 0
          }));
          try {
            seriesCandidates(JSON.stringify(records), {
              synthetic: true, maxTimeSeconds: 1, maxDistanceMeters: 1, maxRecords: 250
            });
            return null;
          } catch (error) {
            return error.message;
          }
        }""")
        self.assertIn("output exceeds the character limit; no partial result", error)


if __name__ == "__main__":
    unittest.main()
