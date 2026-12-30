import base64
import json
import pathlib
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


class LocalLexiconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (ROOT / "local-lexicon.js").read_bytes()
        cls.module_url = "data:text/javascript;base64," + base64.b64encode(source).decode("ascii")
        exclusions = (ROOT / "local-lexicon-exclusions.js").read_text(encoding="utf-8")
        exclusions = exclusions.replace('"./local-lexicon.js"', json.dumps(cls.module_url))
        exclusions_url = "data:text/javascript;base64," + base64.b64encode(exclusions.encode()).decode("ascii")
        workflow = (ROOT / "local-lexicon-workflow.js").read_text(encoding="utf-8")
        workflow = workflow.replace('"./local-lexicon-exclusions.js"', json.dumps(exclusions_url))
        cls.workflow_url = "data:text/javascript;base64," + base64.b64encode(workflow.encode()).decode("ascii")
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
            """async ({url, body, argument}) => {
                const api = await import(url);
                return await new Function('api', 'argument', body)(api, argument);
            }""",
            {"url": self.module_url, "body": body, "argument": argument},
        )

    def match(self, records, terms, revision=7):
        return self.evaluate(
            """return api.matchLocalLexicon(
                {status:'ready', incomplete:false, revision:argument.revision, records:argument.records},
                argument.terms);""",
            {"records": records, "terms": terms, "revision": revision},
        )

    def test_literal_boundaries_overlaps_and_source_identity(self):
        records = [
            {"OBJECTID": 1, "incident_id": "shared", "source_object_id": 321,
             "mo": "CAT cat's (cat) cat_cat cat9 9cat scat cat! cat."},
            {"OBJECTID": 2, "incident_id": "shared", "source_object_id": "orig-2",
             "mo": "red car; CAR and red CAR. C++ and C+"},
            {"OBJECTID": 3, "incident_id": "PORTAL-3", "mo": "éCATé; K catapult"},
            {"OBJECTID": 4, "mo": "no matching words"},
        ]
        result = self.match(records, ["cat", "red car", "car", "C++", "C+", "k"])
        self.assertEqual((result["revision"], result["total_records"], result["valid_count"],
                          result["missing_count"], result["matched_record_count"]), (7, 4, 4, 0, 3))
        self.assertEqual(result["terms"], [
            {"term": "cat", "matched_working_set_ids": [1, 3]},
            {"term": "red car", "matched_working_set_ids": [2]},
            {"term": "car", "matched_working_set_ids": [2]},
            {"term": "C++", "matched_working_set_ids": [2]},
            {"term": "C+", "matched_working_set_ids": [2]},
            {"term": "k", "matched_working_set_ids": []},
        ])
        self.assertEqual(result["records"], [
            {"OBJECTID": 1, "incident_id": "shared", "source_object_id": 321, "missing_text": False},
            {"OBJECTID": 2, "incident_id": "shared", "source_object_id": "orig-2", "missing_text": False},
            {"OBJECTID": 3, "incident_id": "PORTAL-3", "source_object_id": None, "missing_text": False},
            {"OBJECTID": 4, "incident_id": None, "source_object_id": None, "missing_text": False},
        ])
        self.assertNotIn("mo", str(result))

    def test_overlap_after_failed_boundary_and_literal_metacharacters(self):
        result = self.match([
            {"OBJECTID": 1, "mo": "a-a a+a [cat] x.cat cat."},
            {"OBJECTID": 2, "mo": "ba-a"},
        ], ["a", "a-a", "a+a", "[cat]", ".", "cat"])
        self.assertEqual([x["matched_working_set_ids"] for x in result["terms"]],
                         [[1, 2], [1], [1], [1], [], [1]])

    def test_word_boundaries_and_search_past_rejected_occurrences(self):
        result = self.match([
            {"OBJECTID": 1, "mo": "cats cat9 9cat _cat cat_ scat cat"},
            {"OBJECTID": 2, "mo": "cats cat9 9cat _cat cat_ scat"},
            {"OBJECTID": 3, "mo": "xéCatéx"},
        ], ["cat"])
        self.assertEqual(result["terms"][0]["matched_working_set_ids"], [1, 3])

    def test_missing_blank_empty_and_unmatched(self):
        records = [{"OBJECTID": 1}, {"OBJECTID": 2, "mo": None},
                   {"OBJECTID": 3, "mo": ""}, {"OBJECTID": 4, "mo": " \t\n\u00a0"},
                   {"OBJECTID": 5, "mo": "\x00"}, {"OBJECTID": 6, "mo": "other"}]
        result = self.match(records, ["cat"])
        self.assertEqual((result["total_records"], result["valid_count"], result["missing_count"],
                          result["matched_record_count"]), (6, 2, 4, 0))
        self.assertEqual([record["missing_text"] for record in result["records"]],
                         [True, True, True, True, False, False])
        self.assertEqual(result["terms"][0]["matched_working_set_ids"], [])
        empty = self.match([], ["cat"], revision=0)
        self.assertEqual((empty["total_records"], empty["records"], empty["terms"][0]["matched_working_set_ids"]),
                         (0, [], []))

    def test_invalid_snapshots_records_terms_and_duplicates(self):
        outcomes = self.evaluate(
            """const good = {status:'ready', incomplete:false, revision:1,
                  records:[{OBJECTID:1, incident_id:'same', mo:'abc'}]};
            const bad = [
              [null, ['a']], [{...good, status:'loading'}, ['a']],
              [{...good, incomplete:true}, ['a']], [{...good, incomplete:undefined}, ['a']],
              [{...good, revision:-1}, ['a']], [{...good, revision:1.5}, ['a']],
              [{...good, records:null}, ['a']], [{...good, records:[null]}, ['a']],
              [{...good, records:new Array(1)}, ['a']],
              [{...good, records:[{OBJECTID:0}]}, ['a']],
              [{...good, records:[{OBJECTID:'1'}]}, ['a']],
              [{...good, records:[{OBJECTID:1},{OBJECTID:1}]}, ['a']],
              [{...good, records:[{OBJECTID:1, mo:0}]}, ['a']],
              [{...good, records:[{OBJECTID:1, incident_id:1}]}, ['a']],
              [{...good, records:[{OBJECTID:1, source_object_id:{}}]}, ['a']],
              [{...good, records:[{OBJECTID:1, source_object_id:1.5}]}, ['a']],
              [good, null], [good, 'a'], [good, []], [good, new Array(1)],
              [good, ['']], [good, [' a']], [good, ['a ']], [good, ['é']],
              [good, ['a\\nb']], [good, [3]], [good, ['abc','ABC']]
            ];
            return bad.map(args => {
              try {api.matchLocalLexicon(...args); return null;}
              catch(e) {return e.message;}
            });"""
        )
        self.assertTrue(all(outcomes), outcomes)

    def test_limits_are_inclusive_and_never_truncate(self):
        outcomes = self.evaluate(
            """const snap = records => ({status:'ready', incomplete:false, revision:9, records});
            const run = (records, terms) => {
              try {
                const result = api.matchLocalLexicon(snap(records), terms);
                return [result.total_records, result.missing_count, result.terms.length];
              } catch(e) {return e.message;}
            };
            const terms = Array.from({length:20},(_,i) => 'term'+i);
            return [
              run(Array.from({length:5000},(_,i)=>({OBJECTID:i+1})), terms),
              run(Array.from({length:5001},(_,i)=>({OBJECTID:i+1})), ['x']),
              run([], [...terms, 'extra']),
              run([{OBJECTID:1, mo:'x'.repeat(50000), incident_id:'i'.repeat(256),
                    source_object_id:'s'.repeat(256)}], ['x'.repeat(100)]),
              run([{OBJECTID:1, mo:'x'.repeat(50001)}], ['x']),
              run([{OBJECTID:1, incident_id:'i'.repeat(257)}], ['x']),
              run([{OBJECTID:1, source_object_id:'s'.repeat(257)}], ['x']),
              run([], ['x'.repeat(101)]),
              run(Array.from({length:8},(_,i)=>({OBJECTID:i+1, mo:' '.repeat(50000)})), ['x']),
              run([...Array.from({length:8},(_,i)=>({OBJECTID:i+1, mo:' '.repeat(50000)})),
                   {OBJECTID:9, mo:' '}], ['x'])
            ];"""
        )
        self.assertEqual(outcomes[0], [5000, 5000, 20])
        self.assertEqual(outcomes[3], [1, 0, 1])
        self.assertEqual(outcomes[8], [8, 8, 1])
        for index in (1, 2, 4, 5, 6, 7, 9):
            self.assertIsInstance(outcomes[index], str, outcomes)

    def test_workflow_caps_links_without_truncating_counts_and_discards_stale_selection(self):
        result = self.page.evaluate("""async url => {
          const {initializeLocalLexiconWorkflow} = await import(url);
          const termsInput = document.createElement('textarea');
          const runButton = document.createElement('button');
          const status = document.createElement('p');
          const results = document.createElement('div');
          document.body.append(termsInput, runButton, status, results);
          const records = Array.from({length:201}, (_, i) =>
            ({OBJECTID:i+1, incident_id:'<img src=x>', mo:'car'}));
          const snapshot = {status:'ready', incomplete:false, revision:1, mapping:{mo:'mo'},
            sourceLabel:'fixture', records};
          let finish;
          initializeLocalLexiconWorkflow({getSnapshot:()=>snapshot, termsInput, runButton, status, results,
            selectIncident:()=>new Promise(resolve => {finish = resolve;})});
          termsInput.value = 'car';
          runButton.click();
          const before = {count:results.querySelector('tbody td').textContent,
            links:results.querySelectorAll('button').length,
            text:results.textContent, images:results.querySelectorAll('img').length};
          results.querySelector('button').click();
          termsInput.value = 'other';
          termsInput.dispatchEvent(new Event('input'));
          finish(true);
          await new Promise(resolve => setTimeout(resolve, 0));
          const after = status.textContent;
          const remaining = results.children.length;
          snapshot.status = 'loading';
          snapshot.mapping = {};
          runButton.click();
          return {...before, after, remaining, loading:status.textContent};
        }""", self.workflow_url)
        self.assertEqual((result["count"], result["links"], result["images"]), ("201", 200, 0))
        self.assertIn("Showing 200 of 201 links", result["text"])
        self.assertIn("Enter literal terms", result["after"])
        self.assertEqual(result["remaining"], 0)
        self.assertIn("No complete applied working set", result["loading"])

    def test_workflow_exclusions_clear_results_and_pending_selection(self):
        result = self.page.evaluate("""async url => {
          const {initializeLocalLexiconWorkflow} = await import(url);
          const termsInput = document.createElement('textarea');
          const excludeInput = document.createElement('textarea');
          const runButton = document.createElement('button');
          const status = document.createElement('p');
          const results = document.createElement('div');
          document.body.append(termsInput, excludeInput, runButton, status, results);
          const snapshot = {status:'ready', incomplete:false, revision:1, mapping:{mo:'mo'},
            sourceLabel:'fixture', records:[
              {OBJECTID:1, incident_id:'one', mo:'car no'},
              {OBJECTID:2, incident_id:'two', mo:'car'}]};
          let finish;
          initializeLocalLexiconWorkflow({getSnapshot:()=>snapshot, termsInput, excludeInput,
            runButton, status, results, selectIncident:()=>new Promise(resolve => {finish = resolve;})});
          termsInput.value = 'car';
          excludeInput.value = 'no';
          runButton.click();
          const before = {text:results.textContent, links:results.querySelectorAll('button').length,
            link:results.querySelector('button').textContent};
          results.querySelector('button').click();
          excludeInput.value = 'other';
          excludeInput.dispatchEvent(new Event('input'));
          finish(true);
          await new Promise(resolve => setTimeout(resolve, 0));
          return {...before, after:status.textContent, remaining:results.children.length};
        }""", self.workflow_url)
        self.assertIn("1 matched at least one term after exclusions", result["text"])
        self.assertIn("1 matching record was excluded", result["text"])
        self.assertEqual(result["links"], 1)
        self.assertIn("two", result["link"])
        self.assertIn("Enter literal terms", result["after"])
        self.assertEqual(result["remaining"], 0)


if __name__ == "__main__":
    unittest.main()
