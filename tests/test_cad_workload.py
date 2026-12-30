import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from cad_workload import cad_workload, cad_workload_json


def run(records):
    return cad_workload(json.dumps(records))


def assignment(group, assigned_at, cleared_at):
    return {
        "group": group,
        "assigned_at": assigned_at,
        "cleared_at": cleared_at,
    }


class CadWorkloadTests(unittest.TestCase):
    def test_offsets_are_converted_to_utc_and_groups_are_exact(self):
        result = run([
            assignment("Alpha", "2024-01-01T23:59:00Z",
                       "2024-01-02T01:01:00+01:00"),
            assignment("alpha", "2024-01-02T00:00:00-05:00",
                       "2024-01-02T05:02:00Z"),
        ])
        self.assertEqual(result["groups"], [
            {"group": "Alpha", "assignment_count": 1,
             "counts": {"valid": 1, "missing": 0, "invalid": 0,
                        "negative": 0, "over_limit": 0},
             "occupied_seconds": 120.0},
            {"group": "alpha", "assignment_count": 1,
             "counts": {"valid": 1, "missing": 0, "invalid": 0,
                        "negative": 0, "over_limit": 0},
             "occupied_seconds": 120.0},
        ])

    def test_overlapping_assignments_are_summed_per_input_row(self):
        result = run([
            assignment("A", "2024-01-01T00:00:00Z",
                       "2024-01-01T00:10:00Z"),
            assignment("A", "2024-01-01T00:05:00Z",
                       "2024-01-01T00:15:00Z"),
        ])
        group = result["groups"][0]
        self.assertEqual(group["assignment_count"], 2)
        self.assertEqual(group["occupied_seconds"], 1200)
        self.assertIn("summed, not deduplicated", result["overlap_semantics"])
        self.assertIn("not staffing", result["interpretation"])
        self.assertIn("availability", result["interpretation"])
        self.assertIn("coverage", result["interpretation"])
        self.assertIn("causal performance", result["interpretation"])

    def test_missing_invalid_and_invalid_precedence_are_counted(self):
        result = run([
            {"group": "G"},
            assignment("G", None, "2024-01-01T00:00:00Z"),
            assignment("G", "bad", None),
            assignment("G", "2024-01-01T00:00:00Z",
                       "not-a-timestamp"),
            assignment("Other", "2024-01-01T00:00:00Z",
                       "2024-01-01T00:00:00Z"),
        ])
        self.assertEqual(result["totals"], {
            "valid": 1, "missing": 2, "invalid": 2,
            "negative": 0, "over_limit": 0,
        })
        self.assertEqual(result["groups"][0]["counts"]["missing"], 2)
        self.assertEqual(result["groups"][0]["counts"]["invalid"], 2)
        self.assertEqual(result["groups"][1]["occupied_seconds"], 0)

    def test_negative_zero_and_over_limit_intervals(self):
        result = run([
            assignment("G", "2024-01-01T00:01:00Z",
                       "2024-01-01T00:00:59.999999Z"),
            assignment("G", "2024-01-01T00:00:00Z",
                       "2024-01-01T00:00:00Z"),
            assignment("G", "2024-01-01T00:00:00Z",
                       "2024-01-08T00:00:00Z"),
            assignment("G", "2024-01-01T00:00:00Z",
                       "2024-01-08T00:00:00.000001Z"),
        ])
        self.assertEqual(result["totals"], {
            "valid": 2, "missing": 0, "invalid": 0,
            "negative": 1, "over_limit": 1,
        })
        self.assertEqual(result["groups"][0]["occupied_seconds"], 604800)

    def test_timestamp_validation_matches_strict_response_time_convention(self):
        invalid_timestamps = (
            "2024-01-01", "2024-01-01T00:00:00", "2024-01-01T00:00:60Z",
            "2024-02-30T00:00:00Z", "2024-01-01T00:00:00.1234567Z",
            "2024-01-01T00:00:00z", "2024-01-01T00:00:00-00:00",
            "2024-01-01T00:00:00+14:01", "2024-01-01T00:00:00+13:60",
            "0001-01-01T00:00:00+14:00",
        )
        for value in invalid_timestamps:
            with self.subTest(value=value):
                result = run([assignment("G", value, "2024-01-01T00:00:00Z")])
                self.assertEqual(result["totals"]["invalid"], 1)

    def test_json_and_work_limits_reject_without_returning_a_partial_summary(self):
        bad_payloads = (
            None, 42, "{}", "[null]", '[{"group":"G","group":"H"}]',
            '[{"group":"G","assigned_at":NaN}]', "[", " " * 1_000_001,
            "[" * 1001 + "]" * 1001,
        )
        for payload in bad_payloads:
            with self.subTest(payload=str(payload)[:40]):
                with self.assertRaises(ValueError):
                    cad_workload(payload)
        with self.assertRaises(ValueError):
            run([assignment("G", "", "")] * 10_001)
        self.assertEqual(run([assignment("G", "", "")] * 10_000)
                         ["total_assignments"], 10_000)
        with self.assertRaises(ValueError):
            run([assignment(" ", "", "")])
        with self.assertRaises(ValueError):
            run([assignment("x" * 257, "", "")])
        with self.assertRaises(ValueError):
            run([assignment("group-%d" % index, "", "")
                 for index in range(1001)])
        self.assertEqual(json.loads(cad_workload_json("[]"))["groups"], [])

    def test_notebook_embeds_and_runs_identical_unexecuted_implementation(self):
        notebook_path = ROOT / "notebooks" / "cad_workload.ipynb"
        notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        code = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["outputs"] == [] and cell["execution_count"] is None
                            for cell in code))
        implementation = next(
            cell for cell in code
            if "implementation" in cell["metadata"].get("tags", [])
        )
        self.assertEqual(
            "".join(implementation["source"]),
            (ROOT / "notebooks" / "cad_workload.py").read_text(encoding="utf-8"),
        )
        parameters = next(
            cell for cell in code if "parameters" in cell["metadata"].get("tags", [])
        )
        records = [
            assignment("Synthetic A", "2024-01-01T00:00:00Z",
                       "2024-01-01T00:02:00Z"),
            assignment("Synthetic A", "2024-01-01T00:01:00Z",
                       "2024-01-01T00:03:00Z"),
        ]
        namespace = {"__name__": "__main__"}
        for cell in code:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
            if cell is parameters:
                namespace["records_json"] = json.dumps(records)
        self.assertEqual(json.loads(namespace["result_json"]), run(records))


if __name__ == "__main__":
    unittest.main()
