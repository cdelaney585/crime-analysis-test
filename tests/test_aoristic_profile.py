import json
import math
import pathlib
import random
import sys
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from fractions import Fraction


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from aoristic_profile import aoristic_profile, aoristic_profile_json


class AoristicProfileTests(unittest.TestCase):
    def test_fractional_hours_and_week_boundary(self):
        records = [
            {"start": "2024-01-01T00:30:00Z", "end": "2024-01-01T02:30:00Z"},
            {"start": "2024-01-07T23:30:00Z", "end": "2024-01-08T00:30:00Z"},
            {"start": "2024-01-01T00:59:59.999999Z", "end": "2024-01-01T01:00:00.000002Z"},
        ]
        result = aoristic_profile(json.dumps(records))
        weights = result["weights"]
        self.assertEqual(len(weights), 168)
        self.assertEqual([(item["weekday_index"], item["hour"]) for item in weights],
                         [(day, hour) for day in range(7) for hour in range(24)])
        self.assertAlmostEqual(weights[0]["weight"], 0.25 + 0.5 + 1 / 3)
        self.assertAlmostEqual(weights[1]["weight"], 0.5 + 2 / 3)
        self.assertAlmostEqual(weights[2]["weight"], 0.25)
        self.assertAlmostEqual(weights[167]["weight"], 0.5)
        self.assertAlmostEqual(math.fsum(item["weight"] for item in weights), 3)
        self.assertEqual(result["summary"], {
            "total_records": 3, "valid_records": 3, "missing_intervals": 0,
            "invalid_intervals": 0, "too_long_intervals": 0, "hour_segments": 7,
        })

    def test_fixed_offset_and_equivalent_input_zones(self):
        records = [
            {"start": "2024-01-01T00:30:00Z", "end": "2024-01-01T01:30:00Z"},
            {"start": "2024-01-01T06:00:00+05:30", "end": "2024-01-01T07:00:00+05:30"},
            {"start": "2023-12-31T19:30:00-05:00", "end": "2023-12-31T20:30:00-05:00"},
        ]
        result = aoristic_profile(json.dumps(records), -60)
        self.assertAlmostEqual(result["weights"][167]["weight"], 1.5)
        self.assertAlmostEqual(result["weights"][0]["weight"], 1.5)
        self.assertAlmostEqual(math.fsum(item["weight"] for item in result["weights"]), 3)
        self.assertIn("No daylight-saving adjustment", result["method"])

    def test_intervals_longer_than_a_week_accumulate_repeated_hours(self):
        records = [{"start": "2024-01-01T00:00:00Z", "end": "2024-01-08T02:00:00Z"}]
        result = aoristic_profile(json.dumps(records))
        self.assertAlmostEqual(result["weights"][0]["weight"], 2 / 170)
        self.assertAlmostEqual(result["weights"][1]["weight"], 2 / 170)
        self.assertAlmostEqual(result["weights"][2]["weight"], 1 / 170)
        self.assertAlmostEqual(result["weights"][167]["weight"], 1 / 170)
        self.assertAlmostEqual(math.fsum(item["weight"] for item in result["weights"]), 1)

    def test_against_independent_per_second_enumeration(self):
        rng = random.Random(2026)
        base = datetime(2024, 2, 28, 22, tzinfo=timezone.utc)
        zone = timezone(timedelta(minutes=330))
        records = []
        expected = [Fraction() for _ in range(168)]
        for _ in range(20):
            start = base + timedelta(seconds=rng.randrange(200000))
            seconds = rng.randrange(1, 9000)
            end = start + timedelta(seconds=seconds)
            records.append({"start": start.isoformat(), "end": end.isoformat()})
            local = start.astimezone(zone)
            counts = Counter()
            for second in range(seconds):
                instant = local + timedelta(seconds=second)
                counts[instant.weekday() * 24 + instant.hour] += 1
            for index, count in counts.items():
                expected[index] += Fraction(count, seconds)
        result = aoristic_profile(json.dumps(records), 330)
        for item, value in zip(result["weights"], expected):
            self.assertAlmostEqual(item["weight"], float(value), places=12)

    def test_missing_invalid_and_too_long_are_distinct(self):
        records = [
            {}, {"start": None, "end": "bad"}, {"start": " ", "end": "bad"},
            None, {"start": 0, "end": "2024-01-01T01:00:00Z"},
            {"start": "2024-01-01", "end": "2024-01-01T01:00:00Z"},
            {"start": "2024-01-01T00:00:00+14:01", "end": "2024-01-01T01:00:00Z"},
            {"start": "2024-01-01T00:00:00Z", "end": "2024-01-01T00:00:00Z"},
            {"start": "2024-01-01T02:00:00Z", "end": "2024-01-01T01:00:00Z"},
            {"start": "2024-01-01T00:00:00Z", "end": "2025-01-01T00:00:00.000001Z"},
            {"start": "9999-12-31T22:30:00Z", "end": "9999-12-31T23:30:00Z"},
        ]
        summary = aoristic_profile(json.dumps(records), 60)["summary"]
        self.assertEqual(summary, {
            "total_records": 11, "valid_records": 0, "missing_intervals": 3,
            "invalid_intervals": 7, "too_long_intervals": 1, "hour_segments": 0,
        })

    def test_input_validation_and_empty_result(self):
        for value in (None, [], "", "null", "{}", '[{"start": NaN}]', '[{"start": 1, "start": 2}]',
                      "[" + " " * 2_000_000 + "]"):
            with self.subTest(value=str(value)[:50]), self.assertRaises(ValueError):
                aoristic_profile(value)
        with self.assertRaises(ValueError):
            aoristic_profile(json.dumps([{}] * 5001))
        for offset in (-841, 841, 1.5, "0", True, None):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                aoristic_profile("[]", offset)
        for offset in (-840, 840):
            result = aoristic_profile("[]", offset)
            self.assertEqual(result["timezone_offset_minutes"], offset)
            self.assertEqual(sum(item["weight"] for item in result["weights"]), 0)
        self.assertEqual(json.loads(aoristic_profile_json("[]")), aoristic_profile("[]"))

    def test_microseconds_at_representable_year_boundaries(self):
        records = [
            {"start": "0001-01-01T00:00:00Z", "end": "0001-01-01T00:00:00.000001Z"},
            {"start": "9999-12-31T23:59:59.999998Z", "end": "9999-12-31T23:59:59.999999Z"},
        ]
        result = aoristic_profile(json.dumps(records))
        self.assertEqual(result["summary"]["valid_records"], 2)
        self.assertEqual(result["summary"]["hour_segments"], 2)
        self.assertEqual(math.fsum(item["weight"] for item in result["weights"]), 2)

    def test_work_and_record_limits_are_inclusive_without_partial_results(self):
        short = {"start": "2024-01-01T00:00:00Z", "end": "2024-01-01T01:00:00Z"}
        result = aoristic_profile(json.dumps([short] * 5000))
        self.assertEqual(result["summary"]["valid_records"], 5000)
        self.assertEqual(result["weights"][0]["weight"], 5000)
        start = datetime(2024, 1, 1, tzinfo=timezone.utc)
        interval = lambda hours: {
            "start": start.isoformat(),
            "end": (start + timedelta(hours=hours)).isoformat(),
        }
        records = [interval(366 * 24)] * 22 + [interval(6752)]
        result = aoristic_profile(json.dumps(records))
        self.assertEqual(result["summary"]["hour_segments"], 200000)
        self.assertEqual(result["summary"]["valid_records"], 23)
        self.assertAlmostEqual(math.fsum(item["weight"] for item in result["weights"]), 23)
        with self.assertRaisesRegex(ValueError, "no result was produced"):
            aoristic_profile(json.dumps(records + [interval(1)]))

    def test_notebook_structure_and_standalone_execution(self):
        notebook = json.loads((ROOT / "notebooks" / "aoristic_profile.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        self.assertGreaterEqual(notebook["nbformat_minor"], 4)
        code = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None for cell in code))
        source = (ROOT / "notebooks" / "aoristic_profile.py").read_text(encoding="utf-8")
        implementation = next(cell for cell in code if "implementation" in cell["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]), source)
        parameters = next(cell for cell in code if "parameters" in cell["metadata"].get("tags", []))
        sample = '[{"start":"2024-01-01T00:30:00Z","end":"2024-01-01T01:30:00Z"}]'
        namespace = {"__name__": "__main__"}
        for cell in code:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["intervals_json"] = sample
                namespace["timezone_offset_minutes"] = -60
        self.assertEqual(json.loads(namespace["profile_json"]), aoristic_profile(sample, -60))


if __name__ == "__main__":
    unittest.main()
