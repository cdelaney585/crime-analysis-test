import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from response_time_summary import response_time_summary, response_time_summary_json


def run(records):
    return response_time_summary(json.dumps(records))


class ResponseTimeSummaryTests(unittest.TestCase):
    def test_known_statistics_and_offset_conversion(self):
        records = [
            {"call_received": "2024-01-01T23:59:00Z",
             "unit_dispatched": "2024-01-02T01:00:00+01:00",
             "unit_arrived": "2024-01-01T19:01:00-05:00"},
            {"call_received": "2024-01-02T00:00:00Z",
             "unit_dispatched": "2024-01-02T00:00:30Z",
             "unit_arrived": "2024-01-02T00:03:00Z"},
            {"call_received": "2024-01-02T00:00:00Z",
             "unit_dispatched": "2024-01-02T00:00:00Z",
             "unit_arrived": "2024-01-02T00:00:00Z"},
            {"call_received": "2024-01-02T00:00:00.000000Z",
             "unit_dispatched": "2024-01-02T00:00:00.000001Z",
             "unit_arrived": "2024-01-02T00:01:00.000001Z"},
        ]
        result = run(records)
        self.assertEqual(result["total_records"], 4)
        interval = result["intervals"]["call_to_arrival"]
        self.assertEqual(interval["counts"], {
            "valid": 4, "missing": 0, "invalid": 0, "negative": 0, "over_limit": 0})
        self.assertEqual(interval["statistics"], {
            "minimum_seconds": 0.0, "maximum_seconds": 180.0,
            "mean_seconds": 90.00000025, "median_seconds": 90.0000005,
            "p90_seconds": 180.0})
        self.assertEqual(result["intervals"]["call_to_dispatch"]["statistics"]
                         ["median_seconds"], 15.0000005)
        self.assertEqual(result["intervals"]["dispatch_to_arrival"]["statistics"]
                         ["maximum_seconds"], 150.0)
        self.assertEqual(json.loads(response_time_summary_json(json.dumps(records))), result)

    def test_nearest_rank_p90_and_odd_median(self):
        records = [{"call_received": "2024-01-01T00:00:00Z",
                    "unit_dispatched": "2024-01-01T00:00:00Z",
                    "unit_arrived": f"2024-01-01T00:00:{second:02d}Z"}
                   for second in range(1, 12)]
        stats = run(records)["intervals"]["call_to_arrival"]["statistics"]
        self.assertEqual(stats["median_seconds"], 6)
        self.assertEqual(stats["p90_seconds"], 10)

    def test_independent_accounting_and_precedence(self):
        records = [
            {},
            {"call_received": "bad", "unit_arrived": None},
            {"call_received": "2024-01-01T00:00:00Z",
             "unit_dispatched": "not a timestamp",
             "unit_arrived": "2024-01-01T00:01:00Z"},
            {"call_received": "2024-01-01T00:01:00Z",
             "unit_dispatched": "2024-01-01T00:02:00Z",
             "unit_arrived": "2024-01-01T00:00:00Z"},
            {"call_received": "2024-01-01T00:00:00Z",
             "unit_dispatched": "2024-01-01T00:00:00Z",
             "unit_arrived": "2024-01-08T00:00:00.000001Z"},
            {"call_received": "2024-01-01T00:00:00Z",
             "unit_dispatched": "2024-01-01T00:00:00Z",
             "unit_arrived": "2024-01-08T00:00:00Z"},
        ]
        result = run(records)
        intervals = result["intervals"]
        self.assertEqual(intervals["call_to_arrival"]["counts"],
                         {"valid": 2, "missing": 1, "invalid": 1,
                          "negative": 1, "over_limit": 1})
        self.assertEqual(intervals["call_to_dispatch"]["counts"],
                         {"valid": 3, "missing": 1, "invalid": 2,
                          "negative": 0, "over_limit": 0})
        self.assertEqual(intervals["dispatch_to_arrival"]["counts"],
                         {"valid": 1, "missing": 2, "invalid": 1,
                          "negative": 1, "over_limit": 1})
        for interval in intervals.values():
            self.assertEqual(sum(interval["counts"].values()), len(records))
        self.assertEqual(intervals["call_to_arrival"]["statistics"]["maximum_seconds"],
                         604800)

    def test_empty_missing_and_invalid_timestamp_values(self):
        self.assertEqual(run([])["total_records"], 0)
        for value in (None, "", " \t"):
            result = run([{"call_received": value, "unit_arrived": None}])
            self.assertEqual(result["intervals"]["call_to_arrival"]["counts"]["missing"], 1)
            self.assertTrue(all(v is None for v in
                                result["intervals"]["call_to_arrival"]["statistics"].values()))
        invalid = [False, 1, [], {}, "2024-01-01", "2024-01-01T00:00:00",
                   "2024-01-01T00:00:60Z", "2024-02-30T00:00:00Z",
                   "2024-01-01T00:00:00.1234567Z", "2024-01-01T00:00:00z",
                   "2024-01-01T00:00:00-00:00", "2024-01-01T00:00:00+14:01",
                   "2024-01-01T00:00:00+13:60", "0001-01-01T00:00:00+14:00",
                   "9999-12-31T23:59:59-14:00", " 2024-01-01T00:00:00Z"]
        for value in invalid:
            with self.subTest(value=value):
                counts = run([{"call_received": value}])["intervals"]["call_to_arrival"]["counts"]
                self.assertEqual(counts["invalid"], 1)
        for value in ("2024-01-01T00:00:00+14:00", "2024-01-01T00:00:00-14:00",
                      "2024-01-01T00:00:00+00:00"):
            with self.subTest(value=value):
                counts = run([{"call_received": value, "unit_arrived": value}])
                self.assertEqual(counts["intervals"]["call_to_arrival"]["counts"]["valid"], 1)

    def test_request_validation_and_limits(self):
        for payload in (None, 42, "{}", "[null]", '[{"a":1,"a":2}]',
                        '[{"a":NaN}]', '[{"a":Infinity}]', "[", " " * 1_000_001,
                        "[" * 1001 + "]" * 1001):
            with self.subTest(payload=str(payload)[:40]), self.assertRaises(ValueError):
                response_time_summary(payload)
        with self.assertRaises(ValueError):
            run([{}] * 10_001)
        self.assertEqual(run([{}] * 10_000)["total_records"], 10_000)
        self.assertEqual(response_time_summary(" " * 999_998 + "[]")["total_records"], 0)

    def test_notebook_embeds_and_runs_identical_implementation(self):
        notebook = json.loads((ROOT / "notebooks" / "response_time_summary.ipynb")
                              .read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        code = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None
                            for cell in code))
        implementation = next(cell for cell in code
                              if "implementation" in cell["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]),
                         (ROOT / "notebooks" / "response_time_summary.py")
                         .read_text(encoding="utf-8"))
        parameters = next(cell for cell in code
                          if "parameters" in cell["metadata"].get("tags", []))
        records = [{"call_received": "2024-01-01T00:00:00Z",
                    "unit_arrived": "2024-01-01T00:01:00Z"}]
        namespace = {"__name__": "__main__"}
        for cell in code:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["records_json"] = json.dumps(records)
        self.assertEqual(json.loads(namespace["result_json"]), run(records))


if __name__ == "__main__":
    unittest.main()
