import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
import series_candidates as prototype


def record(source_record_id, timestamp, x, y):
    return {
        "source_record_id": source_record_id,
        "timestamp": timestamp,
        "x": x,
        "y": y,
    }


def calculate(records, max_time_seconds=10, max_distance_meters=5,
              synthetic_data=True, **kwargs):
    return prototype.series_candidates(
        json.dumps(records, separators=(",", ":")),
        max_time_seconds,
        max_distance_meters,
        synthetic_data=synthetic_data,
        **kwargs
    )


class SeriesCandidatesTests(unittest.TestCase):
    def test_synthetic_declaration_is_required_and_strict_in_both_entrypoints(self):
        records_json = "[]"
        for entrypoint in (
            prototype.series_candidates,
            prototype.series_candidates_json,
        ):
            with self.subTest(entrypoint=entrypoint.__name__):
                with self.assertRaises(TypeError):
                    entrypoint(records_json, 1, 1)
                for declaration in (False, None, 1, "true"):
                    with self.subTest(declaration=declaration):
                        with self.assertRaisesRegex(ValueError, "boolean True"):
                            entrypoint(
                                records_json, 1, 1, synthetic_data=declaration
                            )
                result = entrypoint(
                    records_json, 1, 1, synthetic_data=True
                )
                if isinstance(result, str):
                    result = json.loads(result)
                self.assertEqual(result["input_counts"]["records"], 0)

    def test_binary_floating_point_boundary_limitation_is_returned(self):
        result = calculate([])
        self.assertIn("binary floating-point", result["numeric_precision"])
        self.assertIn("may round", result["numeric_precision"])
        self.assertIn("Decimal(str(float(max_time_seconds)))",
                      result["pair_rule"])
        self.assertIn("math.hypot", result["pair_rule"])
        self.assertIn("reported elapsed_seconds is a float",
                      result["numeric_precision"])
        self.assertTrue(any(
            "binary floating-point" in warning
            and "rounding near the distance boundary" in warning
            and "Time inclusion instead compares Decimal" in warning
            for warning in result["warnings"]
        ))

    def test_hand_calculated_positive_and_negative_pairs(self):
        records = [
            record("syn-a", "2024-01-01T00:00:00Z", 0, 0),
            record("syn-b", "2024-01-01T00:00:10Z", 3, 4),
            record("syn-c", "2024-01-01T00:00:11Z", 20, 0),
            record("syn-d", "2024-01-01T00:00:30Z", 0, 0),
            record("syn-alone", "2024-01-01T00:00:00Z", 100, 100),
        ]
        result = calculate(records)
        self.assertEqual(result["pairs"], [{
            "left_input_index": 0,
            "right_input_index": 1,
            "left_source_record_id": "syn-a",
            "right_source_record_id": "syn-b",
            "elapsed_seconds": 10.0,
            "distance_meters": 5.0,
        }])
        self.assertEqual(result["candidate_groups"], [{
            "candidate_group_index": 0,
            "source_record_ids": ["syn-a", "syn-b"],
            "member_count": 2,
            "qualifying_pair_count": 1,
        }])
        self.assertEqual(result["unmatched_singletons"], [
            "syn-c", "syn-d", "syn-alone"
        ])
        self.assertEqual(result["input_counts"], {
            "records": 5,
            "qualifying_pairs": 1,
            "candidate_groups": 1,
            "unmatched_singletons": 3,
        })

    def test_both_inclusive_threshold_boundaries_and_negative_cases(self):
        records = [
            record("origin", "2024-01-01T00:00:00Z", 0, 0),
            record("edge", "2024-01-01T00:00:10Z", 3, 4),
            record("too-far", "2024-01-01T01:00:10Z", 3, 4.0001),
            record("too-late", "2024-01-01T00:00:10.000001Z", 100, 100),
        ]
        result = calculate(records, max_time_seconds=10, max_distance_meters=5)
        self.assertEqual(
            [(pair["left_source_record_id"], pair["right_source_record_id"])
             for pair in result["pairs"]],
            [("origin", "edge")],
        )
        self.assertEqual(result["pairs"][0]["elapsed_seconds"], 10.0)
        self.assertEqual(result["pairs"][0]["distance_meters"], 5.0)

    def test_components_are_transitive_and_report_only_direct_pair_metrics(self):
        records = [
            record("a", "2024-01-01T00:00:00Z", 0, 0),
            record("b", "2024-01-01T00:00:01Z", 4, 0),
            record("c", "2024-01-01T00:00:02Z", 8, 0),
        ]
        result = calculate(records, max_time_seconds=2, max_distance_meters=4)
        self.assertEqual(
            [(pair["left_source_record_id"], pair["right_source_record_id"])
             for pair in result["pairs"]],
            [("a", "b"), ("b", "c")],
        )
        self.assertEqual(result["candidate_groups"][0]["source_record_ids"],
                         ["a", "b", "c"])
        self.assertEqual(result["candidate_groups"][0]["qualifying_pair_count"], 2)
        self.assertNotIn(("a", "c"), [
            (pair["left_source_record_id"], pair["right_source_record_id"])
            for pair in result["pairs"]
        ])
        self.assertTrue(any("not directly similar" in warning
                            for warning in result["warnings"]))

    def test_utc_timestamp_instants_fractional_seconds_and_empty_input(self):
        records = [
            record("utc-a", "2024-01-01T00:00:00Z", 0, 0),
            record("utc-b", "2024-01-01T00:00:00.500000Z", 0, 0),
        ]
        result = calculate(records, max_time_seconds=0.5)
        self.assertEqual(result["pairs"][0]["elapsed_seconds"], 0.5)
        self.assertEqual(calculate([], max_time_seconds=1)["input_counts"], {
            "records": 0,
            "qualifying_pairs": 0,
            "candidate_groups": 0,
            "unmatched_singletons": 0,
        })

    def test_missing_invalid_duplicate_and_nonfinite_inputs_are_rejected(self):
        valid = record("syn-a", "2024-01-01T00:00:00Z", 0, 0)
        invalid_json = (
            "", "[", "{}", '[{"source_record_id":"x","source_record_id":"y"}]',
            '[{"source_record_id":"x","timestamp":"2024-01-01T00:00:00Z",'
            '"x":NaN,"y":0}]',
        )
        for value in invalid_json:
            with self.subTest(value=value), self.assertRaises(ValueError):
                prototype.series_candidates(value, 1, 1, synthetic_data=True)

        invalid_records = (
            [{key: value for key, value in valid.items() if key != "x"}],
            [dict(valid, extra="not allowed")],
            [dict(valid, source_record_id="")],
            [dict(valid, source_record_id=" padded ")],
            [dict(valid, source_record_id="bad\nid")],
            [dict(valid, timestamp="2024-01-01T00:00:00+00:00")],
            [dict(valid, timestamp="2024-02-30T00:00:00Z")],
            [dict(valid, x=True)],
            [dict(valid, x=float("inf"))],
            [dict(valid, y=prototype.MAX_COORDINATE_MAGNITUDE_METERS + 1)],
            [valid, dict(valid)],
        )
        for rows in invalid_records:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                calculate(rows)

        for invalid in (None, "1", True, 0, -1, float("inf"),
                        prototype.MAX_TIME_THRESHOLD_SECONDS + 1):
            with self.subTest(time_threshold=invalid), self.assertRaises(ValueError):
                prototype.series_candidates("[]", invalid, 1, synthetic_data=True)
        for invalid in (None, "1", True, 0, -1, float("nan"),
                        prototype.MAX_DISTANCE_THRESHOLD_METERS + 1):
            with self.subTest(distance_threshold=invalid), self.assertRaises(ValueError):
                prototype.series_candidates("[]", 1, invalid, synthetic_data=True)

    def test_record_and_json_caps_fail_closed(self):
        records = [
            record("syn-" + str(index), "2024-01-01T00:00:00Z", 0, 0)
            for index in range(3)
        ]
        self.assertEqual(
            calculate(records[:2], max_records=2)["input_counts"]["records"], 2
        )
        self.assertEqual(
            prototype.series_candidates(
                "[]", 1, 1, synthetic_data=True, max_records=0
            )["input_counts"]["records"],
            0,
        )
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(records, max_records=2)
        with self.assertRaises(ValueError):
            prototype.series_candidates(
                " " * (prototype.MAX_RECORDS_JSON_CHARACTERS + 1),
                1,
                1,
                synthetic_data=True,
            )
        too_many = [
            record("syn-" + str(index), "2024-01-01T00:00:00Z", 0, 0)
            for index in range(prototype.MAX_RECORDS + 1)
        ]
        with self.assertRaisesRegex(ValueError, "no partial result"):
            calculate(too_many)
        for invalid in (None, True, -1, 1.0, prototype.MAX_RECORDS + 1):
            with self.subTest(max_records=invalid), self.assertRaises(ValueError):
                prototype.series_candidates(
                    "[]", 1, 1, synthetic_data=True, max_records=invalid
                )

    def test_output_cap_and_json_wrapper(self):
        many = [
            record("x" * (prototype.MAX_RECORD_ID_CHARACTERS - len(str(index)))
                   + str(index),
                   "2024-01-01T00:00:00Z", 0, 0)
            for index in range(prototype.MAX_RECORDS)
        ]
        with self.assertRaisesRegex(ValueError, "output exceeds"):
            calculate(many, max_time_seconds=1, max_distance_meters=1)

        input_json = json.dumps([record("syn-a", "2024-01-01T00:00:00Z", 0, 0)])
        output_json = prototype.series_candidates_json(
            input_json, 1, 1, synthetic_data=True
        )
        parsed = json.loads(output_json)
        self.assertEqual(
            parsed,
            prototype.series_candidates(input_json, 1, 1, synthetic_data=True),
        )
        self.assertEqual(output_json, json.dumps(parsed, separators=(",", ":")))

    def test_reproducibility_source_ids_parameters_and_limitations(self):
        records = [
            record("source-z", "2024-01-01T00:00:00Z", 0, 0),
            record("source-a", "2024-01-01T00:00:01Z", 1, 0),
            record("source-alone", "2024-01-01T00:01:00Z", 100, 0),
        ]
        original_json = json.dumps(records, separators=(",", ":"))
        first = prototype.series_candidates(
            original_json, 2, 1, synthetic_data=True
        )
        second = prototype.series_candidates(
            original_json, 2, 1, synthetic_data=True
        )
        self.assertEqual(first, second)
        self.assertEqual(original_json, json.dumps(records, separators=(",", ":")))
        self.assertEqual(first["candidate_groups"][0]["source_record_ids"],
                         ["source-z", "source-a"])
        self.assertEqual(first["pairs"][0]["left_source_record_id"], "source-z")
        self.assertEqual(first["pairs"][0]["right_source_record_id"], "source-a")
        self.assertEqual(first["parameters"]["max_time_seconds"], 2.0)
        self.assertEqual(first["parameters"]["max_distance_meters"], 1.0)
        for phrase in ("not verified", "not identity resolution",
                       "statistical significance", "prediction",
                       "evidence of relationships", "validated series detection",
                       "vendor equivalence"):
            with self.subTest(phrase=phrase):
                self.assertTrue(
                    any(phrase.lower() in text.lower()
                        for text in first["warnings"] + [
                            first["scope"], first["interpretation"]
                        ])
                )


if __name__ == "__main__":
    unittest.main()
