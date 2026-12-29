import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from near_repeat import near_repeat_analysis, near_repeat_analysis_json


class NearRepeatTests(unittest.TestCase):
    def analyze(self, records, distance_edges="[0,1,20]", time_edges="[0,2,200]",
                unit="meters", permutations=1, seed=0):
        return near_repeat_analysis(json.dumps(records, separators=(",", ":")),
                                    distance_edges, time_edges, unit, permutations, seed)

    @staticmethod
    def positive_events():
        return [
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"},
            {"x": 0.5, "y": 0, "timestamp": "2024-01-01T00:00:01Z"},
            {"x": 10, "y": 0, "timestamp": "2024-01-01T00:01:40Z"},
            {"x": 10.5, "y": 0, "timestamp": "2024-01-01T00:01:41Z"},
        ]

    def test_hand_calculated_positive_pair_count_and_seeded_permutation(self):
        result = self.analyze(self.positive_events())
        cells = result["cells"]
        # The two within-cluster pairs are the only ones under 1 m and 2 s.
        self.assertEqual([cell["observed_pairs"] for cell in cells], [2, 0, 0, 4])
        self.assertEqual(result["pair_totals"], {
            "all_unordered_pairs": 6,
            "observed_pairs_inside_both_bin_ranges": 6,
            "pairs_outside_at_least_one_bin_range": 0,
        })
        # Seed 0's specified SplitMix64/Fisher-Yates draw assigns [100,1,0,101] s.
        # Neither short-distance edge then has a <2 s lag; +1 p=(1+0)/(1+1).
        self.assertEqual(cells[0]["permutation_mean_pairs"], 0)
        self.assertEqual(cells[0]["permutation_counts_at_least_observed"], 0)
        self.assertEqual(cells[0]["p_value_upper_tail_plus_one"], 0.5)
        self.assertEqual(cells[1]["permutation_mean_pairs"], 2)
        self.assertEqual(result["random_seed"], 0)

    def test_hand_calculated_null_case_and_pvalue_ties(self):
        events = self.positive_events()
        # Put each pair of close times on different, widely separated locations.
        events[1]["timestamp"] = "2024-01-01T00:01:40Z"
        events[2]["timestamp"] = "2024-01-01T00:00:01Z"
        result = self.analyze(events)
        first_cell = result["cells"][0]
        self.assertEqual(first_cell["observed_pairs"], 0)
        self.assertEqual(first_cell["permutation_counts_at_least_observed"], 1)
        self.assertEqual(first_cell["p_value_upper_tail_plus_one"], 1.0)
        self.assertEqual(result["cells"][1]["observed_pairs"], 2)

    def test_same_place_tied_time_and_half_open_boundaries(self):
        events = [
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"},
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"},
            {"x": 1, "y": 0, "timestamp": "2024-01-01T00:00:02Z"},
            {"x": 2, "y": 0, "timestamp": "2024-01-01T00:00:03Z"},
        ]
        result = self.analyze(events, "[0,1,2]", "[0,2,3]", permutations=1)
        self.assertEqual([cell["observed_pairs"] for cell in result["cells"]],
                         [1, 0, 1, 2])
        self.assertEqual(result["pair_totals"]["all_unordered_pairs"], 6)
        self.assertEqual(result["pair_totals"]["observed_pairs_inside_both_bin_ranges"], 4)
        self.assertEqual(result["pair_totals"]["pairs_outside_at_least_one_bin_range"], 2)
        self.assertEqual(result["cells"][2]["distance_low_inclusive"], 1.0)
        self.assertEqual(result["cells"][2]["time_low_seconds_inclusive"], 0.0)

    def test_tied_timestamp_multiset_is_preserved_by_permutation(self):
        events = [
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"},
            {"x": 0.5, "y": 0, "timestamp": "2024-01-01T00:00:00Z"},
            {"x": 10, "y": 0, "timestamp": "2024-01-01T00:00:10Z"},
            {"x": 10.5, "y": 0, "timestamp": "2024-01-01T00:00:10Z"},
        ]
        result = self.analyze(events, "[0,1,20]", "[0,1,20]", permutations=9, seed=17)
        self.assertEqual(result["cells"][0]["observed_pairs"], 2)
        self.assertEqual(result["cells"][0]["permutation_mean_pairs"], 8 / 9)
        self.assertEqual(result["cells"][0]["permutation_counts_at_least_observed"], 4)
        self.assertEqual(result["cells"][0]["p_value_upper_tail_plus_one"], 0.5)

    def test_offsets_are_compared_as_instants(self):
        events = [
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"},
            {"x": 0.5, "y": 0, "timestamp": "2024-01-01T01:00:01+01:00"},
        ]
        result = self.analyze(events, "[0,1]", "[0,2]", permutations=1)
        self.assertEqual(result["cells"][0]["observed_pairs"], 1)

    def test_validation_fails_closed_and_units_are_not_inferred(self):
        good = self.positive_events()
        valid_json = json.dumps(good)
        invalid_json = (
            "not-json", "{}", "null", "[NaN]", '[{"x":0,"x":1,"y":0,"timestamp":"2024-01-01T00:00:00Z"}]'
        )
        for value in invalid_json:
            with self.subTest(value=value), self.assertRaises(ValueError):
                near_repeat_analysis(value, "[0,1]", "[0,2]", "meters", 1, 0)
        for bad_rows in (
            [{"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"}],
            good + [{"x": None, "y": 0, "timestamp": "2024-01-01T00:00:00Z"}],
            [{"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00"}, good[1]],
            [{"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z", "extra": 1}, good[1]],
        ):
            with self.subTest(bad_rows=bad_rows), self.assertRaises(ValueError):
                near_repeat_analysis(json.dumps(bad_rows), "[0,1]", "[0,2]", "meters", 1, 0)
        for unit in ("degrees", "", None, "meters "):
            with self.subTest(unit=unit), self.assertRaises(ValueError):
                near_repeat_analysis(valid_json, "[0,1]", "[0,2]", unit, 1, 0)
        for edges in ("[1,2]", "[0,1,1]", "[0,-1]", "[0,NaN]", "[0,1,2,3,4,5,6,7,8,9,10,11]"):
            with self.subTest(edges=edges), self.assertRaises(ValueError):
                near_repeat_analysis(valid_json, edges, "[0,2]", "meters", 1, 0)
        for count, seed in ((0, 0), (500, 0), (1.5, 0), (1, -1), (1, True)):
            with self.subTest(count=count, seed=seed), self.assertRaises(ValueError):
                near_repeat_analysis(valid_json, "[0,1]", "[0,2]", "meters", count, seed)

    def test_event_and_work_limits(self):
        base = {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"}
        too_many = [dict(base, x=index) for index in range(251)]
        with self.assertRaisesRegex(ValueError, "2 to 250"):
            near_repeat_analysis(json.dumps(too_many), "[0,1]", "[0,2]", "meters", 1, 0)
        at_limit = [dict(base, x=index) for index in range(250)]
        with self.assertRaisesRegex(ValueError, "work limit"):
            near_repeat_analysis(json.dumps(at_limit), "[0,1]", "[0,2]", "meters", 499, 0)
        with self.assertRaisesRegex(ValueError, "size limit"):
            near_repeat_analysis(" " * 262145, "[0,1]", "[0,2]", "meters", 1, 0)

    def test_output_is_json_and_reports_unverified_completeness(self):
        text = json.dumps(self.positive_events())
        output = json.loads(near_repeat_analysis_json(text, "[0,1,20]", "[0,2,200]", "meters", 1, 0))
        self.assertEqual(output["input_completeness"], {
            "provided_records": 4,
            "validated_complete_records": 4,
            "missing_or_invalid_records_dropped": 0,
            "external_source_completeness_verified": False,
        })
        self.assertIn("not verified for parity", output["limitations"][-1])

    def test_notebook_embeds_source_and_runs_standalone(self):
        notebook = json.loads((ROOT / "notebooks" / "near_repeat.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        cells = notebook["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None for cell in code))
        source = (ROOT / "notebooks" / "near_repeat.py").read_text(encoding="utf-8")
        implementation = next(cell for cell in code if "implementation" in cell["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]), source)
        namespace = {"__name__": "__main__"}
        for cell in code:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
        self.assertEqual(json.loads(namespace["analysis_json"]),
                         near_repeat_analysis(namespace["records_json"], namespace["distance_edges_json"],
                                              namespace["time_edges_seconds_json"], namespace["distance_unit"],
                                              namespace["permutations"], namespace["random_seed"]))
        self.assertTrue(any("Knox" in "".join(cell["source"]) for cell in cells if cell["cell_type"] == "markdown"))
        self.assertTrue(any("ArcGIS Online" in "".join(cell["source"]) for cell in cells
                            if cell["cell_type"] == "markdown"))


if __name__ == "__main__":
    unittest.main()