import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from before_after_counts import before_after_counts, before_after_counts_json


BOUNDS = {
    "before_start": "2024-01-02T00:00:00Z",
    "before_end": "2024-01-03T00:00:00Z",
    "after_start": "2024-01-04T00:00:00Z",
    "after_end": "2024-01-05T00:00:00Z",
    "coverage_start": "2024-01-01T00:00:00Z",
    "coverage_end": "2024-01-06T00:00:00Z",
}


def run(records, **changes):
    return before_after_counts(json.dumps(records), "category", **dict(BOUNDS, **changes))


class BeforeAfterCountsTests(unittest.TestCase):
    def test_boundaries_gap_zero_baseline_and_exact_groups(self):
        records = [
            {"category": "A", "timestamp": "2024-01-01T23:59:59.999999Z"},
            {"category": "A", "timestamp": "2024-01-02T00:00:00Z"},
            {"category": "A", "timestamp": "2024-01-02T23:59:59.999999Z"},
            {"category": "A", "timestamp": "2024-01-03T00:00:00Z"},
            {"category": "A", "timestamp": "2024-01-04T00:00:00Z"},
            {"category": "A", "timestamp": "2024-01-04T23:59:59.999999Z"},
            {"category": "A", "timestamp": "2024-01-05T00:00:00Z"},
            {"category": "a", "timestamp": "2024-01-04T12:00:00Z"},
            {"category": " A ", "timestamp": "2024-01-02T12:00:00Z"},
            {"category": "gap", "timestamp": "2024-01-03T12:00:00Z"},
        ]
        result = run(records)
        self.assertEqual(result["summary"], {
            "total_records": 10, "before_count": 3,
            "after_count": 3, "outside_periods_count": 4,
        })
        self.assertEqual(result["groups"], [
            {"group": " A ", "before_count": 1, "after_count": 0,
             "absolute_difference": -1, "percent_change": -100.0,
             "percent_change_status": "defined"},
            {"group": "A", "before_count": 2, "after_count": 2,
             "absolute_difference": 0, "percent_change": 0.0,
             "percent_change_status": "defined"},
            {"group": "a", "before_count": 0, "after_count": 1,
             "absolute_difference": 1, "percent_change": None,
             "percent_change_status": "new"},
            {"group": "gap", "before_count": 0, "after_count": 0,
             "absolute_difference": 0, "percent_change": None,
             "percent_change_status": "undefined"},
        ])

    def test_nonzero_increase_and_adjacent_periods(self):
        records = [{"category": "x", "timestamp": stamp} for stamp in (
            "2024-01-02T12:00:00Z", "2024-01-03T00:00:00Z",
            "2024-01-03T12:00:00Z", "2024-01-03T23:59:59Z")]
        result = run(records, after_start="2024-01-03T00:00:00Z",
                     after_end="2024-01-04T00:00:00Z")
        group = result["groups"][0]
        self.assertEqual((group["before_count"], group["after_count"],
                          group["absolute_difference"], group["percent_change"]),
                         (1, 3, 2, 200.0))
        self.assertEqual(result["summary"]["outside_periods_count"], 0)

    def test_empty_input_and_json_output(self):
        result = run([])
        self.assertEqual(result["groups"], [])
        self.assertEqual(result["summary"], {
            "total_records": 0, "before_count": 0, "after_count": 0,
            "outside_periods_count": 0,
        })
        self.assertEqual(json.loads(before_after_counts_json("[]", "category", **BOUNDS)), result)

    def test_invalid_or_insufficient_coverage_and_periods(self):
        changes = [
            {"coverage_start": "2024-01-02T00:00:00.000001Z"},
            {"coverage_end": "2024-01-04T23:59:59Z"},
            {"coverage_start": "1900-01-01T00:00:00Z"},
            {"before_end": "2024-01-04T00:00:00Z"},
            {"before_end": "2024-01-02T00:00:00Z"},
            {"after_start": "2024-01-02T12:00:00Z"},
            {"after_end": "2024-01-05T00:00:01Z"},
            {"before_start": "2024-01-02T00:00:00+00:00"},
            {"before_start": "2024-02-30T00:00:00Z"},
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                run([], **change)
        record = {"category": "x", "timestamp": "2024-01-06T00:00:00Z"}
        with self.assertRaises(ValueError):
            run([record])
        run([{"category": "x", "timestamp": BOUNDS["coverage_start"]}])

    def test_equal_coverage_limits_and_duration_limit(self):
        bounds = {
            "before_start": "2000-01-01T00:00:00Z",
            "before_end": "2010-01-08T00:00:00Z",
            "after_start": "2010-01-08T00:00:00Z",
            "after_end": "2020-01-16T00:00:00Z",
            "coverage_start": "2000-01-01T00:00:00Z",
            "coverage_end": "2020-01-16T00:00:00Z",
        }
        before_after_counts("[]", "category", **bounds)
        bounds.update(before_end="2010-01-08T00:00:01Z",
                      after_start="2010-01-08T00:00:01Z",
                      after_end="2020-01-16T00:00:02Z",
                      coverage_end="2020-01-16T00:00:02Z")
        with self.assertRaises(ValueError):
            before_after_counts("[]", "category", **bounds)

    def test_invalid_records_never_silently_discarded(self):
        valid = {"category": "x", "timestamp": "2024-01-02T12:00:00Z"}
        bad_records = [
            None, {}, {"timestamp": valid["timestamp"]},
            dict(valid, category=None), dict(valid, category=" \t"),
            dict(valid, category=4), dict(valid, category="x" * 257),
            {"category": "x"}, dict(valid, timestamp=None),
            dict(valid, timestamp=""), dict(valid, timestamp="2024-01-02T12:00:00"),
            dict(valid, timestamp="2024-01-02T12:00:00+00:00"),
            dict(valid, timestamp="2024-01-02T12:00:60Z"),
        ]
        for record in bad_records:
            with self.subTest(record=record), self.assertRaises(ValueError):
                run([valid, record])

    def test_request_limits_and_strict_json(self):
        for attribute in (None, "", " ", 3, "x" * 257):
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                before_after_counts("[]", attribute, **BOUNDS)
        for payload in (None, "{}", "bad", '[{"category":"x","category":"y"}]',
                        '[{"value":NaN}]', " " * 1_000_001):
            with self.subTest(payload=str(payload)[:50]), self.assertRaises(ValueError):
                before_after_counts(payload, "category", **BOUNDS)
        with self.assertRaises(ValueError):
            run([{}] * 10_001)
        with self.assertRaises(ValueError):
            run([{"category": str(i), "timestamp": BOUNDS["before_start"]}
                 for i in range(1001)])

    def test_notebook_source_and_standalone_execution(self):
        notebook = json.loads((ROOT / "notebooks" / "before_after_counts.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        code = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None for cell in code))
        implementation = next(cell for cell in code if "implementation" in cell["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]),
                         (ROOT / "notebooks" / "before_after_counts.py").read_text(encoding="utf-8"))
        parameters = next(cell for cell in code if "parameters" in cell["metadata"].get("tags", []))
        records = [{"category": "x", "timestamp": BOUNDS["before_start"]}]
        namespace = {"__name__": "__main__"}
        for cell in code:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace.update(BOUNDS)
                namespace.update(records_json=json.dumps(records), group_attribute="category")
        self.assertEqual(json.loads(namespace["result_json"]), run(records))


if __name__ == "__main__":
    unittest.main()
