import functools
import http.server
import json
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright

from notebooks.aoristic_profile import aoristic_profile


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class AoristicClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT))
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.page = self.browser.new_page()
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_aoristic_client.py")

    def tearDown(self):
        self.page.close()

    def evaluate(self, expression, argument=None):
        return self.page.evaluate("""async ({expression, argument}) => {
          const module = await import('/aoristic-client.js');
          return await new Function('module', 'argument', `return (${expression})`)(module, argument);
        }""", {"expression": expression, "argument": argument})

    def test_roundtrip_reconciles_every_bin_for_fixed_offsets(self):
        records = [
            {"OBJECTID": 1, "incident_date": "2024-01-07T23:45:00.000Z"},
            {"OBJECTID": 2, "incident_date": "2024-01-08T00:30:00.000Z"},
            {"OBJECTID": 8, "incident_date": "2024-02-29T23:30:00.000Z"},
        ]
        for offset in (-840, -330, 0, 330, 840):
            with self.subTest(offset=offset):
                params = self.evaluate("module.aoristicParameters(argument.records, argument.offset)",
                                       {"records": records, "offset": offset})
                intervals = json.loads(params["intervals_json"])
                self.assertTrue(all(set(interval) == {"start", "end"} for interval in intervals))
                self.assertEqual(intervals[0]["end"], "2024-01-08T00:15:00.000Z")
                self.assertEqual(intervals[1]["end"], "2024-01-08T01:30:00.000Z")
                self.assertEqual(intervals[2]["end"], "2024-03-01T03:30:00.000Z")
                expected = aoristic_profile(params["intervals_json"], offset)
                result = self.evaluate("module.parseAoristicResult(argument.raw, argument.params)",
                                       {"raw": json.dumps(expected), "params": params})
                self.assertEqual(result, expected)

    def test_maximum_synthetic_input_is_not_sampled(self):
        records = [{"OBJECTID": index + 1, "incident_date": "2024-01-01T00:17:00.000Z"}
                   for index in range(5000)]
        params = self.evaluate("module.aoristicParameters(argument, 0)", records)
        self.assertEqual(len(json.loads(params["intervals_json"])), 5000)
        expected = aoristic_profile(params["intervals_json"], 0)
        result = self.evaluate("module.parseAoristicResult(argument.raw, argument.params)",
                               {"raw": json.dumps(expected), "params": params})
        self.assertEqual(result["summary"]["valid_records"], 5000)

    def test_invalid_inputs_fail_before_submission(self):
        errors = self.evaluate("""(() => {
          const valid = {OBJECTID: 1, incident_date: '2024-01-01T00:00:00.000Z'};
          const cases = [
            [[valid, valid], 0], [[{...valid, OBJECTID: 0}], 0],
            [[{...valid, incident_date: '2024-02-30T00:00:00.000Z'}], 0],
            [[{...valid, incident_date: '9999-12-31T23:30:00.000Z'}], 0],
            [[{...valid, incident_date: '0001-01-01T00:00:00.000Z'}], -60],
            [Array.from({length: 5001}, (_, i) => ({...valid, OBJECTID: i + 1})), 0],
            [[valid], 841], [[valid], 1.5]
          ];
          return cases.map(([records, offset]) => {
            try { module.aoristicParameters(records, offset); return 'accepted'; }
            catch (error) { return error.message; }
          });
        })()""")
        self.assertEqual(len(errors), 8)
        self.assertNotIn("accepted", errors)
        self.assertIn("unique positive", errors[0])
        self.assertIn("at most 5,000", errors[5])
        self.assertIn("UTC offset", errors[6])

    def test_tampered_weights_summaries_and_ambiguous_json_are_rejected(self):
        records = [{"OBJECTID": 1, "incident_date": "2024-01-01T00:30:00.000Z"}]
        params = self.evaluate("module.aoristicParameters(argument, 0)", records)
        result = aoristic_profile(params["intervals_json"])
        cases = []
        bad = json.loads(json.dumps(result))
        bad["weights"][0]["weight"] -= 0.1
        bad["weights"][1]["weight"] += 0.1
        cases.append(json.dumps(bad))
        bad = json.loads(json.dumps(result))
        bad["summary"]["valid_records"] = 0
        cases.append(json.dumps(bad))
        bad = json.loads(json.dumps(result))
        bad["method"] = "different method"
        cases.append(json.dumps(bad))
        raw = json.dumps(result, separators=(",", ":"))
        cases.append(raw.replace('{"timezone_offset_minutes":0,',
                                 '{"timezone_offset_minutes":1,"timezone_offset_minutes":0,', 1))
        errors = self.evaluate("""argument.raws.map(raw => {
          try { module.parseAoristicResult(raw, argument.params); return 'accepted'; }
          catch (error) { return error.message; }
        })""", {"raws": cases, "params": params})
        self.assertNotIn("accepted", errors)
        self.assertIn("do not match", errors[0])
        self.assertIn("ambiguous", errors[-1])


if __name__ == "__main__":
    unittest.main()
