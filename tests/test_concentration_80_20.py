import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from concentration_80_20 import concentration_80_20, concentration_80_20_json


def records_from_counts(counts):
    return [{"group": name} for name, count in counts for _ in range(count)]


class ConcentrationTests(unittest.TestCase):
    def test_known_counts_and_rounding(self):
        records = records_from_counts([("a", 6), ("b", 4), ("c", 3),
                                       ("d", 2), ("e", 2), ("f", 1)])
        result = concentration_80_20(json.dumps(records), "group")
        self.assertEqual((result["total_records"], result["valid_count"],
                          result["missing_count"], result["group_count"]), (18, 18, 0, 6))
        self.assertEqual(result["top_group_count"], 2)
        self.assertEqual(result["groups"], [
            {"group": "a", "count": 6}, {"group": "b", "count": 4},
            {"group": "c", "count": 3}, {"group": "d", "count": 2},
            {"group": "e", "count": 2}, {"group": "f", "count": 1},
        ])
        self.assertEqual(result["cutoff"], {
            "count": 4, "groups_above": 1, "tied_groups": ["b"],
            "slots_from_tie": 1, "tie_spans_boundary": False,
        })
        self.assertEqual(result["top_coverage"], {"records": 10, "fraction": 10 / 18})
        self.assertEqual(result["cutoff_coverage_range"], {
            "lower_records": 6, "lower_fraction": 6 / 18,
            "upper_records": 10, "upper_fraction": 10 / 18,
        })
        self.assertEqual(result["eighty_percent"], {
            "target_records": 15,
            "minimum_group_count": 4,
            "group_fraction": 4 / 6,
            "covered_records": 15,
            "covered_fraction": 15 / 18,
            "cutoff": {"count": 2, "groups_above": 3,
                       "tied_groups": ["d", "e"], "slots_from_tie": 1,
                       "tie_spans_boundary": True},
        })
        self.assertEqual(concentration_80_20(json.dumps(list(reversed(records))), "group"), result)
        self.assertEqual(json.loads(concentration_80_20_json(json.dumps(records), "group")), result)

    def test_cutoff_ties_report_ambiguity_without_selection(self):
        records = records_from_counts([("a", 5), ("d", 3), ("b", 3),
                                       ("c", 3), ("e", 1), ("f", 1)])
        result = concentration_80_20(json.dumps(records), "group")
        self.assertEqual(result["cutoff"], {
            "count": 3, "groups_above": 1, "tied_groups": ["b", "c", "d"],
            "slots_from_tie": 1, "tie_spans_boundary": True,
        })
        self.assertEqual(result["top_coverage"], {"records": 8, "fraction": 0.5})
        self.assertEqual(result["cutoff_coverage_range"], {
            "lower_records": 5, "lower_fraction": 5 / 16,
            "upper_records": 14, "upper_fraction": 14 / 16,
        })
        all_tied = concentration_80_20(
            json.dumps(records_from_counts([(name, 1) for name in "edcba"])), "group")
        self.assertEqual(all_tied["top_group_count"], 1)
        self.assertTrue(all_tied["cutoff"]["tie_spans_boundary"])
        self.assertEqual(all_tied["cutoff"]["tied_groups"], list("abcde"))
        self.assertEqual(all_tied["top_coverage"]["fraction"], 0.2)
        self.assertEqual((all_tied["cutoff_coverage_range"]["lower_fraction"],
                          all_tied["cutoff_coverage_range"]["upper_fraction"]), (0, 1))
        within = concentration_80_20(
            json.dumps(records_from_counts([("a", 3), ("b", 3), ("c", 1),
                                            ("d", 1), ("e", 1), ("f", 1)])), "group")
        self.assertEqual(within["cutoff"]["tied_groups"], ["a", "b"])
        self.assertEqual(within["cutoff"]["slots_from_tie"], 2)
        self.assertFalse(within["cutoff"]["tie_spans_boundary"])
        self.assertEqual(within["top_coverage"]["records"], 6)

    def test_missing_exact_strings_and_empty(self):
        records = [{}, {"g": None}, {"g": ""}, {"g": " \n"},
                   {"g": " A "}, {"g": "A"}, {"g": "a"}, {"g": "A", "other": 1}]
        result = concentration_80_20(json.dumps(records), "g")
        self.assertEqual((result["total_records"], result["missing_count"],
                          result["valid_count"], result["group_count"]), (8, 4, 4, 3))
        self.assertEqual(result["groups"], [{"group": "A", "count": 2},
                                           {"group": " A ", "count": 1},
                                           {"group": "a", "count": 1}])
        for data in ("[]", '[{}, {"g": null}, {"g": " "}]'):
            empty = concentration_80_20(data, "g")
            self.assertEqual(empty["valid_count"], 0)
            self.assertEqual(empty["group_count"], 0)
            self.assertEqual(empty["top_group_count"], 0)
            self.assertEqual(empty["groups"], [])
            self.assertIsNone(empty["cutoff"])
            self.assertIsNone(empty["top_coverage"])
            self.assertIsNone(empty["cutoff_coverage_range"])
            self.assertIsNone(empty["eighty_percent"])
        self.assertEqual(concentration_80_20('[{" g ": "x"}]', " g ")["valid_count"], 1)

    def test_invalid_inputs(self):
        for data in (None, [], "", "{}", "null", "[", "[NaN]", "[Infinity]",
                     '[{"g":"x","g":"y"}]', "[null]", "[1]", '[{"g":1}]',
                     '[{"g":true}]', '[{"g":[]}]', '[{"g":{}}]',
                     "[" * 1100 + "]" * 1100):
            with self.subTest(data=str(data)[:80]), self.assertRaises(ValueError):
                concentration_80_20(data, "g")
        for attribute in (None, 1, True, "", " \n", "x" * 257):
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                concentration_80_20("[]", attribute)

    def test_input_and_work_limits(self):
        self.assertEqual(concentration_80_20("[]" + " " * 999_998, "g")["total_records"], 0)
        with self.assertRaises(ValueError):
            concentration_80_20("[]" + " " * 999_999, "g")
        self.assertEqual(concentration_80_20(
            json.dumps([{"g": "a"}] * 10_000), "g")["valid_count"], 10_000)
        with self.assertRaises(ValueError):
            concentration_80_20(json.dumps([{"g": "a"}] * 10_001), "g")
        groups = [{"g": str(n)} for n in range(1_000)]
        result = concentration_80_20(json.dumps(groups), "g")
        self.assertEqual((result["group_count"], result["top_group_count"]), (1_000, 200))
        with self.assertRaises(ValueError):
            concentration_80_20(json.dumps(groups + [{"g": "extra"}]), "g")
        self.assertEqual(concentration_80_20(json.dumps([{"g": "x" * 256}]), "g")["valid_count"], 1)
        with self.assertRaises(ValueError):
            concentration_80_20(json.dumps([{"g": "x" * 257}]), "g")
        self.assertEqual(concentration_80_20("[]", "g" * 256)["group_count"], 0)

    def test_rounding_at_fifths(self):
        for group_count, expected in ((1, 1), (5, 1), (6, 2), (10, 2), (11, 3)):
            with self.subTest(group_count=group_count):
                records = [{"g": str(n)} for n in range(group_count)]
                result = concentration_80_20(json.dumps(records), "g")
                self.assertEqual(result["top_group_count"], expected)
                self.assertEqual(result["top_coverage"]["records"], expected)

    def test_eighty_percent_exact_overshoot_and_ties(self):
        examples = [
            ([("a", 4), ("b", 4), ("c", 2)], {
                "target_records": 8, "minimum_group_count": 2, "group_fraction": 2 / 3,
                "covered_records": 8, "covered_fraction": 0.8,
                "cutoff": {"count": 4, "groups_above": 0, "tied_groups": ["a", "b"],
                           "slots_from_tie": 2, "tie_spans_boundary": False}}),
            ([("a", 9), ("b", 1)], {
                "target_records": 8, "minimum_group_count": 1, "group_fraction": 0.5,
                "covered_records": 9, "covered_fraction": 0.9,
                "cutoff": {"count": 9, "groups_above": 0, "tied_groups": ["a"],
                           "slots_from_tie": 1, "tie_spans_boundary": False}}),
            ([(name, 1) for name in "edcba"], {
                "target_records": 4, "minimum_group_count": 4, "group_fraction": 0.8,
                "covered_records": 4, "covered_fraction": 0.8,
                "cutoff": {"count": 1, "groups_above": 0, "tied_groups": list("abcde"),
                           "slots_from_tie": 4, "tie_spans_boundary": True}}),
            ([("a", 1)], {
                "target_records": 1, "minimum_group_count": 1, "group_fraction": 1,
                "covered_records": 1, "covered_fraction": 1,
                "cutoff": {"count": 1, "groups_above": 0, "tied_groups": ["a"],
                           "slots_from_tie": 1, "tie_spans_boundary": False}}),
        ]
        for counts, expected in examples:
            with self.subTest(counts=counts):
                records = records_from_counts(counts) + [{}, {"group": None}]
                result = concentration_80_20(json.dumps(records), "group")
                self.assertEqual(result["eighty_percent"], expected)

    def test_eighty_percent_reports_highest_counts_not_all_minimal_sets(self):
        counts = [("a", 10), ("b", 9), ("c", 8), ("d", 7), ("e", 6)]
        result = concentration_80_20(json.dumps(records_from_counts(counts)), "group")
        eighty = result["eighty_percent"]
        self.assertEqual((eighty["target_records"], eighty["minimum_group_count"],
                          eighty["covered_records"], eighty["covered_fraction"]),
                         (32, 4, 34, 34 / 40))
        self.assertEqual(eighty["cutoff"], {
            "count": 7, "groups_above": 3, "tied_groups": ["d"],
            "slots_from_tie": 1, "tie_spans_boundary": False,
        })

    def test_notebook_sync_and_standalone_execution(self):
        notebook = json.loads((ROOT / "notebooks" / "concentration_80_20.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(c["execution_count"] is None and c["outputs"] == [] for c in cells))
        implementation = next(c for c in cells if "implementation" in c["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]),
                         (ROOT / "notebooks" / "concentration_80_20.py").read_text(encoding="utf-8"))
        parameters = next(c for c in cells if "parameters" in c["metadata"].get("tags", []))
        namespace = {"__name__": "__main__"}
        sample = '[{"area":"A"},{"area":"A"},{"area":"B"},{}]'
        for cell in cells:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["records_json"] = sample
                namespace["group_attribute"] = "area"
        result = json.loads(namespace["concentration_json"])
        self.assertEqual(result["groups"], [{"group": "A", "count": 2},
                                            {"group": "B", "count": 1}])
        self.assertEqual(result["missing_count"], 1)
        self.assertEqual(result["top_coverage"], {"records": 2, "fraction": 2 / 3})
        self.assertEqual(result["eighty_percent"], {
            "target_records": 3, "minimum_group_count": 2, "group_fraction": 1,
            "covered_records": 3, "covered_fraction": 1,
            "cutoff": {"count": 1, "groups_above": 1, "tied_groups": ["B"],
                       "slots_from_tie": 1, "tie_spans_boundary": False},
        })


if __name__ == "__main__":
    unittest.main()
