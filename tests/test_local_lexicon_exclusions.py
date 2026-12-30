import base64
import json
import pathlib
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


class LocalLexiconExclusionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def module_url(source):
            return "data:text/javascript;base64," + base64.b64encode(source).decode("ascii")

        cls.base_url = module_url((ROOT / "local-lexicon.js").read_bytes())
        source = (ROOT / "local-lexicon-exclusions.js").read_text(encoding="utf-8")
        source = source.replace('"./local-lexicon.js"', json.dumps(cls.base_url))
        cls.module_url = module_url(source.encode())
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True, executable_path=str(CHROME) if CHROME.is_file() else None
        )
        cls.context = cls.browser.new_context()
        cls.context.route("**/*", lambda route: route.abort())
        cls.page = cls.context.new_page()

    @classmethod
    def tearDownClass(cls):
        cls.context.close()
        cls.browser.close()
        cls.playwright.stop()

    def evaluate(self, body, argument=None):
        return self.page.evaluate(
            """async ({url, baseUrl, body, argument}) => {
                const api = await import(url);
                const base = await import(baseUrl);
                return await new Function('api', 'base', 'argument', body)(api, base, argument);
            }""",
            {"url": self.module_url, "baseUrl": self.base_url,
             "body": body, "argument": argument},
        )

    def match(self, records, includes, excludes):
        return self.evaluate(
            """return api.matchLocalLexiconWithExclusions(
                {status:'ready', incomplete:false, revision:17, records:argument.records},
                argument.includes, argument.excludes);""",
            {"records": records, "includes": includes, "excludes": excludes},
        )

    def test_record_wide_multiple_terms_counts_and_identity(self):
        records = [
            {"OBJECTID": 91, "incident_id": "shared", "source_object_id": 700,
             "mo": "CAT cat and red CAR; " + "far away. " * 50 + "DOG dog"},
            {"OBJECTID": 7, "incident_id": "shared", "source_object_id": "007",
             "mo": "red car and cat; BIRD"},
            {"OBJECTID": 42, "incident_id": "<label>", "source_object_id": 0,
             "mo": "Cat cat red CAR"},
            {"OBJECTID": 88, "mo": "dog bird dog"},
            {"OBJECTID": 12, "mo": "other"},
            {"OBJECTID": 3, "mo": "car"},
        ]
        result = self.match(records, ["cat", "red car", "car"], ["dog", "bird"])
        self.assertEqual(result["terms"], [
            {"term": "cat", "matched_working_set_ids": [42]},
            {"term": "red car", "matched_working_set_ids": [42]},
            {"term": "car", "matched_working_set_ids": [42, 3]},
        ])
        self.assertEqual((result["matched_record_count"], result["excluded_record_count"]), (2, 2))
        self.assertEqual((result["revision"], result["total_records"], result["valid_count"],
                          result["missing_count"]), (17, 6, 6, 0))
        self.assertEqual(result["records"], [
            {"OBJECTID": r["OBJECTID"], "incident_id": r.get("incident_id"),
             "source_object_id": r.get("source_object_id"), "missing_text": False}
            for r in records
        ])
        self.assertEqual(set(result), {
            "revision", "total_records", "valid_count", "missing_count",
            "matched_record_count", "excluded_record_count", "records", "terms",
        })

    def test_overlapping_include_exclude_terms(self):
        result = self.match([
            {"OBJECTID": 1, "mo": "red car"},
            {"OBJECTID": 2, "mo": "car"},
            {"OBJECTID": 3, "mo": "red"},
            {"OBJECTID": 4, "mo": "RED CAR; red car"},
        ], ["red car", "car", "red"], ["CAR", "red car"])
        self.assertEqual(result["terms"], [
            {"term": "red car", "matched_working_set_ids": []},
            {"term": "car", "matched_working_set_ids": []},
            {"term": "red", "matched_working_set_ids": [3]},
        ])
        self.assertEqual((result["matched_record_count"], result["excluded_record_count"]), (1, 3))

    def test_ascii_fold_whole_boundaries_and_literal_punctuation(self):
        result = self.match([
            {"OBJECTID": 1, "mo": "cat dogs dog9 9dog _dog dog_ hotdog"},
            {"OBJECTID": 2, "mo": "CAT dogs then (DoG)"},
            {"OBJECTID": 3, "mo": "éCATé éDOGé"},
            {"OBJECTID": 4, "mo": "cat K"},
            {"OBJECTID": 5, "mo": "cat [x]"},
            {"OBJECTID": 6, "mo": "cat x"},
            {"OBJECTID": 7, "mo": "cat C++"},
            {"OBJECTID": 8, "mo": "cat C+"},
            {"OBJECTID": 9, "mo": "cat K"},
            {"OBJECTID": 10, "mo": "cat9 _cat scat"},
        ], ["cat"], ["dog", "k", "[x]", "C++"])
        self.assertEqual(result["terms"][0]["matched_working_set_ids"], [1, 4, 6, 8])
        self.assertEqual((result["matched_record_count"], result["excluded_record_count"]), (4, 5))

    def test_missing_no_include_hits_and_exclusion_only_records(self):
        records = [
            {"OBJECTID": 1}, {"OBJECTID": 2, "mo": None}, {"OBJECTID": 3, "mo": ""},
            {"OBJECTID": 4, "mo": " \t\n\u00a0"}, {"OBJECTID": 5, "mo": "dog"},
            {"OBJECTID": 6, "mo": "\x00"},
        ]
        result = self.match(records, ["cat"], ["dog"])
        self.assertEqual((result["total_records"], result["valid_count"], result["missing_count"],
                          result["matched_record_count"], result["excluded_record_count"]),
                         (6, 2, 4, 0, 0))
        self.assertEqual([r["missing_text"] for r in result["records"]],
                         [True, True, True, True, False, False])
        self.assertEqual(result["terms"], [{"term": "cat", "matched_working_set_ids": []}])
        empty = self.match([], ["cat"], ["dog"])
        self.assertEqual((empty["records"], empty["matched_record_count"],
                          empty["excluded_record_count"]), ([], 0, 0))

    def test_empty_or_omitted_excludes_equals_existing_matcher(self):
        outcomes = self.evaluate(
            """const snapshot = {status:'ready', incomplete:false, revision:0, records:[
                {OBJECTID:13, incident_id:'same', source_object_id:'source', mo:'CAR cat'},
                {OBJECTID:2, incident_id:'same', mo:null}, {OBJECTID:4, mo:'car'}]};
            const terms = ['car', 'cat', 'other'];
            const expected = {...base.matchLocalLexicon(snapshot, terms), excluded_record_count:0};
            return {expected, empty:api.matchLocalLexiconWithExclusions(snapshot, terms, []),
                omitted:api.matchLocalLexiconWithExclusions(snapshot, terms)};"""
        )
        self.assertEqual(outcomes["empty"], outcomes["expected"])
        self.assertEqual(outcomes["omitted"], outcomes["expected"])

    def test_invalid_excludes_even_without_records_or_include_hits(self):
        outcomes = self.evaluate(
            """const bad = [null, 'dog', {}, 1, false, new Array(1),
                [''], [' dog'], ['dog '], ['é'], ['K'], ['a\\nb'], ['a\\tb'],
                ['a\\x7fb'], [3], [null], ['dog','DOG'], ['dog','dog'],
                ['x'.repeat(101)], Array.from({length:21},(_,i) => 'term'+i)];
            return [[], [{OBJECTID:1, mo:'other'}]].map(records =>
                bad.map(excludes => {
                    try {
                        api.matchLocalLexiconWithExclusions(
                            {status:'ready', incomplete:false, revision:1, records}, ['cat'], excludes);
                        return false;
                    } catch(e) {return typeof e.message === 'string' && e.message.length > 0;}
                }));"""
        )
        for group in outcomes:
            self.assertTrue(all(group), group)

    def test_shared_validation_and_payload_limits(self):
        outcomes = self.evaluate(
            """const good = {status:'ready', incomplete:false, revision:1, records:[]};
            const bad = [
                [null, ['cat']], [{...good, status:'loading'}, ['cat']],
                [{...good, incomplete:true}, ['cat']], [{...good, revision:-1}, ['cat']],
                [{...good, records:null}, ['cat']],
                [{...good, records:[{OBJECTID:1},{OBJECTID:1}]}, ['cat']],
                [{...good, records:[{OBJECTID:0}]}, ['cat']],
                [{...good, records:[{OBJECTID:1, mo:42}]}, ['cat']],
                [{...good, records:[{OBJECTID:1, incident_id:'i'.repeat(257)}]}, ['cat']],
                [{...good, records:[{OBJECTID:1, source_object_id:{}}]}, ['cat']],
                [{...good, records:Array.from({length:5001},(_,i)=>({OBJECTID:i+1}))}, ['cat']],
                [{...good, records:[{OBJECTID:1, mo:'x'.repeat(50001)}]}, ['cat']],
                [{...good, records:[...Array.from({length:8},(_,i)=>
                    ({OBJECTID:i+1, mo:' '.repeat(50000)})), {OBJECTID:9, mo:' '}]}, ['cat']],
                [good, []], [good, null], [good, ['cat','CAT']], [good, ['é']],
                [good, ['x'.repeat(101)]],
                [good, Array.from({length:21},(_,i)=>'term'+i)]
            ];
            return [[], ['dog']].map(excludes => bad.map(([snapshot, includes]) => {
                try {api.matchLocalLexiconWithExclusions(snapshot, includes, excludes); return false;}
                catch(e) {return typeof e.message === 'string' && e.message.length > 0;}
            }));"""
        )
        for group in outcomes:
            self.assertTrue(all(group), group)

    def test_inclusive_limits_and_no_input_mutation(self):
        result = self.evaluate(
            """const freeze = value => {
                if (value && typeof value === 'object') {
                    Object.values(value).forEach(freeze); Object.freeze(value);
                }
                return value;
            };
            const includes = freeze(Array.from({length:20},(_,i)=>'include'+i));
            const excludes = freeze(['x'.repeat(100),
                ...Array.from({length:19},(_,i)=>'exclude'+i)]);
            const snapshot = freeze({status:'ready', incomplete:false, revision:19,
                sourceLabel:'local fixture', records:[
                    {OBJECTID:21, incident_id:'i'.repeat(256), source_object_id:'s'.repeat(256),
                     mo:'include0 ' + excludes[0]},
                    {OBJECTID:7, mo:'include0 include1'},
                    ...Array.from({length:4998},(_,i)=>({OBJECTID:i+100}))]});
            const before = JSON.stringify({snapshot, includes, excludes});
            const matched = api.matchLocalLexiconWithExclusions(snapshot, includes, excludes);
            const after = JSON.stringify({snapshot, includes, excludes});
            const maxText = api.matchLocalLexiconWithExclusions({
                status:'ready', incomplete:false, revision:1,
                records:Array.from({length:8},(_,i)=>({OBJECTID:i+1, mo:' '.repeat(50000)}))
            }, ['cat'], ['dog']);
            return {unchanged:before === after, matched, maxText};"""
        )
        self.assertTrue(result["unchanged"])
        matched = result["matched"]
        self.assertEqual((matched["total_records"], matched["missing_count"],
                          matched["matched_record_count"], matched["excluded_record_count"]),
                         (5000, 4998, 1, 1))
        self.assertEqual(matched["terms"][0]["matched_working_set_ids"], [7])
        self.assertEqual(matched["terms"][1]["matched_working_set_ids"], [7])
        self.assertEqual(len(matched["terms"]), 20)
        self.assertEqual((result["maxText"]["total_records"], result["maxText"]["missing_count"]),
                         (8, 8))


if __name__ == "__main__":
    unittest.main()
