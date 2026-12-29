import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "notebooks"))
from narrative_search import narrative_search, narrative_search_json


class NarrativeSearchTests(unittest.TestCase):
    def search(self, records, include, exclude=None, whole_word=False, context_chars=80):
        return narrative_search(
            json.dumps(records, ensure_ascii=False, separators=(",", ":")),
            json.dumps(include, ensure_ascii=False),
            json.dumps(exclude or [], ensure_ascii=False),
            whole_word, context_chars,
        )

    def test_punctuation_and_configurable_whole_word_boundaries(self):
        text = "cat cats cat's (cat), bobcat"
        records = [{"id": "case-1", "narrative": text}]
        substring = self.search(records, ["CAT"])
        self.assertEqual([m["start"] for m in substring["matches"]], [0, 4, 9, 16, 25])

        whole = self.search(records, ["cat"], whole_word=True)
        self.assertEqual([m["start"] for m in whole["matches"]], [0, 9, 16])
        self.assertTrue(all(m["record_id"] == "case-1" for m in whole["matches"]))

    def test_unicode_casefold_source_offsets_and_no_normalization(self):
        text = "Straße—CAFÉ cafe\u0301"
        records = [{"id": 17, "narrative": text}]
        result = self.search(records, ["STRASSE", "ss", "café"], whole_word=True,
                             context_chars=0)
        self.assertEqual(
            [(m["term"], m["start"], m["end"]) for m in result["matches"]],
            [("STRASSE", 0, 6), ("café", 7, 11)],
        )
        self.assertEqual(result["matches"][0]["context"], text[:6])
        self.assertEqual(result["matches"][0]["record_id"], 17)
        expanded = self.search([{"id": "sharp-s", "narrative": "ß"}], ["ss", "s"],
                               whole_word=True)
        self.assertEqual([(m["term"], m["start"], m["end"]) for m in expanded["matches"]],
                         [("ss", 0, 1)])

    def test_overlapping_terms_and_occurrences_are_kept_in_source_order(self):
        result = self.search([{"id": "x", "narrative": "banana"}], ["ana", "nan"])
        self.assertEqual(
            [(m["term"], m["start"], m["end"]) for m in result["matches"]],
            [("ana", 1, 4), ("nan", 2, 5), ("ana", 3, 6)],
        )
        self.assertEqual((result["matched_record_count"], result["match_count"]), (1, 3))

    def test_exclusion_removes_whole_record_and_counts_it(self):
        result = self.search([
            {"id": "excluded", "narrative": "Theft reported; false report later."},
            {"id": "kept", "narrative": "THEFT reported."},
        ], ["theft"], ["FALSE REPORT"], whole_word=True)
        self.assertEqual(result["excluded_count"], 1)
        self.assertEqual([match["record_id"] for match in result["matches"]], ["kept"])
        self.assertEqual(result["matched_record_count"], 1)

    def test_context_is_bounded_and_offsets_slice_original_text(self):
        text = "0123456789 needle abcdefghij"
        result = self.search([{"id": "c", "narrative": text}], ["NEEDLE"], context_chars=3)
        match = result["matches"][0]
        self.assertEqual((match["start"], match["end"]), (11, 17))
        self.assertEqual((match["context_start"], match["context_end"]), (8, 20))
        self.assertEqual(match["context"], text[8:20])

    def test_zero_results_and_explicit_record_accounting(self):
        result = self.search([
            {"id": "valid", "narrative": "nothing relevant"},
            {"id": "absent"},
            {"id": "null", "narrative": None},
            {"id": "blank", "narrative": " \t"},
            {"narrative": "missing id"},
            None,
            {"id": "wrong-type", "narrative": 12},
            {"id": "too-long", "narrative": "x" * 50_001},
        ], ["needle"])
        self.assertEqual((result["total_records"], result["valid_count"],
                          result["missing_count"], result["invalid_count"]), (8, 1, 3, 4))
        self.assertEqual(result["total_records"], result["valid_count"] +
                         result["missing_count"] + result["invalid_count"])
        self.assertEqual((result["matched_record_count"], result["match_count"],
                          result["matches"]), (0, 0, []))

    def test_context_and_result_limits_fail_explicitly(self):
        for value in (-1, 201, True, 1.5, "2"):
            with self.subTest(context_chars=value), self.assertRaises(ValueError):
                self.search([], ["x"], context_chars=value)
        with self.assertRaisesRegex(ValueError, "10000-match"):
            self.search([{"id": "many", "narrative": "a" * 10_001}], ["a"])

    def test_text_work_and_record_limits_fail_explicitly(self):
        records = [{"id": str(i), "narrative": "a" * 50_000} for i in range(9)]
        with self.assertRaisesRegex(ValueError, "400000-character"):
            self.search(records, ["missing"])
        with self.assertRaisesRegex(ValueError, "5000 records"):
            self.search([{}] * 5_001, ["x"])

        expanded = "\u0390" * 40_000
        expanded_records = [{"id": str(i), "narrative": expanded} for i in range(5)]
        include = ["include" + str(i) for i in range(20)]
        exclude = ["exclude" + str(i) for i in range(20)]
        with self.assertRaisesRegex(ValueError, "work limit"):
            self.search(expanded_records, include, exclude)

    def test_invalid_json_schemas_and_parameter_types(self):
        for text in (None, "", "{}", "null", "not-json", "[NaN]",
                     '[{"id":"a","id":"b","narrative":"x"}]'):
            with self.subTest(records=text), self.assertRaises(ValueError):
                narrative_search(text, '["x"]')
        for records, include, exclude, whole_word, context in (
            ("{}", '["x"]', "[]", False, 0),
            ("[]", "[]", "[]", False, 0),
            ("[]", '[" "]', "[]", False, 0),
            ("[]", '["x", "X"]', "[]", False, 0),
            ("[]", '["x"]', "{}", False, 0),
            ("[]", '["x"]', "[]", 1, 0),
            ("[]", '["x"]', "[]", False, True),
        ):
            with self.subTest(include=include, exclude=exclude), self.assertRaises(ValueError):
                narrative_search(records, include, exclude, whole_word, context)
        for include in ('["' + ("x" * 101) + '"]',
                        json.dumps(["phrase" + str(index) for index in range(21)])):
            with self.subTest(include_limit=len(include)), self.assertRaises(ValueError):
                narrative_search("[]", include)

    def test_json_output(self):
        text = '[{"id":"one","narrative":"Needle"}]'
        self.assertEqual(json.loads(narrative_search_json(text, '["needle"]')),
                         narrative_search(text, '["needle"]'))

    def test_notebook_embeds_and_executes_the_source_implementation(self):
        notebook = json.loads((ROOT / "notebooks" / "narrative_search.ipynb").read_text(encoding="utf-8"))
        self.assertEqual(notebook["nbformat"], 4)
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertTrue(all(cell["execution_count"] is None and cell["outputs"] == []
                            for cell in cells))
        implementation = next(cell for cell in cells
                              if "implementation" in cell["metadata"].get("tags", []))
        source = (ROOT / "notebooks" / "narrative_search.py").read_text(encoding="utf-8")
        self.assertEqual("".join(implementation["source"]), source)
        namespace = {"__name__": "__main__"}
        for cell in cells:
            exec(compile("".join(cell["source"]), "<notebook>", "exec"), namespace)
        self.assertEqual(json.loads(namespace["search_results_json"]),
                         narrative_search(namespace["records_json"],
                                          namespace["include_terms_json"],
                                          namespace["exclude_terms_json"],
                                          namespace["whole_word"],
                                          namespace["context_chars"]))


if __name__ == "__main__":
    unittest.main()