import base64
import json
import pathlib
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def module_url(source):
    return "data:text/javascript;base64," + base64.b64encode(source.encode("utf-8")).decode("ascii")


class LocalLocationProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporal = module_url((ROOT / "temporal-profile.js").read_text(encoding="utf-8"))
        source = (ROOT / "local-location-profile.js").read_text(encoding="utf-8")
        cls.url = module_url(source.replace('"./temporal-profile.js"', json.dumps(temporal)))
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True, executable_path=str(CHROME) if CHROME.is_file() else None
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.context.route("**/*", lambda route: route.abort())
        self.page = self.context.new_page()
        self.page.evaluate("""async url => {
          window.api = await import(url);
          window.snapshot = records => ({
            status:'ready', incomplete:false, revision:7,
            mapping:{location:'LOC', incidentDate:'DATE', offense:'OFF'}, records
          });
          window.errorOf = (s, text = 'a') => {
            try { api.localLocationTextProfile(s, text); return null; }
            catch (e) { return e.message; }
          };
        }""", self.url)

    def tearDown(self):
        self.context.close()

    def test_grouping_rank_dates_offenses_and_privacy(self):
        result = self.page.evaluate("""() => {
          const records = [
            {location:'  Main  St ', incident_date:'2024-01-01T00:15:00+02:00', offense:' Theft ', incident_id:'SECRET1'},
            {location:'MAIN\\tST', incident_date:'2024-01-01T23:30:00-03:00', offense:'Theft'},
            {location:'main st', incident_date:'2024-01-01T05:30:00Z', offense:'theft'},
            {location:'main \\n st', incident_date:' ', offense:'  '},
            {location:'main st', incident_date:null, offense:null},
            {location:'main st', incident_date:'2024-02-30T00:00:00Z', offense:'A'},
            {location:'main st', incident_date:42, offense:'A'},
            {location:'main st', incident_date:'2024-01-01', offense:'B'},
            ...Array.from({length:9}, () => ({location:'private-group-label', offense:'not returned'})),
            ...Array.from({length:8}, () => ({location:'tied', offense:'not returned'})),
            {location:'other'}, {location:null}, {location:' \\t'}, {}
          ];
          const s = snapshot(records);
          const before = JSON.stringify(s);
          const value = api.localLocationTextProfile(s, ' MAIN   St ');
          return {value, unchanged:before === JSON.stringify(s)};
        }""")
        value = result["value"]
        self.assertTrue(result["unchanged"])
        self.assertEqual(value["requested_text"], " MAIN   St ")
        self.assertEqual(value["revision"], 7)
        self.assertEqual(value["summary"], {
            "total_records": 29, "nonblank_locations": 26, "missing_locations": 3,
            "matching_records": 8, "share_of_nonblank_locations": 8 / 26,
            "rank": 2, "tied_groups": 2, "distinct_groups": 4,
        })
        hours = value["incident_hours"]
        self.assertEqual(hours["timezone"], "UTC")
        self.assertEqual((hours["valid_records"], hours["missing_timestamps"], hours["invalid_timestamps"]), (3, 2, 3))
        self.assertEqual([x["hour"] for x in hours["bins"]], list(range(24)))
        self.assertEqual({x["hour"]: x["count"] for x in hours["bins"] if x["count"]},
                         {2: 1, 5: 1, 22: 1})
        offenses = value["offenses"]
        self.assertEqual(offenses["groups"], [
            {"value": "A", "count": 2}, {"value": "Theft", "count": 2},
            {"value": "B", "count": 1}, {"value": "theft", "count": 1},
        ])
        self.assertEqual(offenses["missing_records"], 2)
        self.assertEqual(offenses["displayed_records"], 6)
        self.assertEqual(offenses["other_records"], 0)
        self.assertFalse(offenses["cutoff_tie"])
        self.assertNotIn("SECRET1", json.dumps(value))
        self.assertNotIn("not returned", json.dumps(value))
        self.assertNotIn("private-group-label", json.dumps(value))
        self.assertIn("incomplete", value["limitations"])
        self.assertIn("not a verified address", value["method"])

    def test_cutoff_ties_and_all_groups_retained(self):
        result = self.page.evaluate("""() => {
          const records = Array.from({length:22}, (_, i) =>
            ({location:'a', offense:`v${String(i).padStart(2,'0')}`}));
          records.push({location:'a', offense:'v00'}, {location:'a', offense:null});
          const tied = api.localLocationTextProfile(snapshot(records), 'A').offenses;
          const untied = api.localLocationTextProfile(snapshot(
            Array.from({length:21}, (_, i) => Array(i < 20 ? 2 : 1)
              .fill({location:'a', offense:`v${String(i).padStart(2,'0')}`}))
              .flat()), 'A').offenses;
          return {tied, untied};
        }""")
        tied = result["tied"]
        self.assertEqual(len(tied["groups"]), 22)
        self.assertEqual(tied["groups"][0], {"value": "v00", "count": 2})
        self.assertEqual((tied["displayed_groups"], tied["other_groups"]), (20, 2))
        self.assertEqual((tied["displayed_records"], tied["other_records"], tied["missing_records"]), (21, 2, 1))
        self.assertTrue(tied["cutoff_tie"])
        self.assertFalse(result["untied"]["cutoff_tie"])

    def test_javascript_lowercase_is_not_unicode_case_folding(self):
        result = self.page.evaluate("""() => {
          const records = [{location:' Straße '}, {location:'STRASSE'},
            {location:'STRASSE'}, {location:'STRAẞE'}];
          return {
            normalized: ['Straße', 'STRASSE', 'STRAẞE'].map(api.normalizeLocationText),
            profile: api.localLocationTextProfile(snapshot(records), 'straße')
          };
        }""")
        self.assertEqual(result["normalized"], ["straße", "strasse", "straße"])
        self.assertEqual(result["profile"]["summary"]["matching_records"], 2)
        self.assertEqual(result["profile"]["summary"]["distinct_groups"], 2)
        self.assertEqual(result["profile"]["summary"]["tied_groups"], 2)
        self.assertIn("not full Unicode case folding", result["profile"]["method"])

    def test_normalization_missing_mapping_and_safe_payloads(self):
        result = self.page.evaluate("""() => {
          const payload = '<img src=x onerror=alert(1)>';
          const s = snapshot([{location:payload, offense:'<script>alert(2)</script>', incident_id:'secret'}]);
          const full = api.localLocationTextProfile(s, payload);
          delete s.mapping.offense;
          const unavailable = api.localLocationTextProfile(s, payload);
          return {
            normalized:[api.normalizeLocationText('  A\\t B\\nC  '),
              api.normalizeLocationText(null), api.normalizeLocationText(42)],
            full, unavailable
          };
        }""")
        self.assertEqual(result["normalized"], ["a b c", "", ""])
        self.assertEqual(result["full"]["requested_text"], "<img src=x onerror=alert(1)>")
        self.assertEqual(result["full"]["offenses"]["groups"][0]["value"], "<script>alert(2)</script>")
        self.assertNotIn("secret", json.dumps(result))
        self.assertEqual(result["unavailable"]["offenses"], {"available": False})

    def test_snapshot_mapping_inputs_and_missing_group(self):
        errors = self.page.evaluate("""() => {
          const good = snapshot([{location:'a'}]);
          const inputs = [
            [null,'a'], [{...good,status:'loading'},'a'], [{...good,incomplete:true},'a'],
            [{...good,incomplete:undefined},'a'], [{...good,revision:-1},'a'],
            [{...good,revision:Number.MAX_SAFE_INTEGER+1},'a'], [{...good,revision:1.5},'a'],
            [{...good,records:null},'a'], [snapshot(Array(10001).fill({location:'a'})),'a'],
            [snapshot([null]),'a'], [snapshot([[]]),'a'], [snapshot(Array(1)),'a'],
            [{...good,mapping:{}},'a'], [{...good,mapping:{location:' ',incidentDate:'d'}},'a'],
            [{...good,mapping:{location:'l',incidentDate:2}},'a'],
            [{...good,mapping:{location:'l',incidentDate:'d',offense:{}}},'a'],
            [good,null], [good,''], [good,'  '], [good,'😀'.repeat(250)+'x'],
            [snapshot([]),'a'], [snapshot([{location:'b'}]),'a'],
            [snapshot([{location:5}]),'a'], [snapshot([{location:{}}]),'a'],
            [snapshot([{location:'a',offense:1}]),'a']
          ];
          return inputs.map(([s,t]) => errorOf(s,t));
        }""")
        self.assertTrue(all(errors), errors)
        self.assertIn("No applied records match", errors[20])
        self.assertIn("No applied records match", errors[21])
        self.assertIn("not text", errors[22])
        self.assertIn("not text", errors[24])

    def test_inclusive_caps_and_utf16_units(self):
        result = self.page.evaluate("""() => {
          const call = (records, text='a') => {
            const s = snapshot(records);
            try { return {value:api.localLocationTextProfile(s, text).summary.matching_records}; }
            catch (e) { return {error:e.message}; }
          };
          const large = '😀'.repeat(25000);
          const locations = Array.from({length:80}, () => ({location:large}));
          const offenses = Array.from({length:4000}, () => ({location:'a',offense:'😀'.repeat(500)}));
          return {
            maxRows:call(Array(10000).fill({location:'a'})),
            maxRequest:call([{location:'😀'.repeat(250)}], '😀'.repeat(250)),
            locations:call(locations, large.slice(0,500)),
            locationsExact:call([...locations, {location:'a'}]),
            locationsOver:call([...locations, {location:'a'}, {location:' '}]),
            locationValueOver:call([{location:large+'x'}]),
            offensesExact:call(offenses),
            offensesOver:call([...offenses, {location:'a', offense:' '}]),
            offenseValueExact:call([{location:'a',offense:'😀'.repeat(500)}]),
            offenseValueOver:call([{location:'a',offense:'😀'.repeat(500)+'x'}]),
            blankOffense:call([{location:'a',offense:' '.repeat(50001)}]),
            blankValueOver:call([{location:' '.repeat(50001)}]),
            unselectedOffense:call([{location:'a'}, {location:'b',offense:42}])
          };
        }""")
        self.assertEqual(result["maxRows"]["value"], 10000)
        self.assertEqual(result["maxRequest"]["value"], 1)
        # A request cannot exceed 500 units; the large location group is still scanned.
        self.assertIn("No applied records match", result["locations"]["error"])
        self.assertIn("4,000,000", result["locationsExact"]["error"])
        self.assertIn("4,000,000", result["locationsOver"]["error"])
        self.assertIn("50,000", result["locationValueOver"]["error"])
        self.assertEqual(result["offensesExact"]["value"], 4000)
        self.assertIn("4,000,000", result["offensesOver"]["error"])
        self.assertEqual(result["offenseValueExact"]["value"], 1)
        self.assertIn("1,000", result["offenseValueOver"]["error"])
        self.assertEqual(result["blankOffense"]["value"], 1)
        self.assertIn("50,000", result["blankValueOver"]["error"])
        self.assertEqual(result["unselectedOffense"]["value"], 1)

    def test_exact_location_total_and_offense_missing(self):
        result = self.page.evaluate("""() => {
          const locations = Array.from({length:80}, (_, i) =>
            ({location:i === 0 ? 'a'.repeat(50000) : 'b'.repeat(50000)}));
          // Replace one character rather than adding text to hit the exact total.
          locations[0].location = 'a' + ' '.repeat(49999);
          return {
            exact:api.localLocationTextProfile(snapshot(locations), 'a').summary,
            blankOffenses:api.localLocationTextProfile(snapshot([
              {location:'a'}, {location:'a',offense:'  '}, {location:'a',offense:null}
            ]), 'a').offenses
          };
        }""")
        self.assertEqual(result["exact"]["matching_records"], 1)
        self.assertEqual(result["exact"]["total_records"], 80)
        self.assertEqual(result["blankOffenses"]["missing_records"], 3)
        self.assertEqual(result["blankOffenses"]["groups"], [])

    def test_offense_cap_fails_without_result_or_mutation(self):
        result = self.page.evaluate("""() => {
          const s = snapshot([{location:'a', offense:' valid '},
            {location:'a', offense:' ' + 'x'.repeat(1000)}]);
          const before = JSON.stringify(s);
          let output = null;
          let error = null;
          try { output = api.localLocationTextProfile(s, 'a'); }
          catch (e) { error = e.message; }
          const limits = api.localLocationTextProfile(
            snapshot([{location:'a', offense:'x'.repeat(1000)}]), 'a').limitations;
          return {output, error, unchanged:before === JSON.stringify(s), limits};
        }""")
        self.assertIsNone(result["output"])
        self.assertIn("1,000", result["error"])
        self.assertTrue(result["unchanged"])
        self.assertIn("1,000 UTF-16 code units before trimming", result["limits"])
        self.assertIn("4,000,000", result["limits"])
        self.assertIn("20,000", result["limits"])


if __name__ == "__main__":
    unittest.main()
