import functools
import http.server
import json
import pathlib
import sys
import threading
import time
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
sys.path.insert(0, str(ROOT / "notebooks"))
from near_repeat import near_repeat_analysis_json


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class NearRepeatClientTests(unittest.TestCase):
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
        cls.page.goto(f"http://127.0.0.1:{cls.server.server_port}/tests/test_near_repeat_client.py")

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
                const api = await import('/near-repeat-client.js');
                return await new Function('api', 'argument', body)(api, argument);
            }""",
            {"body": body, "argument": argument},
        )

    def parameters(self, events, distance="[0,1,2]", time_edges="[0,2,3]",
                   permutations="1", seed="0"):
        return self.evaluate(
            """return api.nearRepeatParameters(
                argument.events, argument.distance, argument.time,
                argument.permutations, argument.seed);""",
            {
                "events": events, "distance": distance, "time": time_edges,
                "permutations": permutations, "seed": seed,
            },
        )

    def roundtrip(self, events, distance="[0,1,2]", time_edges="[0,2,3]",
                  permutations="1", seed="0"):
        params = self.parameters(events, distance, time_edges, permutations, seed)
        raw = near_repeat_analysis_json(**params)
        parsed = self.evaluate(
            "return api.parseNearRepeatResult(argument.raw, argument.params);",
            {"raw": raw, "params": params},
        )
        self.assertEqual(parsed, json.loads(raw))
        return params, parsed, raw

    @staticmethod
    def edge_fixture():
        return [
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00.000Z"},
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00.000Z"},
            {"x": 1, "y": 0, "timestamp": "2024-01-01T00:00:02.000Z"},
            {"x": 2, "y": 0, "timestamp": "2024-01-01T00:00:03.000Z"},
        ]

    def test_parameters_and_notebook_roundtrip_exact_edges_and_ties(self):
        events = self.edge_fixture()
        # Exact interior boundaries go to the following half-open bin.
        params, result, _ = self.roundtrip(events)
        self.assertEqual(set(params), {
            "records_json", "distance_edges_json", "time_edges_seconds_json",
            "distance_unit", "permutations", "random_seed",
        })
        self.assertEqual(params["distance_unit"], "meters")
        self.assertEqual(params["permutations"], 1)
        self.assertEqual(params["random_seed"], 0)
        self.assertEqual(set(json.loads(params["records_json"])[0]), {"x", "y", "timestamp"})
        self.assertEqual([cell["observed_pairs"] for cell in result["cells"]], [1, 0, 1, 2])
        self.assertEqual(result["pair_totals"], {
            "all_unordered_pairs": 6,
            "observed_pairs_inside_both_bin_ranges": 4,
            "pairs_outside_at_least_one_bin_range": 2,
        })

    def test_synthetic_fixtures_match_notebook_oracle(self):
        fixtures = [
            self.edge_fixture(),
            [
                {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00.000Z"},
                {"x": 0.5, "y": 0, "timestamp": "2024-01-01T00:00:00.000Z"},
                {"x": 10, "y": 0, "timestamp": "2024-01-01T00:00:10.000Z"},
                {"x": 10.5, "y": 0, "timestamp": "2024-01-01T00:00:10.000Z"},
            ],
            [
                {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00.001Z"},
                {"x": 3, "y": 4, "timestamp": "2024-01-01T00:00:01.001Z"},
                {"x": 6, "y": 8, "timestamp": "2024-01-01T00:00:02.001Z"},
            ],
        ]
        for index, events in enumerate(fixtures):
            with self.subTest(fixture=index):
                _, result, _ = self.roundtrip(
                    events, "[0,5,10,20]", "[0,1,2,20]", "9", "17"
                )
                self.assertEqual(len(result["cells"]), 9)

    def test_permutation_and_seed_input_ceiling(self):
        events = self.edge_fixture()[:2]
        _, result, _ = self.roundtrip(events, "[0,1]", "[0,2]", "499", "9007199254740991")
        self.assertEqual(result["permutations"], 499)
        self.assertEqual(result["random_seed"], 9007199254740991)

    def test_rejects_malformed_forged_and_shifted_observations(self):
        params = self.parameters(self.edge_fixture())
        raw = near_repeat_analysis_json(**params)
        outcomes = self.evaluate(
            """const {params, raw} = argument;
            const result = JSON.parse(raw);
            const mutations = [
              p => {p.cells[0].observed_pairs++;},
              // Preserve the observed total but put a real count in the wrong cell.
              p => {[p.cells[0].observed_pairs, p.cells[1].observed_pairs] =
                    [p.cells[1].observed_pairs, p.cells[0].observed_pairs];},
              p => {p.cells[0].permutation_mean_pairs = 99;},
              p => {p.cells[0].permutation_mean_pairs = '0';},
              p => {p.cells[0].permutation_counts_at_least_observed = params.permutations + 1;},
              p => {p.cells[0].p_value_upper_tail_plus_one = 0.25;},
              p => {p.cells.pop();},
              p => {p.cells.push({...p.cells[0], distance_bin_index: 99});},
              p => {delete p.cells[0].observed_pairs;},
              p => {p.cells[0].extra = 1;},
              p => {p.distance_unit = 'feet';},
              p => {p.permutations++;},
              p => {p.pair_totals.observed_pairs_inside_both_bin_ranges++;},
              p => {p.input_completeness.missing_or_invalid_records_dropped = 1;},
              p => {p.extra = true;}
            ];
            return [
              null, 2, '', '{', '[]',
              '{"method":"a","method":"b"}',
              ...mutations.map(mutate => {
                const copy = JSON.parse(JSON.stringify(result));
                mutate(copy);
                return JSON.stringify(copy);
              }),
              raw.replace('"permutation_mean_pairs":0', '"permutation_mean_pairs":1e400')
            ].map(value => {
              try { api.parseNearRepeatResult(value, params); return false; }
              catch { return true; }
            });""",
            {"params": params, "raw": raw},
        )
        self.assertTrue(all(outcomes), outcomes)

    def test_rejects_invalid_events_edges_and_job_limits(self):
        good = self.edge_fixture()
        invalid_events = [
            [],
            good[:1],
            good + [good[0]] * 247,
            [dict(good[0], extra=1), good[1]],
            [{"x": True, "y": 0, "timestamp": good[0]["timestamp"]}, good[1]],
            [{"x": 1e12 + 1, "y": 0, "timestamp": good[0]["timestamp"]}, good[1]],
            [{"x": 0, "y": 0, "timestamp": "2024-02-30T00:00:00.000Z"}, good[1]],
            [{"x": 0, "y": 0, "timestamp": "0000-01-01T00:00:00.000Z"}, good[1]],
            [{"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00Z"}, good[1]],
            [{"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00.00Z"}, good[1]],
        ]
        invalid = self.evaluate(
            """const {good, invalidEvents} = argument;
            const cases = invalidEvents.map(events =>
              [events, '[0,1]', '[0,2]', '1', '0']);
            cases.push([
              [{x: 0, y: Infinity, timestamp: good[0].timestamp}, good[1]],
              '[0,1]', '[0,2]', '1', '0'
            ]);
            cases.push(
              [good, '[1,2]', '[0,2]', '1', '0'],
              [good, '[0,1,1]', '[0,2]', '1', '0'],
              [good, '[0,1e400]', '[0,2]', '1', '0'],
              [good, ' '.repeat(4097), '[0,2]', '1', '0'],
              [good, '[0,1,2,3,4,5,6,7,8,9,10,11]', '[0,2]', '1', '0'],
              [good, '[0,1]', '[0,NaN]', '1', '0'],
              [good, '[0,1]', '[0,2]', '0', '0'],
              [good, '[0,1]', '[0,2]', '500', '0'],
              [good, '[0,1]', '[0,2]', '1.5', '0'],
              [good, '[0,1]', '[0,2]', '1', '-1'],
              [good, '[0,1]', '[0,2]', '1', '9007199254740992']
            );
            return cases.map(args => {
              try { api.nearRepeatParameters(...args); return false; }
              catch { return true; }
            });""",
            {"good": good, "invalidEvents": invalid_events},
        )
        self.assertTrue(all(invalid), invalid)

        too_many = [dict(good[0], x=index) for index in range(250)]
        rejected = self.evaluate(
            """try {
              api.nearRepeatParameters(argument.events, '[0,1]', '[0,2]', '385', '0');
              return false;
            } catch (error) { return error.message.includes('work limit'); }""",
            {"events": too_many},
        )
        self.assertTrue(rejected)

    def test_maximum_work_and_cell_output_bounds(self):
        events = [
            {"x": 0, "y": 0, "timestamp": "2024-01-01T00:00:00.000Z"}
            for _ in range(250)
        ]
        started = time.monotonic()
        params, result, raw = self.roundtrip(
            events, json.dumps(list(range(11))), json.dumps(list(range(11))), "384", "9007199254740991"
        )
        self.assertLess(time.monotonic() - started, 60)
        self.assertEqual(params["permutations"], 384)
        self.assertEqual(len(result["cells"]), 100)
        self.assertLessEqual(len(raw), 262144)
        self.assertEqual(result["pair_totals"]["all_unordered_pairs"], 31125)
        self.assertEqual(result["cells"][0]["observed_pairs"], 31125)


if __name__ == "__main__":
    unittest.main()
