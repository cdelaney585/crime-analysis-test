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


class ProximitySearchTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_proximity_search.py")

    def tearDown(self):
        self.page.close()

    def install_workflow(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `
            <button id="origin">Use selection</button><button id="run">Search</button>
            <input id="distance" value="10"><p id="origin-status"></p><p id="status"></p><div id="results"></div>`;
          const {initializeProximitySearch} = await import('/proximity-search.js');
          window.snapshot = {status: 'ready', revision: 1, records: [
            {OBJECTID: 1, incident_id: 'A', longitude: 0, latitude: 0},
            {OBJECTID: 2, incident_id: 'B', longitude: 10, latitude: 0},
            {OBJECTID: 3, incident_id: 'C', longitude: 11, latitude: 0},
            {OBJECTID: 4, incident_id: '<img src=x>', longitude: 0, latitude: 0}
          ]};
          window.selected = [1];
          window.holdLoad = false;
          class Point { constructor(values) { Object.assign(this, values); } }
          const geodeticDistanceOperator = {
            isLoaded: () => true, async load() {},
            execute: (a, b) => Math.abs(a.longitude - b.longitude)
          };
          initializeProximitySearch({
            getSnapshot: () => window.snapshot,
            isSnapshotCurrent: revision => window.snapshot.status === 'ready' &&
              !window.snapshot.incomplete && window.snapshot.revision === revision,
            getSelectedIds: () => window.selected,
            selectIncident: async (id, revision, current) => {
              if (current()) window.opened = {id, revision};
            },
            loadGeodetic: async () => {
              if (window.holdLoad) await new Promise(resolve => {window.releaseLoad = resolve;});
              return {Point, geodeticDistanceOperator};
            },
            originButton: document.querySelector('#origin'), runButton: document.querySelector('#run'),
            distanceInput: document.querySelector('#distance'), originStatus: document.querySelector('#origin-status'),
            status: document.querySelector('#status'), results: document.querySelector('#results')
          });
        }""")

    def test_inclusive_radius_coincident_records_and_source_links(self):
        self.install_workflow()
        self.page.evaluate("window.snapshot.records[1].incident_id = ''")
        self.page.locator("#origin").click()
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertIn("2 other incidents", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 2)
        self.assertEqual(self.page.locator("#results img").count(), 0)
        self.assertEqual(self.page.locator("#results tbody tr").nth(0).locator("td").first.inner_text(), "4")
        self.assertEqual(self.page.locator("#results button").last.get_attribute("aria-label"),
                         "Open incident (no incident ID), working-set ID 2")
        self.page.locator("#results button").last.click()
        self.assertEqual(self.page.evaluate("window.opened"), {"id": 2, "revision": 1})
        self.assertIn("working-set ID 1", self.page.locator("#origin-status").inner_text())
        self.page.locator("#distance").fill("5")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_requires_exactly_one_selection_and_clears_on_working_set_change(self):
        self.install_workflow()
        self.page.evaluate("window.selected = [1, 2]")
        self.page.locator("#origin").click()
        self.assertTrue(self.page.locator("#run").is_disabled())
        self.assertIn("exactly one", self.page.locator("#origin-status").inner_text())
        self.page.evaluate("window.selected = [1]")
        self.page.locator("#origin").click()
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.page.evaluate("""() => {
          window.snapshot.revision++;
          document.dispatchEvent(new CustomEvent('working-set-changed'));
        }""")
        self.assertTrue(self.page.locator("#run").is_disabled())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_changed_distance_discards_inflight_search(self):
        self.install_workflow()
        self.page.evaluate("window.holdLoad = true")
        self.page.locator("#origin").click()
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseLoad === 'function'")
        self.page.locator("#distance").fill("5")
        self.page.evaluate("window.releaseLoad()")
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)
        self.assertIn("Distance changed", self.page.locator("#status").inner_text())

    def test_counts_all_matches_and_limits_display(self):
        self.install_workflow()
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 251}, (_, index) =>
            ({OBJECTID: index + 1, incident_id: `I${index}`, longitude: 0, latitude: 0}));
        }""")
        self.page.locator("#origin").click()
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertIn("250 other incidents", self.page.locator("#results").inner_text())
        self.assertIn("nearest 200", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 200)

    def test_invalid_records_limits_and_distance_errors_fail_closed(self):
        result = self.page.evaluate("""async () => {
          const {findNearbyRecords} = await import('/proximity-search.js');
          const valid = {OBJECTID: 1, longitude: 0, latitude: 0};
          const badOperator = async () => ({Point: class {constructor(v) {Object.assign(this, v);}},
            geodeticDistanceOperator: {isLoaded: () => true, execute: () => NaN}});
          const cases = [
            [[valid, {...valid}], 1, 5],
            [[valid, {...valid, OBJECTID: 2, longitude: 181}], 1, 5],
            [Array.from({length: 10001}, (_, i) => ({...valid, OBJECTID: i + 1})), 1, 5],
            [[valid], 2, 5], [[valid], 1, -1], [[valid], 1, 20100001],
            [[valid, {...valid, OBJECTID: 2}], 1, 5]
          ];
          const errors = [];
          for (const [records, origin, distance] of cases) {
            try { await findNearbyRecords(records, origin, distance, badOperator, () => true); }
            catch (error) { errors.push(error.message); }
          }
          return errors;
        }""")
        self.assertEqual(len(result), 7)
        self.assertIn("no results were used", result[-1])

    def test_actual_arcgis_geodesic_distance_at_equator(self):
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html")
        self.page.wait_for_function("!!window.$arcgis", timeout=30000)
        result = self.page.evaluate("""async () => {
          const {findNearbyRecords} = await import('/proximity-search.js');
          const [Point, geodeticDistanceOperator] = await window.$arcgis.import([
            '@arcgis/core/geometry/Point.js', '@arcgis/core/geometry/operators/geodeticDistanceOperator.js']);
          const records = [
            {OBJECTID: 1, longitude: 0, latitude: 0},
            {OBJECTID: 2, longitude: 1, latitude: 0},
            {OBJECTID: 3, longitude: 0, latitude: 0}
          ];
          const load = async () => ({Point, geodeticDistanceOperator});
          const included = await findNearbyRecords(records, 1, 111320, load, () => true);
          const excluded = await findNearbyRecords(records, 1, 111319, load, () => true);
          return {included: included.matches.map(m => ({id: m.record.OBJECTID, distance: m.distance})),
            excluded: excluded.matches.map(m => m.record.OBJECTID)};
        }""")
        self.assertEqual([item["id"] for item in result["included"]], [3, 2])
        self.assertAlmostEqual(result["included"][1]["distance"], 6378137 * 3.141592653589793 / 180, delta=0.01)
        self.assertEqual(result["excluded"], [3])


if __name__ == "__main__":
    unittest.main()
