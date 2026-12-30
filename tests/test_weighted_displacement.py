import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from weighted_displacement import MAX_VALUE, weighted_displacement


class WeightedDisplacementTests(unittest.TestCase):
    def test_positive_and_negative_wdd_with_increasing_buffer(self):
        # Changes are -10, +2, -5: (-10 - -5) + (2 - -5) = 2.
        result = weighted_displacement((30, 20), (10, 12), (30, 25), 2, 2)
        self.assertEqual(result, {
            "intervention_change": -10, "buffer_change": 2,
            "comparison_change": -5, "local_difference": -5,
            "buffer_difference": 7, "wdd": 2, "exposure": 2,
            "wdd_per_exposure_unit": 1.0,
        })
        # -20 + 4 - 2*0 = -16; per day = -8.
        result = weighted_displacement((40, 20), (10, 14), (30, 30), 2, 2)
        self.assertEqual((result["local_difference"], result["buffer_difference"],
                          result["wdd"], result["wdd_per_exposure_unit"]),
                         (-20, 4, -16, -8.0))

    def test_zero_counts_zero_wdd_and_upper_boundary(self):
        result = weighted_displacement([0, 0], [0, 0], [0, 0], 1, 1)
        self.assertEqual(result["wdd"], 0)
        self.assertEqual(result["wdd_per_exposure_unit"], 0)
        result = weighted_displacement((0, MAX_VALUE), (MAX_VALUE, 0),
                                       (0, 0), MAX_VALUE, MAX_VALUE)
        self.assertEqual(result["wdd"], 0)
        self.assertEqual(result["wdd_per_exposure_unit"], 0)
        result = weighted_displacement((0, MAX_VALUE), (0, MAX_VALUE),
                                       (MAX_VALUE, 0), 1, 1)
        self.assertEqual(result["wdd"], 4_000_000_000)

    def test_zero_unequal_and_invalid_exposures_are_rejected(self):
        for before, after in ((0, 0), (1, 0), (1, 2), (-1, -1),
                              (True, True), (1.0, 1.0), ("1", "1"),
                              (None, None), (MAX_VALUE + 1, MAX_VALUE + 1)):
            with self.subTest(before=before, after=after):
                with self.assertRaises(ValueError):
                    weighted_displacement((1, 1), (1, 1), (1, 1), before, after)

    def test_malformed_and_invalid_counts_are_rejected_in_each_area(self):
        invalid = (None, "12", {}, [], [1], [1, 2, 3], [1, -1],
                   [True, 1], [1.0, 1], ["1", 1], [None, 1],
                   [float("nan"), 1], [float("inf"), 1],
                   [MAX_VALUE + 1, 1])
        for area in range(3):
            for counts in invalid:
                args = [[1, 2], [1, 2], [1, 2]]
                args[area] = counts
                with self.subTest(area=area, counts=counts):
                    with self.assertRaises(ValueError):
                        weighted_displacement(*args, 1, 1)

    def test_notebook_is_standalone_unexecuted_and_embeds_exact_implementation(self):
        notebook = json.loads((ROOT / "notebooks" / "weighted_displacement.ipynb")
                              .read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        cells = notebook["cells"]
        implementation = (ROOT / "notebooks" / "weighted_displacement.py").read_text(
            encoding="utf-8").replace("\r\n", "\n")
        code = ["".join(cell["source"]) for cell in cells if cell["cell_type"] == "code"]
        self.assertIn(implementation, code)
        for cell in cells:
            if cell["cell_type"] == "code":
                self.assertEqual(cell["outputs"], [])
                self.assertIsNone(cell["execution_count"])
        namespace = {}
        for source in code:
            exec(compile(source, "<notebook>", "exec"), namespace)
        self.assertEqual(namespace["result"]["wdd"], -16)
        self.assertEqual(namespace["weighted_displacement"](
            (30, 20), (10, 12), (30, 25), 2, 2),
            weighted_displacement((30, 20), (10, 12), (30, 25), 2, 2))
        with self.assertRaises(ValueError):
            namespace["weighted_displacement"]((0, 0), (0, 0), (0, 0), 0, 0)


if __name__ == "__main__":
    unittest.main()
