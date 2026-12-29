import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from temporal_profile import temporal_profile, temporal_profile_json


class TemporalProfileTests(unittest.TestCase):
    def test_boundaries_and_complete_grid(self):
        records = [
            {"timestamp": "2024-01-01T00:00:00Z"},
            {"timestamp": "2024-01-01T00:59:59.999999Z"},
            {"timestamp": "2024-01-01T01:00:00Z"},
            {"timestamp": "2024-01-07T23:59:59Z"},
            {"timestamp": "2024-01-08T00:00:00Z"},
        ]
        result = temporal_profile(json.dumps(records))
        counts = result["counts"]
        self.assertEqual(len(counts), 168)
        self.assertEqual([(b["weekday_index"], b["hour"]) for b in counts],
                         [(d, h) for d in range(7) for h in range(24)])
        self.assertEqual((counts[0]["weekday"], counts[0]["count"]), ("Monday", 3))
        self.assertEqual(counts[1]["count"], 1)
        self.assertEqual((counts[-1]["weekday"], counts[-1]["count"]), ("Sunday", 1))
        self.assertEqual(sum(b["count"] for b in counts), 5)
        self.assertEqual(result["daily_counts"], [
            {"date": "2024-01-01", "count": 3},
            {"date": "2024-01-07", "count": 1},
            {"date": "2024-01-08", "count": 1},
        ])
        self.assertEqual(result["summary"], {
            "total_records": 5, "valid_records": 5, "missing_timestamps": 0,
            "invalid_records": 0, "peak_count": 3,
            "peak_bins": [{"weekday": "Monday", "weekday_index": 0, "hour": 0}],
        })

    def test_timezone_conversion_and_fixed_offset(self):
        records = [
            {"timestamp": "2024-01-01T00:30:00Z"},
            {"timestamp": "2024-01-01T06:00:00+05:30"},
            {"timestamp": "2023-12-31T19:30:00-05:00"},
        ]
        result = temporal_profile(json.dumps(records), -60)
        self.assertEqual(result["counts"][167]["count"], 3)
        self.assertEqual(result["daily_counts"], [{"date": "2023-12-31", "count": 3}])
        self.assertEqual(result["summary"]["peak_bins"],
                         [{"weekday": "Sunday", "weekday_index": 6, "hour": 23}])
        self.assertEqual(temporal_profile(json.dumps(records), 330)["counts"][6]["count"], 3)

    def test_empty_missing_invalid_and_ties(self):
        empty = temporal_profile("[]")
        self.assertEqual(empty["summary"]["peak_bins"], [])
        self.assertEqual(empty["summary"]["peak_count"], 0)
        self.assertEqual(sum(b["count"] for b in empty["counts"]), 0)
        self.assertEqual(empty["daily_counts"], [])
        records = [
            {}, {"timestamp": None}, {"timestamp": ""}, {"timestamp": " \t"},
            None, 7, {"timestamp": 0}, {"timestamp": False},
            {"timestamp": "2024-01-01"}, {"timestamp": "2024-01-01T12:00:00"},
            {"timestamp": "2024-02-30T12:00:00Z"},
            {"timestamp": "2024-01-01T12:00:00+14:01"},
            {"timestamp": "2024-01-01T12:00:00+01:60"},
            {"timestamp": "9999-12-31T23:59:59Z"},
            {"timestamp": "2024-01-01T02:00:00Z"},
            {"timestamp": "2024-01-01T03:00:00Z"},
        ]
        summary = temporal_profile(json.dumps(records), 60)["summary"]
        self.assertEqual((summary["total_records"], summary["valid_records"],
                          summary["missing_timestamps"], summary["invalid_records"]),
                         (16, 2, 4, 10))
        self.assertEqual(summary["peak_count"], 1)
        self.assertEqual([x["hour"] for x in summary["peak_bins"]], [3, 4])

    def test_invalid_request_parameters(self):
        for value in (None, [], "{}", "null", "bad", "", '[{"timestamp": NaN}]'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                temporal_profile(value)
        for offset in (-841, 841, 1.5, "0", True, None):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                temporal_profile("[]", offset)
        self.assertEqual(temporal_profile("[]", -840)["timezone_offset_minutes"], -840)
        self.assertEqual(temporal_profile("[]", 840)["timezone_offset_minutes"], 840)

    def test_json_output(self):
        self.assertEqual(json.loads(temporal_profile_json("[]")), temporal_profile("[]"))

    def test_notebook_structure_and_standalone_execution(self):
        notebook = json.loads((ROOT / "notebooks" / "temporal_profile.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        self.assertGreaterEqual(notebook["nbformat_minor"], 4)
        cells = notebook["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None for cell in code))
        source = (ROOT / "notebooks" / "temporal_profile.py").read_text(encoding="utf-8")
        implementation = next(cell for cell in code if "implementation" in cell["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]), source)
        parameters = next(cell for cell in code if "parameters" in cell["metadata"].get("tags", []))
        namespace = {"__name__": "__main__"}
        sample = '[{"timestamp":"2024-01-01T00:30:00Z"}]'
        for cell in code:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["incidents_json"] = sample
                namespace["timezone_offset_minutes"] = -60
        self.assertEqual(json.loads(namespace["profile_json"]), temporal_profile(sample, -60))


if __name__ == "__main__":
    unittest.main()
