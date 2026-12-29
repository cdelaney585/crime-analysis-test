import json
import math
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from descriptive_statistics import descriptive_statistics, descriptive_statistics_json


class DescriptiveStatisticsTests(unittest.TestCase):
    def test_known_even_sample_and_accounting(self):
        records = [
            {"amount": 1}, {"amount": 2}, {"amount": 3}, {"amount": 4},
            {}, {"amount": None}, {"amount": "  "}, {"amount": "2"},
            {"amount": False}, {"amount": []}, None,
        ]
        result = descriptive_statistics(json.dumps(records), "amount")
        self.assertEqual((result["total_records"], result["valid_count"],
                          result["missing_count"], result["invalid_count"]), (11, 4, 3, 4))
        self.assertEqual(result["attribute"], "amount")
        self.assertFalse(result["zero_variance"])
        self.assertEqual(result["unrepresentable_metrics"], [])
        metrics = result["metrics"]
        expected = {
            "sum": 10, "minimum": 1, "maximum": 4, "range": 3,
            "mean": 2.5, "median": 2.5, "first_quartile": 1.75,
            "third_quartile": 3.25, "interquartile_range": 1.5,
            "sample_variance": 5 / 3, "sample_standard_deviation": math.sqrt(5 / 3),
        }
        self.assertEqual(metrics.keys(), expected.keys())
        for key, value in expected.items():
            with self.subTest(key=key):
                self.assertAlmostEqual(metrics[key], value)

    def test_odd_sample_and_exact_attribute(self):
        records = [{" x ": v, "x": 99} for v in (9, -1, 3, 3, 20)]
        result = descriptive_statistics(json.dumps(records), " x ")
        m = result["metrics"]
        self.assertEqual((m["sum"], m["mean"], m["median"]), (34, 6.8, 3))
        self.assertEqual((m["first_quartile"], m["third_quartile"]), (3, 9))
        self.assertAlmostEqual(m["sample_variance"], 67.2)
        self.assertEqual(result["valid_count"], 5)

    def test_no_data_singleton_and_constant(self):
        for text in ("[]", '[{}, {"a": null}, {"a": "x"}, 1]'):
            result = descriptive_statistics(text, "a")
            self.assertEqual(result["valid_count"], 0)
            self.assertTrue(all(v is None for v in result["metrics"].values()))
            self.assertIsNone(result["zero_variance"])
            self.assertEqual(result["unrepresentable_metrics"], [])
        one = descriptive_statistics('[{"a": -7}]', "a")
        self.assertEqual(one["metrics"]["median"], -7)
        self.assertEqual(one["metrics"]["interquartile_range"], 0)
        self.assertIsNone(one["metrics"]["sample_variance"])
        self.assertIsNone(one["metrics"]["sample_standard_deviation"])
        self.assertIsNone(one["zero_variance"])
        same = descriptive_statistics('[{"a": 0.1}, {"a": 0.1}, {"a": 0.1}]', "a")
        self.assertTrue(same["zero_variance"])
        self.assertEqual(same["metrics"]["sample_variance"], 0)
        self.assertEqual(same["metrics"]["sample_standard_deviation"], 0)

    def test_extreme_values_and_unrepresentable_outputs(self):
        result = descriptive_statistics('[{"v": -1e308}, {"v": 1e308}]', "v")
        self.assertEqual(result["metrics"]["mean"], 0)
        self.assertEqual(result["metrics"]["median"], 0)
        self.assertIsNone(result["metrics"]["range"])
        self.assertIsNone(result["metrics"]["sample_variance"])
        self.assertTrue(math.isfinite(result["metrics"]["sample_standard_deviation"]))
        self.assertEqual(result["unrepresentable_metrics"], ["range", "sample_variance"])
        cancellation = descriptive_statistics('[{"v": -1e308}, {"v": 1}, {"v": 1e308}]', "v")
        self.assertEqual(cancellation["metrics"]["sum"], 1)
        tiny = descriptive_statistics('[{"v": 0}, {"v": 5e-324}]', "v")
        self.assertIsNone(tiny["metrics"]["sample_variance"])
        self.assertIn("sample_variance", tiny["unrepresentable_metrics"])
        self.assertFalse(tiny["zero_variance"])

    def test_invalid_numeric_ranges_and_missing_distinction(self):
        result = descriptive_statistics(
            '[{"v": 1e9999}, {"v": 1e-9999}, {"v": 0e-9999},'
            '{"v": "1"}, {"v": true}, {"v": {}}, {"v": ""}, {}, 3]', "v")
        self.assertEqual((result["total_records"], result["valid_count"],
                          result["missing_count"], result["invalid_count"]), (9, 1, 2, 6))
        self.assertEqual(result["metrics"]["sum"], 0)
        huge_exponent = descriptive_statistics(
            '[{"v":1e9999999999999999999999999999},'
            '{"v":1e-9999999999999999999999999999},'
            '{"v":0e9999999999999999999999999999}]', "v")
        self.assertEqual((huge_exponent["valid_count"], huge_exponent["invalid_count"]), (1, 2))
        self.assertEqual(huge_exponent["metrics"]["sum"], 0)

    def test_invalid_requests(self):
        for value in (None, [], "", "{}", "null", "bad", "[NaN]", "[Infinity]"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                descriptive_statistics(value, "v")
        for attribute in (None, 0, True, "", " \n"):
            with self.subTest(attribute=attribute), self.assertRaises(ValueError):
                descriptive_statistics("[]", attribute)

    def test_json_output(self):
        text = '[{"v": 3}, {"v": 7}]'
        self.assertEqual(json.loads(descriptive_statistics_json(text, "v")),
                         descriptive_statistics(text, "v"))

    def test_notebook_standalone_execution(self):
        notebook = json.loads((ROOT / "notebooks" / "descriptive_statistics.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(c["execution_count"] is None and c["outputs"] == [] for c in cells))
        implementation = next(c for c in cells if "implementation" in c["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]),
                         (ROOT / "notebooks" / "descriptive_statistics.py").read_text(encoding="utf-8"))
        parameters = next(c for c in cells if "parameters" in c["metadata"].get("tags", []))
        sample = '[{"amount": 2}, {"amount": 8}, {"amount": null}]'
        namespace = {"__name__": "__main__"}
        for cell in cells:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["records_json"] = sample
                namespace["attribute"] = "amount"
        self.assertEqual(json.loads(namespace["statistics_json"]),
                         descriptive_statistics(sample, "amount"))


if __name__ == "__main__":
    unittest.main()
