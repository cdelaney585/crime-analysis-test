import functools
import http.server
import itertools
import json
import pathlib
import sys
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
sys.path.insert(0, str(ROOT / "notebooks"))
from descriptive_statistics import descriptive_statistics, descriptive_statistics_json


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class DescriptiveStatisticsClientTests(unittest.TestCase):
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
        cls.page.goto(f"http://127.0.0.1:{cls.server.server_port}/tests/test_descriptive_statistics_client.py")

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
                const api = await import('/descriptive-statistics.js');
                return await new Function('api', 'argument', body)(api, argument);
            }""",
            {"body": body, "argument": argument},
        )

    def test_projection_and_known_fixture(self):
        records = [
            {"victim_count": 0, "private": "do not send"},
            {"victim_count": 1}, {"victim_count": 2}, {"victim_count": 3},
            {}, {"victim_count": None},
        ]
        parameters = self.evaluate(
            "return api.descriptiveStatisticsParameters(argument, 'victim_count');", records
        )
        projection = json.loads(parameters["records_json"])
        self.assertEqual(parameters["attribute"], "victim_count")
        self.assertEqual(projection, [{"victim_count": v} for v in (0, 1, 2, 3, None, None)])
        raw = descriptive_statistics_json(parameters["records_json"], parameters["attribute"])
        parsed = self.evaluate(
            "return api.parseDescriptiveStatisticsResult(argument.raw, argument.records, 'victim_count');",
            {"raw": raw, "records": records},
        )
        self.assertEqual(parsed, json.loads(raw))
        self.assertEqual(parsed["metrics"]["first_quartile"], 0.75)
        self.assertEqual(parsed["metrics"]["third_quartile"], 2.25)
        self.assertAlmostEqual(parsed["metrics"]["sample_variance"], 5 / 3)

    def test_empty_missing_singleton_constant_and_quartiles(self):
        fixtures = [[], [{}, {"suspect_count": None}], [{"suspect_count": 3}],
                    [{"suspect_count": 2}, {"suspect_count": 2}]]
        fixtures.extend(
            [{"suspect_count": value} for value, count in enumerate(counts) for _ in range(count)]
            for counts in itertools.product(range(3), repeat=4)
        )
        cases = []
        for records in fixtures:
            raw = descriptive_statistics_json(json.dumps(records), "suspect_count")
            cases.append({"records": records, "raw": raw})
        parsed = self.evaluate(
            """return argument.map(c =>
                api.parseDescriptiveStatisticsResult(c.raw, c.records, 'suspect_count'));""",
            cases,
        )
        self.assertEqual(parsed, [json.loads(case["raw"]) for case in cases])
        self.assertIsNone(parsed[0]["zero_variance"])
        self.assertTrue(all(value is None for value in parsed[1]["metrics"].values()))
        self.assertIsNone(parsed[2]["metrics"]["sample_variance"])
        self.assertTrue(parsed[3]["zero_variance"])
        self.assertEqual(parsed[3]["metrics"]["sample_standard_deviation"], 0)

    def test_rejects_malformed_and_inconsistent_results(self):
        records = [{"victim_count": value} for value in (0, 1, 2, 3, None)]
        result = descriptive_statistics(json.dumps(records), "victim_count")
        outcomes = self.evaluate(
            """const {records, result} = argument;
            const mutations = [
              p => {p.attribute = 'suspect_count';},
              p => {p.total_records++;}, p => {p.valid_count--;},
              p => {p.missing_count++;}, p => {p.invalid_count++;},
              p => {p.zero_variance = true;},
              p => {p.unrepresentable_metrics = ['mean'];},
              p => {p.unrepresentable_metrics = null;},
              p => {p.extra = 1;}, p => {delete p.valid_count;},
              p => {p.metrics.extra = 1;}, p => {delete p.metrics.median;},
              p => {p.metrics = null;}, p => {p.metrics.mean = '1.5';},
              p => {p.valid_count--; p.missing_count++;},
              ...Object.keys(result.metrics).map(key => p => {p.metrics[key] += 0.01;})
            ];
            const invalid = [null, 12, '', '{', 'null', '[]',
              ...mutations.map(mutate => {
                const copy = JSON.parse(JSON.stringify(result));
                mutate(copy);
                return JSON.stringify(copy);
              }),
              JSON.stringify(result).replace('"mean":1.5', '"mean":1e400')];
            return invalid.map(raw => {
              try { api.parseDescriptiveStatisticsResult(raw, records, 'victim_count'); return false; }
              catch { return true; }
            });""",
            {"records": records, "result": result},
        )
        self.assertTrue(all(outcomes), outcomes)

    def test_rejects_invalid_inputs_in_both_entry_points(self):
        outcomes = self.evaluate(
            """const invalid = [
              [null, 'victim_count'], [{}, 'victim_count'],
              [[null], 'victim_count'], [[[]], 'victim_count'], [new Array(1), 'victim_count'],
              [[], 'other'], [[], ''], [[], null], [[], new String('victim_count')],
              ...[-1, 4, 1.5, '1', '', false, {}, [], NaN, Infinity, -Infinity]
                .map(value => [[{victim_count: value}], 'victim_count'])
            ];
            return invalid.map(([records, attribute]) => {
              return [
                () => api.descriptiveStatisticsParameters(records, attribute),
                () => api.parseDescriptiveStatisticsResult('{}', records, attribute)
              ].map(call => { try { call(); return null; } catch (error) { return error.message; } });
            });"""
        )
        self.assertTrue(all(pair[0] and pair[0] == pair[1] for pair in outcomes), outcomes)

    def test_tolerance_is_tight_and_suspect_projection_is_supported(self):
        records = [{"suspect_count": 0}, {"suspect_count": 0}, {"suspect_count": 1}, {}]
        raw = descriptive_statistics_json(json.dumps(records), "suspect_count")
        result = self.evaluate(
            """const parameters = api.descriptiveStatisticsParameters(argument.records, 'suspect_count');
            const result = JSON.parse(argument.raw);
            result.metrics.mean += 1e-13;
            const accepted = api.parseDescriptiveStatisticsResult(
              JSON.stringify(result), argument.records, 'suspect_count');
            result.metrics.mean += 1e-8;
            let rejected = false;
            try { api.parseDescriptiveStatisticsResult(JSON.stringify(result), argument.records, 'suspect_count'); }
            catch { rejected = true; }
            return {parameters, accepted, rejected};""",
            {"raw": raw, "records": records},
        )
        self.assertEqual(json.loads(result["parameters"]["records_json"]), [
            {"suspect_count": 0}, {"suspect_count": 0}, {"suspect_count": 1},
            {"suspect_count": None},
        ])
        self.assertTrue(result["rejected"])
        self.assertAlmostEqual(result["accepted"]["metrics"]["mean"], 1 / 3)

    def test_rejects_invalid_null_and_zero_variance_metrics(self):
        cases = []
        for records in ([], [{"victim_count": 1}], [{"victim_count": 1}] * 2):
            result = descriptive_statistics(json.dumps(records), "victim_count")
            cases.append({"records": records, "result": result})
        outcomes = self.evaluate(
            """return argument.flatMap(({records, result}, i) => {
              const mutations = i === 0
                ? [p => {p.metrics.sum = 0;}, p => {p.zero_variance = false;}]
                : i === 1
                  ? [p => {p.metrics.sample_variance = 0;}, p => {p.zero_variance = true;}]
                  : [p => {p.metrics.sample_variance = 1e-14;}, p => {p.zero_variance = false;}];
              return mutations.map(mutate => {
                const copy = JSON.parse(JSON.stringify(result));
                mutate(copy);
                try { api.parseDescriptiveStatisticsResult(JSON.stringify(copy), records, 'victim_count'); return false; }
                catch { return true; }
              });
            });""",
            cases,
        )
        self.assertTrue(all(outcomes), outcomes)


if __name__ == "__main__":
    unittest.main()
