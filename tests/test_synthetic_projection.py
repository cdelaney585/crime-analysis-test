import functools
import http.server
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class SyntheticProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT)))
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
        origin = f"http://127.0.0.1:{self.server.server_port}/"
        self.page.route("**/*", lambda route: route.continue_()
                        if route.request.url.startswith(origin) else route.abort())
        self.page.goto(origin + "tests/test_synthetic_projection.py")
        self.page.evaluate("""async () => {
          window.project = (await import('/synthetic-projection.js')).projectSyntheticCoordinates;
          window.nearRepeat = (await import('/near-repeat-workflow.js')).projectNearRepeatRecords;
          window.calls = {loader: 0, load: 0, execute: 0};
          class Point { constructor(values) { Object.assign(this, values); } }
          class SpatialReference { constructor(values) { Object.assign(this, values); } }
          window.operator = {
            isLoaded: () => false,
            async load() { calls.load++; },
            execute(point, target) {
              calls.execute++;
              if (!(point instanceof Point) || point.spatialReference.wkid !== 4326 ||
                  !(target instanceof SpatialReference) || target.wkid !== 32616) {
                throw new Error('unexpected projection arguments');
              }
              return {type: 'point', spatialReference: target,
                x: (point.longitude + 90) * 1000, y: point.latitude * 1000};
            }
          };
          window.loader = async () => {
            calls.loader++;
            return {Point, SpatialReference, projectOperator: operator};
          };
          window.errorOf = async action => {
            try { await action(); return null; } catch (error) { return error.message; }
          };
        }""")

    def tearDown(self):
        self.page.close()

    def test_empty_needs_no_projection_modules(self):
        self.assertEqual(self.page.evaluate("async () => project([], loader)"), [])
        self.assertEqual(self.page.evaluate("calls"), {"loader": 0, "load": 0, "execute": 0})

    def test_singleton_and_multiple_preserve_order_without_mutation(self):
        result = self.page.evaluate("""async () => {
          const records = Object.freeze([
            Object.freeze({longitude: -87, latitude: 41, incident_date: 'not needed', extra: 7}),
            Object.freeze({longitude: -89, latitude: 42}),
            Object.freeze({longitude: -87, latitude: 41})
          ]);
          const before = JSON.stringify(records);
          const singleton = await project(records.slice(0, 1), loader);
          operator.isLoaded = () => true;
          const multiple = await project(records, loader);
          multiple[0].x = -1;
          return {singleton, multiple, unchanged: JSON.stringify(records) === before, calls};
        }""")
        self.assertEqual(result["singleton"], [{"x": 3000, "y": 41000}])
        self.assertEqual(result["multiple"], [
            {"x": -1, "y": 41000}, {"x": 1000, "y": 42000}, {"x": 3000, "y": 41000}])
        self.assertTrue(result["unchanged"])
        self.assertEqual(result["calls"], {"loader": 2, "load": 1, "execute": 4})

    def test_all_ten_thousand_records_are_projected_in_order(self):
        result = self.page.evaluate("""async () => {
          const records = Array.from({length: 10000}, (_, i) =>
            ({longitude: -89, latitude: i / 1000}));
          const output = await project(records, loader);
          return {length: output.length, calls,
            ordered: output.every((point, i) => point.x === 1000 &&
              point.y === records[i].latitude * 1000)};
        }""")
        self.assertEqual(result["length"], 10000)
        self.assertTrue(result["ordered"])
        self.assertEqual(result["calls"], {"loader": 1, "load": 1, "execute": 10000})

    def test_inclusive_and_exclusive_zone_bounds(self):
        result = self.page.evaluate("""async () => project([
          {longitude: -90, latitude: 0},
          {longitude: -84.000000001, latitude: 84}
        ], loader)""")
        self.assertEqual(result[0], {"x": 0, "y": 0})
        self.assertAlmostEqual(result[1]["x"], 6000, places=5)
        self.assertEqual(result[1]["y"], 84000)

    def test_malformed_records_rejected_before_loading_including_late_point(self):
        result = self.page.evaluate("""async () => {
          const good = {longitude: -87, latitude: 41};
          const badPoints = [
            null, undefined, {}, [], {longitude: -87}, {latitude: 41},
            ...[-180, 180, -90.000001, -84, 0, NaN, Infinity, -Infinity, '-87', null]
              .map(longitude => ({...good, longitude})),
            ...[-90, 90, -0.000001, 84.000001, NaN, Infinity, -Infinity, '41', null]
              .map(latitude => ({...good, latitude}))
          ];
          const cases = [null, {}, 'records', Array(10001).fill(good), Array(2),
            ...badPoints.map(point => [good, point])];
          const late = Array(10000).fill(good);
          late[9999] = {...good, longitude: -84};
          cases.push(late);
          const errors = [];
          for (const records of cases) errors.push(await errorOf(() => project(records, loader)));
          return {errors, calls};
        }""")
        self.assertTrue(all(result["errors"]), result)
        self.assertEqual(result["calls"], {"loader": 0, "load": 0, "execute": 0})

    def test_bad_projection_results_fail_explicitly_without_mutation(self):
        result = self.page.evaluate("""async () => {
          const records = Object.freeze([Object.freeze({longitude: -87, latitude: 41}),
            Object.freeze({longitude: -88, latitude: 42})]);
          const before = JSON.stringify(records);
          const good = {type: 'point', spatialReference: {wkid: 32616}, x: 1, y: 2};
          const badResults = [
            null, undefined, {}, {...good, type: 'multipoint'},
            {...good, spatialReference: null}, {...good, spatialReference: {wkid: 4326}},
            {...good, spatialReference: {wkid: '32616'}},
            ...[NaN, Infinity, -Infinity, '1', null, undefined].flatMap(value =>
              [{...good, x: value}, {...good, y: value}])
          ];
          const errors = [];
          for (const bad of badResults) {
            let index = 0;
            operator.execute = () => index++ === 0 ? good : bad;
            errors.push(await errorOf(() => project(records, loader)));
          }
          return {errors, unchanged: JSON.stringify(records) === before};
        }""")
        self.assertTrue(result["unchanged"])
        self.assertTrue(all(message == "ArcGIS could not project every event to WGS 84 / UTM zone 16N."
                            for message in result["errors"]))

    def test_loader_operator_load_and_execution_errors_propagate(self):
        result = self.page.evaluate("""async () => {
          const records = [{longitude: -87, latitude: 41}];
          const errors = [await errorOf(() => project(records, async () => {
            throw new Error('loader failed');
          }))];
          operator.load = async () => { throw new Error('load failed'); };
          errors.push(await errorOf(() => project(records, loader)));
          operator.isLoaded = () => true;
          operator.execute = () => { throw new Error('execute failed'); };
          errors.push(await errorOf(() => project(records, loader)));
          return errors;
        }""")
        self.assertEqual(result, ["loader failed", "load failed", "execute failed"])

    def test_near_repeat_keeps_limits_timestamp_rules_and_error_precedence(self):
        result = self.page.evaluate("""async () => {
          const good = Object.freeze({longitude: -87, latitude: 41,
            incident_date: '2024-02-29T12:34:56.789Z'});
          const cases = [[], [good], Array(251).fill(good),
            [good, {...good, longitude: -84, incident_date: null}],
            ...[undefined, null, 0, '', '0000-01-01T00:00:00.000Z',
              '2023-02-29T12:34:56.789Z', '2024-02-30T12:34:56.789Z',
              '2024-02-29T12:34:56Z', '2024-02-29T12:34:56.789+00:00']
              .map(incident_date => [good, {...good, incident_date}]),
            [{...good, incident_date: null}, {...good, longitude: -84}]];
          const errors = [];
          for (const records of cases) errors.push(await errorOf(() => nearRepeat(records, loader)));
          const before = {...calls};
          const output = await nearRepeat(Object.freeze(Array(250).fill(good)), loader);
          return {errors, before, output, calls};
        }""")
        self.assertEqual(result["before"], {"loader": 0, "load": 0, "execute": 0})
        self.assertEqual(result["errors"][:3], [
            "Apply filters to select 2 to 250 complete synthetic events; no records are sampled or dropped."] * 3)
        self.assertEqual(result["errors"][3],
                         "Every event must have coordinates within WGS 84 / UTM zone 16N.")
        self.assertTrue(all(message == "Every event must have a valid UTC timestamp."
                            for message in result["errors"][4:]))
        self.assertEqual(result["output"], [
            {"x": 3000, "y": 41000, "timestamp": "2024-02-29T12:34:56.789Z"}] * 250)
        self.assertEqual(result["calls"], {"loader": 1, "load": 1, "execute": 250})


if __name__ == "__main__":
    unittest.main()
