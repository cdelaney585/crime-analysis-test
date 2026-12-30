import json
import pathlib
import sys
import unittest
from decimal import Decimal


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from spatial_grid_aggregation import spatial_grid_aggregation, spatial_grid_aggregation_json


class SpatialGridAggregationTests(unittest.TestCase):
    def test_half_open_edges_and_negative_coordinates(self):
        points = [
            {"x_m": 0, "y_m": 0},
            {"x_m": 9.999, "y_m": 9.999},
            {"x_m": 10, "y_m": 10},
            {"x_m": -0.001, "y_m": -0.001},
            {"x_m": -10, "y_m": -10},
            {"x_m": -10.001, "y_m": -10.001},
        ]
        result = spatial_grid_aggregation(json.dumps(points), cell_size_m=10)
        indexed = {(cell["column_index"], cell["row_index"]): cell for cell in result["cells"]}
        self.assertEqual(
            {key: cell["count"] for key, cell in indexed.items()},
            {(0, 0): 2, (1, 1): 1, (-1, -1): 2, (-2, -2): 1},
        )
        self.assertEqual(indexed[(-1, -1)]["bounds"], {
            "min_x_m": -10, "min_y_m": -10, "max_x_m": 0, "max_y_m": 0,
        })
        self.assertEqual(result["cell_edge_convention"],
                         "[min_x_m, max_x_m) x [min_y_m, max_y_m)")
        self.assertEqual(result["total_points"], result["aggregated_points"])

    def test_custom_origin_and_repeat_counts(self):
        result = spatial_grid_aggregation(
            '[{"x_m":-4.5,"y_m":2},{"x_m":-4.5,"y_m":2},{"x_m":5.5,"y_m":12}]',
            cell_size_m=10,
            origin_x_m=5.5,
            origin_y_m=2,
        )
        self.assertEqual(result["cells"], [
            {"column_index": -1, "row_index": 0, "count": 2,
             "bounds": {"min_x_m": -4.5, "min_y_m": 2, "max_x_m": 5.5, "max_y_m": 12}},
            {"column_index": 0, "row_index": 1, "count": 1,
             "bounds": {"min_x_m": 5.5, "min_y_m": 12, "max_x_m": 15.5, "max_y_m": 22}},
        ])
        self.assertEqual((result["total_points"], result["aggregated_points"], result["cell_count"]),
                         (3, 3, 2))
        empty = spatial_grid_aggregation("[]")
        self.assertEqual((empty["total_points"], empty["aggregated_points"], empty["cells"]),
                         (0, 0, []))

    def test_json_is_compact_deterministic_and_cells_are_sorted(self):
        points = '[{"x_m":10,"y_m":0},{"x_m":-1,"y_m":0},{"x_m":0,"y_m":0}]'
        output = spatial_grid_aggregation_json(points, cell_size_m=10)
        self.assertEqual(output, spatial_grid_aggregation_json(points, cell_size_m=10))
        result = json.loads(output)
        self.assertEqual([(c["column_index"], c["row_index"]) for c in result["cells"]],
                         [(-1, 0), (0, 0), (1, 0)])
        self.assertNotIn(": ", output)
        self.assertEqual(sum(cell["count"] for cell in result["cells"]), len(json.loads(points)))

    def test_invalid_json_and_point_records_fail_instead_of_being_dropped(self):
        invalid_inputs = (
            None, [], "", "{}", "null", "[", "[NaN]", "[Infinity]",
            '[{"x_m":1,"x_m":2,"y_m":0}]', "[null]", "[1]",
            '[{"x_m":0}]', '[{"y_m":0}]', '[{"x_m":"1","y_m":0}]',
            '[{"x_m":true,"y_m":0}]', '[{"x_m":0,"y_m":false}]',
            '[{"x_m":0,"y_m":1e1001}]', "[" * 1100 + "]" * 1100,
            '[{"x_m":1e-999999999,"y_m":0}]',
            '[{"x_m":1000000000.00000000000000000001,"y_m":0}]',
            '[{"x_m":' + "9" * 65 + ',"y_m":0}]',
        )
        for points in invalid_inputs:
            with self.subTest(points=str(points)[:80]), self.assertRaises(ValueError):
                spatial_grid_aggregation(points)

    def test_parameters_and_coordinate_limits_are_strict(self):
        for value in (None, "10", True, float("nan"), float("inf"), 0, -1,
                      0.0009, 1_000_000_001):
            with self.subTest(cell_size_m=value), self.assertRaises(ValueError):
                spatial_grid_aggregation("[]", cell_size_m=value)
        for name, value in (("origin_x_m", float("-inf")), ("origin_y_m", True),
                            ("origin_x_m", 1_000_000_001),
                            ("origin_x_m", Decimal("1000000000.00000000000000000001")),
                            ("origin_x_m", Decimal("1e-999999999"))):
            with self.subTest(parameter=name, value=value), self.assertRaises(ValueError):
                spatial_grid_aggregation("[]", **{name: value})
        for point in (
            {"x_m": 1_000_000_000.001, "y_m": 0},
            {"x_m": 0, "y_m": -1_000_000_000.001},
        ):
            with self.subTest(point=point), self.assertRaises(ValueError):
                spatial_grid_aggregation(json.dumps([point]))

    def test_input_size_and_point_count_limits(self):
        self.assertEqual(spatial_grid_aggregation("[]")["total_points"], 0)
        with self.assertRaises(ValueError):
            spatial_grid_aggregation(" " * 1_000_001)
        too_many_points = json.dumps([{"x_m": 0, "y_m": 0}] * 10_001)
        with self.assertRaises(ValueError):
            spatial_grid_aggregation(too_many_points)
        self.assertEqual(spatial_grid_aggregation(
            json.dumps([{"x_m": 0, "y_m": 0}] * 10_000))["aggregated_points"], 10_000)

    def test_notebook_implementation_matches_and_runs_standalone(self):
        notebook = json.loads(
            (ROOT / "notebooks" / "spatial_grid_aggregation.ipynb").read_text(encoding="utf-8")
        )
        self.assertEqual(notebook["nbformat"], 4)
        code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["execution_count"] is None and cell["outputs"] == []
                            for cell in code_cells))
        implementation = next(
            cell for cell in code_cells
            if "implementation" in cell["metadata"].get("tags", [])
        )
        source = (ROOT / "notebooks" / "spatial_grid_aggregation.py").read_text(encoding="utf-8")
        self.assertEqual("".join(implementation["source"]), source)

        namespace = {"__name__": "__main__"}
        sample = '[{"x_m":0,"y_m":0},{"x_m":10,"y_m":0},{"x_m":-0.1,"y_m":0}]'
        parameters = next(
            cell for cell in code_cells if "parameters" in cell["metadata"].get("tags", [])
        )
        for cell in code_cells:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["points_json"] = sample
                namespace["cell_size_m"] = 10
        output = json.loads(namespace["aggregation_json"])
        self.assertEqual(output["total_points"], 3)
        self.assertEqual(output["aggregated_points"], 3)
        self.assertEqual([(cell["column_index"], cell["count"]) for cell in output["cells"]],
                         [(-1, 1), (0, 1), (1, 1)])


if __name__ == "__main__":
    unittest.main()
