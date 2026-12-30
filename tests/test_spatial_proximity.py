import contextlib
import io
import json
import pathlib
import sys
import unittest
from decimal import Decimal
from unittest.mock import patch


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
import spatial_proximity as prototype


def point(identifier, x=0, y=0):
    return {"id": identifier, "x_m": x, "y_m": y}


def calculate(incidents, references, distance=5, **kwargs):
    return prototype.spatial_proximity(
        json.dumps(incidents), json.dumps(references), distance,
        coordinate_system=prototype.COORDINATE_SYSTEM, **kwargs,
    )


class SpatialProximityTests(unittest.TestCase):
    def test_inclusive_distance_zero_negative_coordinates_and_ties(self):
        result = calculate(
            [point("z", 100, 100), point("i", -1, -2)],
            [point("b", 2, 2), point("outside", 2, 2.00001),
             point("a", -4, -6), point("same", -1, -2)],
        )
        self.assertEqual(result["incidents"], [
            {"incident_id": "i", "nearby_count": 3, "references": [
                {"reference_id": "same", "distance_m": 0.0},
                {"reference_id": "a", "distance_m": 5.0},
                {"reference_id": "b", "distance_m": 5.0},
            ]},
            {"incident_id": "z", "nearby_count": 0, "references": []},
        ])
        self.assertEqual((result["matched_incidents"], result["unmatched_valid_incidents"],
                          result["match_count"], result["pair_comparisons"]), (1, 1, 3, 8))
        zero = calculate([point("i")], [point("a"), point("b"), point("c", 0.001)], 0)
        self.assertEqual(zero["match_count"], 2)

    def test_exact_decimal_threshold_and_distance_order_before_float_rounding(self):
        result = prototype.spatial_proximity(
            '[{"id":"i","x_m":0,"y_m":0}]',
            '[{"id":"z","x_m":0.3,"y_m":0.4},'
            '{"id":"a","x_m":0.300000000000000000000000000001,"y_m":0.4}]',
            Decimal("0.5"), coordinate_system=prototype.COORDINATE_SYSTEM,
        )
        self.assertEqual(result["match_count"], 1)
        ordered = prototype.spatial_proximity(
            '[{"id":"i","x_m":0,"y_m":0}]',
            '[{"id":"a","x_m":1.000000000000000000001,"y_m":0},'
            '{"id":"z","x_m":1,"y_m":0}]',
            2, coordinate_system=prototype.COORDINATE_SYSTEM,
        )
        self.assertEqual([r["reference_id"] for r in ordered["incidents"][0]["references"]],
                         ["z", "a"])

    def test_missing_invalid_accounting_and_empty_inputs(self):
        records = [point("good"), {"id": "missing"}, point("null", None),
                   point("blank", " "), point("string", "1"), point("bool", True),
                   point("range", 1_000_000_001), point("both", None, [])]
        result = calculate(records, records)
        expected = {"total": 8, "valid": 1, "missing": 3, "invalid": 4}
        self.assertEqual(result["incident_counts"], expected)
        self.assertEqual(result["reference_counts"], expected)
        self.assertEqual(result["pair_comparisons"], 1)
        self.assertEqual(result["match_count"], 1)
        for incidents, references in (([], []), ([point("i")], []), ([], [point("r")])):
            empty = calculate(incidents, references)
            self.assertEqual(empty["match_count"], 0)
            self.assertEqual(empty["unmatched_valid_incidents"], len(incidents))

    def test_deterministic_permutations_and_compact_json(self):
        incidents = [point("z", 9, 0), point("A")]
        references = [point("b", 1, 0), point("a", -1, 0)]
        first = calculate(incidents, references)
        self.assertEqual(first, calculate(incidents[::-1], references[::-1]))
        output = prototype.spatial_proximity_json(
            json.dumps(incidents), json.dumps(references), 5,
            coordinate_system=prototype.COORDINATE_SYSTEM,
        )
        self.assertEqual(json.loads(output), first)
        self.assertNotIn(": ", output)

    def test_invalid_requests_fail_without_results(self):
        invalid = [
            None, [], "", "{}", "null", "[", "[NaN]", "[Infinity]",
            '[{"id":"a","x_m":1,"x_m":2}]',
            '[{"id":"a","x_m":1e1000}]',
            '[{"id":"a","x_m":1e-999999999}]',
            '[{"id":"a","x_m":' + "9" * 65 + "}]",
            "[" * 1100 + "]" * 1100, "[null]", "[1]",
            '[{}]', '[{"id":true}]', '[{"id":" "}]',
            json.dumps([{"id": "a" * 129}]),
            json.dumps([point("same"), {"id": "same"}]),
            " " * 1_000_001,
        ]
        for value in invalid:
            for side in ("incidents", "references"):
                with self.subTest(value=str(value)[:50], side=side), self.assertRaises(ValueError):
                    prototype.spatial_proximity(
                        value if side == "incidents" else "[]",
                        value if side == "references" else "[]",
                        5, coordinate_system=prototype.COORDINATE_SYSTEM,
                    )

    def test_parameter_validation_and_extremes(self):
        for distance in (None, "5", True, float("nan"), float("inf"),
                         Decimal("NaN"), Decimal("1e-99999999"),
                         -1, 1_000_000_001, Decimal("1000000000.00000000001")):
            with self.subTest(distance=distance), self.assertRaises(ValueError):
                calculate([], [], distance)
        for limit in (None, True, 0, -1, 1.0, "1", 10_001):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                calculate([], [], max_matches=limit)
        for crs in (None, "", "EPSG:4326", "EPSG:3857", "meters"):
            with self.subTest(crs=crs), self.assertRaises(ValueError):
                prototype.spatial_proximity("[]", "[]", 1, coordinate_system=crs)
        with self.assertRaises(TypeError):
            prototype.spatial_proximity("[]", "[]", 1)
        boundary = calculate([point("i", -1_000_000_000, 1_000_000_000)],
                             [point("r", 0, 1_000_000_000)], 1_000_000_000)
        self.assertEqual(boundary["match_count"], 1)

    def test_limits_fail_closed_and_accept_exact_bounds(self):
        many = [point(str(i), i * 10, 0) for i in range(1000)]
        self.assertEqual(calculate(many, [])["incident_counts"]["valid"], 1000)
        self.assertEqual(calculate([], many)["reference_counts"]["valid"], 1000)
        for incidents, references in ((many + [point("extra")], []),
                                     ([], many + [point("extra")]),
                                     (many[:501], many[:500])):
            with self.assertRaises(ValueError):
                calculate(incidents, references)
        with patch.object(prototype.math, "sqrt", side_effect=AssertionError("not a match")):
            result = calculate(many[:500], [point(str(i), i * 10, 1) for i in range(500)], 0)
        self.assertEqual(result["pair_comparisons"], 250_000)
        same = [point(str(i)) for i in range(100)]
        self.assertEqual(calculate(same, same, 0, max_matches=10_000)["match_count"], 10_000)
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(same, same + [point("extra")], 0, max_matches=10_000)
        self.assertEqual(calculate([point("i")], [point("r")], max_matches=1)["match_count"], 1)
        with self.assertRaisesRegex(ValueError, "max_matches"):
            calculate([point("i")], [point("a"), point("b")], max_matches=1)
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(same[:11], same)
        with self.assertRaisesRegex(ValueError, "250000 pairs"):
            calculate([{"id": str(i)} for i in range(501)], many[:500])
        padded = "[]" + " " * (1_000_000 - 2)
        self.assertEqual(prototype.spatial_proximity(
            padded, padded, 0, coordinate_system=prototype.COORDINATE_SYSTEM,
        )["match_count"], 0)

    def test_notebook_source_parity_and_standalone_execution(self):
        notebook = json.loads(
            (ROOT / "notebooks" / "spatial_proximity.ipynb").read_text(encoding="utf-8")
        )
        self.assertEqual(notebook["nbformat"], 4)
        cells = [c for c in notebook["cells"] if c["cell_type"] == "code"]
        self.assertTrue(all(c["execution_count"] is None and c["outputs"] == [] for c in cells))
        implementation = next(c for c in cells if "implementation" in c["metadata"].get("tags", []))
        self.assertEqual("".join(implementation["source"]),
                         (ROOT / "notebooks" / "spatial_proximity.py").read_text(encoding="utf-8"))
        parameters = next(c for c in cells if "parameters" in c["metadata"].get("tags", []))
        namespace = {"__name__": "__main__"}
        with contextlib.redirect_stdout(io.StringIO()):
            for cell in cells:
                exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
                if cell is parameters:
                    namespace.update(
                        incidents_json=json.dumps([point("i"), point("missing", None)]),
                        references_json=json.dumps([point("r", 3, 4)]), distance_m=5,
                    )
        self.assertEqual(json.loads(namespace["proximity_json"]),
                         calculate([point("i"), point("missing", None)], [point("r", 3, 4)]))
        with contextlib.redirect_stdout(io.StringIO()):
            clean_namespace = {"__name__": "__main__"}
            for cell in cells:
                exec(compile("".join(cell["source"]), "<notebook>", "exec"), clean_namespace)
        self.assertEqual(json.loads(clean_namespace["proximity_json"])["match_count"], 2)


if __name__ == "__main__":
    unittest.main()
