import functools
import http.server
import json
import pathlib
import sys
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
sys.path.insert(0, str(ROOT / "notebooks"))
from narrative_search import narrative_search_json


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class NarrativeSearchClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT))
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True, executable_path=str(CHROME) if CHROME.is_file() else None
        )
        cls.page = cls.browser.new_page()
        cls.page.goto(f"http://127.0.0.1:{cls.server.server_port}/tests/test_narrative_search_client.py")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def evaluate(self, body, argument=None):
        return self.page.evaluate(
            """async ({body, argument}) => {
                const api = await import('/narrative-search.js');
                return await new Function('api', 'argument', body)(api, argument);
            }""",
            {"body": body, "argument": argument},
        )

    def roundtrip(self, records, include, exclude=None, whole_word=False):
        args = {"records": records, "include": include, "exclude": exclude, "whole": whole_word}
        params = self.evaluate(
            "return api.narrativeSearchParameters(argument.records, argument.include, argument.exclude, argument.whole);",
            args,
        )
        raw = narrative_search_json(**params)
        args["raw"] = raw
        result = self.evaluate(
            "return api.parseNarrativeSearchResult(argument.raw, argument.records, argument.include, argument.exclude, argument.whole);",
            args,
        )
        self.assertEqual(result, json.loads(raw))
        return params, result

    def test_projection_overlap_exclusion_and_accounting(self):
        records = [
            {"incident_id": "first", "mo": "BANANA banana", "private": "do not send"},
            {"incident_id": "excluded", "mo": "banana but FALSE report"},
            {"incident_id": "excluded-no-match", "mo": "false report only"},
            {"incident_id": "missing", "mo": None},
            {"incident_id": "blank", "mo": "\x1c \t\r\n"},
            {"incident_id": "absent"},
            {"incident_id": "unmatched", "mo": "other"},
        ]
        params, result = self.roundtrip(records, "\x1c ana \t", " false REPORT ", False)
        self.assertEqual(json.loads(params["records_json"]), [
            {"id": r["incident_id"], "narrative": r.get("mo")} for r in records
        ])
        self.assertEqual(json.loads(params["include_terms_json"]), ["ana"])
        self.assertEqual(json.loads(params["exclude_terms_json"]), ["false REPORT"])
        self.assertEqual((params["whole_word"], params["context_chars"]), (False, 40))
        self.assertEqual([m["start"] for m in result["matches"]], [1, 3, 8, 10])
        self.assertEqual(
            [result[k] for k in ("total_records", "valid_count", "missing_count", "invalid_count",
                                 "excluded_count", "matched_record_count", "match_count")],
            [7, 4, 3, 0, 2, 1, 4],
        )

    def test_whole_word_ascii_boundaries_and_context(self):
        text = "x" * 50 + " cat cats _cat cat_ 7cat cat9 (CAT) cat's " + "y" * 50
        _, result = self.roundtrip([{"incident_id": "a", "mo": text}], "cat", "", True)
        self.assertEqual([m["start"] for m in result["matches"]], [51, 81, 86])
        for match in result["matches"]:
            self.assertEqual(match["context"], text[match["context_start"]:match["context_end"]])
            self.assertEqual(match["context_start"], max(0, match["start"] - 40))
            self.assertEqual(match["context_end"], min(len(text), match["end"] + 40))
        _, result = self.roundtrip(
            [{"incident_id": "a", "mo": "cat falsehood"},
             {"incident_id": "b", "mo": "cat FALSE."}],
            "cat", "false", True,
        )
        self.assertEqual((result["excluded_count"], result["match_count"]), (1, 1))

    def test_multiple_phrases_overlap_order_and_exclusions(self):
        records = [
            {"incident_id": "a", "mo": "Banana BAN"},
            {"incident_id": "b", "mo": "banana but FALSE report"},
            {"incident_id": "c", "mo": "banana omitted"},
            {"incident_id": "d", "mo": None},
        ]
        params, result = self.roundtrip(records, [" banana ", "ban", "ana"], ["false", "omit"])
        self.assertEqual(json.loads(params["include_terms_json"]), ["banana", "ban", "ana"])
        self.assertEqual(json.loads(params["exclude_terms_json"]), ["false", "omit"])
        self.assertEqual(
            [(m["term"], m["start"]) for m in result["matches"]],
            [("banana", 0), ("ban", 0), ("ana", 1), ("ana", 3), ("ban", 7)],
        )
        self.assertEqual((result["matched_record_count"], result["excluded_count"], result["missing_count"]),
                         (1, 2, 1))
        _, whole = self.roundtrip(records, ["banana", "ban"], ["false", "omit"], True)
        self.assertEqual([(m["term"], m["start"]) for m in whole["matches"]],
                         [("banana", 0), ("ban", 7), ("banana", 0)])
        self.assertEqual(whole["excluded_count"], 1)
        forged = dict(result)
        forged["matches"] = result["matches"].copy()
        forged["matches"][0], forged["matches"][1] = forged["matches"][1], forged["matches"][0]
        self.assertTrue(self.evaluate(
            """try {api.parseNarrativeSearchResult(JSON.stringify(argument.raw), argument.records,
                    ['banana', 'ban', 'ana'], ['false', 'omit'], false); return false;}
               catch {return true;}""", {"raw": forged, "records": records}
        ))

    def test_multi_phrase_validation(self):
        outcomes = self.evaluate(
            """const records = [{incident_id:'a', mo:'abc'}];
            const invalid = [
              [[], []], [['a', 'A'], []], [['a', ' '], []], [['é'], []],
              [Array.from({length:21},(_,i)=>'term'+i), []],
              [['a'], ['x', ' X ']], [['a'], Array.from({length:21},(_,i)=>'term'+i)],
              [['a'], ['']], [['a', 1], []], [new Array(1), []]
            ];
            return invalid.map(([include, exclude]) => {
              try {api.narrativeSearchParameters(records, include, exclude, false); return false;}
              catch {return true;}
            });"""
        )
        self.assertTrue(all(outcomes), outcomes)
        params, _ = self.roundtrip(
            [{"incident_id": "a", "mo": "term0"}],
            [f"term{i}" for i in range(20)],
            [f"excluded{i}" for i in range(20)],
        )
        self.assertEqual(len(json.loads(params["include_terms_json"])), 20)
        self.assertEqual(len(json.loads(params["exclude_terms_json"])), 20)

    def test_empty_and_control_whitespace(self):
        _, result = self.roundtrip([], "x", "\x1c\t ")
        self.assertEqual((result["total_records"], result["matches"]), (0, []))
        _, result = self.roundtrip(
            [{"incident_id": "\x00id", "mo": "\x00A\nA\x1f"},
             {"incident_id": "missing", "mo": "\x1c\x1f\t"}], "a"
        )
        self.assertEqual([m["start"] for m in result["matches"]], [1, 3])
        self.assertEqual((result["valid_count"], result["missing_count"]), (1, 1))

    def test_many_ascii_fixtures_against_python_oracle(self):
        records = [
            {"incident_id": str(i), "mo": text}
            for i, text in enumerate(["", "\x1c", "aAaAa", "a_a-a a", "BANANA",
                                      "a\nb A\nB", "(ab) ab2 2ab", "nothing", None])
        ]
        for include in ("a", "aa", "ana", "a\nb", "ab", "_", "\x00"):
            for exclude in (None, "a", "NO", "_"):
                for whole in (False, True):
                    with self.subTest(include=include, exclude=exclude, whole=whole):
                        self.roundtrip(records, include, exclude, whole)

    def test_hostile_outputs_are_rejected(self):
        records = [{"incident_id": "x", "mo": "banana banana"},
                   {"incident_id": "y", "mo": "no banana"},
                   {"incident_id": "z", "mo": None}]
        params = self.evaluate(
            "return api.narrativeSearchParameters(argument, 'ana', null, false);", records
        )
        result = json.loads(narrative_search_json(**params))
        outcomes = self.evaluate(
            """const {records, result} = argument;
            const mutations = [
              ...['total_records','valid_count','missing_count','invalid_count','excluded_count',
                  'matched_record_count','match_count'].map(k => p => {p[k]++;}),
              p => {p.valid_count--; p.missing_count++;},
              p => {p.extra = 1;}, p => {delete p.valid_count;},
              p => {p.matches.pop(); p.match_count--;},
              p => {p.matches.reverse();},
              p => {p.matches.push(p.matches[0]); p.match_count++;},
              p => {p.matches[0].record_id = 'y';},
              p => {p.matches[0].term = 'ANA';},
              ...['start','end','context_start','context_end'].map(k => p => {p.matches[0][k]++;}),
              p => {p.matches[0].context = 'forged';},
              p => {p.matches[0].extra = 1;}, p => {delete p.matches[0].end;},
              p => {p.matches = {};}, p => {p.match_count = '6';}
            ];
            const invalid = [null, 1, '', '{', 'null', '[]',
              '{"total_records":3,"total_records":3}',
              JSON.stringify(result).replace('"total_records":3', '"total_records":3,"total_\\\\u0072ecords":3'),
              ...mutations.map(m => {const p = JSON.parse(JSON.stringify(result)); m(p); return JSON.stringify(p);})];
            return invalid.map(raw => {
              try {api.parseNarrativeSearchResult(raw, records, 'ana', null, false); return false;}
              catch {return true;}
            });""",
            {"records": records, "result": result},
        )
        self.assertTrue(all(outcomes), outcomes)

    def test_invalid_inputs_and_limits(self):
        outcomes = self.evaluate(
            """const good = [{incident_id:'a', mo:'abc'}];
            const cases = [
              [null,'a',null,false], [{},'a',null,false], [[null],'a',null,false],
              [new Array(1),'a',null,false],
              [[{incident_id:'é',mo:'a'}],'a',null,false],
              [[{incident_id:'x',mo:'é'}],'a',null,false],
              [good,'é',null,false], [good,'a','é',false],
              [good,'',null,false], [good,'\\x1c\\t',null,false],
              [good,'a'.repeat(101),null,false], [good,'a','x'.repeat(101),false],
              [good,null,null,false], [good,'a',3,false], [good,'a',null,0],
              [[{incident_id:' ',mo:'a'}],'a',null,false],
              [[{incident_id:3,mo:'a'}],'a',null,false],
              [[{incident_id:'a'.repeat(257),mo:'a'}],'a',null,false],
              [[{incident_id:'a',mo:0}],'a',null,false],
              [[{incident_id:'a',mo:'a'},{incident_id:'a',mo:'b'}],'a',null,false],
              [[{incident_id:'a',mo:'x'.repeat(50001)}],'a',null,false],
              [Array.from({length:5001},(_,i)=>({incident_id:String(i),mo:null})),'a',null,false],
              [Array.from({length:9},(_,i)=>({incident_id:String(i),mo:'x'.repeat(50000)})),'a',null,false],
              [Array.from({length:5000},(_,i)=>({incident_id:String(i)+'\\0'.repeat(250),mo:null})),'a',null,false]
            ];
            return cases.map(args => [
              () => api.narrativeSearchParameters(...args),
              () => api.parseNarrativeSearchResult('{}', ...args)
            ].map(f => {try {f(); return null;} catch(e) {return e.message;}}));"""
        )
        self.assertTrue(all(a and a == b for a, b in outcomes), outcomes)
        for index in (4, 5, 6, 7):
            self.assertIn("Unicode", outcomes[index][0])

    def test_match_output_limit_and_exclusion_not_limited(self):
        records = [{"incident_id": "x", "mo": "a" * 10001}]
        params = self.evaluate(
            "return api.narrativeSearchParameters(argument, 'a', null, false);", records
        )
        with self.assertRaisesRegex(ValueError, "10000-match"):
            narrative_search_json(**params)
        self.assertTrue(self.evaluate(
            """try {api.parseNarrativeSearchResult('{}', argument, 'a', null, false); return false;}
               catch(e) {return e.message.includes('10000-match');}""", records
        ))
        _, result = self.roundtrip(records, "a", "a")
        self.assertEqual((result["excluded_count"], result["match_count"]), (1, 0))
        _, result = self.roundtrip([{"incident_id": "x", "mo": "a" * 10000}], "a")
        self.assertEqual(result["match_count"], 10000)


if __name__ == "__main__":
    unittest.main()
