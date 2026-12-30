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
            <button id="map">Show results on map</button>
            <input id="distance" value="10"><input id="time" value="">
            <select id="direction"><option value="either">Either</option><option value="before">Before</option>
              <option value="after">After</option></select>
            <p id="origin-status"></p><p id="status"></p><div id="results"></div>`;
          const {initializeProximitySearch} = await import('/proximity-search.js');
          window.snapshot = {status: 'ready', revision: 1, records: [
            {OBJECTID: 1, incident_id: 'A', longitude: 0, latitude: 0, incident_date: '2024-01-01T00:00:00.000Z'},
            {OBJECTID: 2, incident_id: 'B', longitude: 10, latitude: 0, incident_date: '2024-01-01T02:00:00.000Z'},
            {OBJECTID: 3, incident_id: 'C', longitude: 11, latitude: 0, incident_date: '2024-01-01T03:00:00.000Z'},
            {OBJECTID: 4, incident_id: '<img src=x>', longitude: 0, latitude: 0, incident_date: null}
          ]};
          window.selected = [1];
          window.holdLoad = false;
          window.mapped = null;
          window.mapFailure = false;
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
            setMapResults: result => {
              if (result && window.mapFailure) throw new Error('Map unavailable');
              window.mapped = result;
            },
            loadGeodetic: async () => {
              if (window.holdLoad) await new Promise(resolve => {window.releaseLoad = resolve;});
              return {Point, geodeticDistanceOperator};
            },
            originButton: document.querySelector('#origin'), runButton: document.querySelector('#run'),
            mapButton: document.querySelector('#map'),
            distanceInput: document.querySelector('#distance'), timeInput: document.querySelector('#time'),
            directionInput: document.querySelector('#direction'),
            originStatus: document.querySelector('#origin-status'),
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
        self.page.locator("#time").fill("5")
        self.page.evaluate("window.releaseLoad()")
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)
        self.assertIn("Search options changed", self.page.locator("#status").inner_text())

    def test_optional_absolute_time_filter_accounts_for_missing_spatial_matches(self):
        self.install_workflow()
        self.page.evaluate("""() => {
          window.snapshot.records.push(
            {OBJECTID: 5, incident_id: 'Earlier', longitude: 1, latitude: 0, incident_date: '2023-12-31T23:00:00.000Z'},
            {OBJECTID: 6, incident_id: 'Far missing', longitude: 20, latitude: 0, incident_date: null});
        }""")
        self.page.locator("#origin").click()
        self.page.locator("#time").fill("2")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        text = self.page.locator("#results").inner_text()
        self.assertIn("2 other incidents", text)
        self.assertIn("1 spatial match was excluded for missing or invalid timestamps", text)
        self.assertIn("Earlier", text)
        self.assertIn("B", text)
        self.assertEqual(self.page.locator("#results tbody tr").count(), 2)
        self.page.evaluate("window.snapshot.records[0].incident_date = null")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('failed')")
        self.assertIn("origin needs a valid timestamp", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

    def test_time_direction_and_inclusive_boundaries_with_or_without_a_limit(self):
        self.install_workflow()
        self.page.evaluate("""() => {
          window.snapshot.records.push(
            {OBJECTID: 5, incident_id: 'Earlier', longitude: 1, latitude: 0, incident_date: '2023-12-31T23:00:00.000Z'},
            {OBJECTID: 6, incident_id: 'Same time', longitude: 2, latitude: 0, incident_date: '2024-01-01T00:00:00.000Z'},
            {OBJECTID: 7, incident_id: 'Later boundary', longitude: 3, latitude: 0, incident_date: '2024-01-01T01:00:00.000Z'});
        }""")
        self.page.locator("#origin").click()
        self.page.locator("#direction").select_option("before")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        text = self.page.locator("#results").inner_text()
        self.assertIn("2 other incidents", text)
        self.assertIn("At or before the origin", text)
        self.assertIn("No maximum UTC time difference", text)
        self.assertIn("1 spatial match was excluded for missing or invalid timestamps", text)
        self.assertEqual(self.page.locator("#results tbody tr td:first-of-type").all_inner_texts(), ["5", "6"])
        self.page.locator("#map").click()
        self.page.locator("#direction").select_option("after")
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.assertTrue(self.page.locator("#map").is_disabled())
        self.page.locator("#time").fill("1")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertIn("At or after the origin", self.page.locator("#results").inner_text())
        self.assertEqual(self.page.locator("#results tbody tr td:first-of-type").all_inner_texts(), ["6", "7"])
        self.page.locator("#time").fill("0")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertEqual(self.page.locator("#results tbody tr td:first-of-type").all_inner_texts(), ["6"])
        self.page.locator("#time").fill("")
        self.page.evaluate("window.snapshot.records[0].incident_date = null")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('failed')")
        self.assertIn("origin needs a valid timestamp", self.page.locator("#status").inner_text())

    def test_tiny_nonzero_values_are_not_displayed_as_zero(self):
        self.install_workflow()
        self.page.evaluate("""() => {
          window.snapshot.records = [window.snapshot.records[0],
            {OBJECTID: 8, incident_id: 'Near', longitude: 0.001, latitude: 0,
             incident_date: '2023-12-31T23:59:59.999Z'}];
        }""")
        self.page.locator("#origin").click()
        self.page.locator("#direction").select_option("before")
        self.page.locator("#time").fill("0.0000003")
        self.page.locator("#run").click()
        self.page.wait_for_function("document.querySelector('#status').textContent.includes('completed')")
        self.assertEqual(self.page.locator("#results tbody tr td").all_inner_texts(),
                         ["8", "<0.01", "<0.01"])
        self.assertIn("filters use unrounded values", self.page.locator("#results").inner_text())
        self.assertIn("at most 3e-7 hours", self.page.locator("#results").inner_text())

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

    def test_map_display_is_capped_optional_and_cleared_on_invalidation(self):
        self.install_workflow()
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 251}, (_, index) =>
            ({OBJECTID: index + 1, incident_id: `I${index}`, longitude: 0, latitude: 0}));
        }""")
        self.page.locator("#origin").click()
        self.page.locator("#run").click()
        self.page.wait_for_function("!document.querySelector('#map').disabled")
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.page.locator("#map").click()
        self.assertEqual(self.page.evaluate("window.mapped.origin.OBJECTID"), 1)
        self.assertEqual(self.page.evaluate("window.mapped.matches.length"), 200)
        self.assertEqual(self.page.evaluate("window.mapped.matches[199].record.OBJECTID"), 201)
        self.page.locator("#map").click()
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.page.locator("#map").click()
        self.page.locator("#distance").fill("5")
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.assertTrue(self.page.locator("#map").is_disabled())

    def test_map_display_rejects_stale_results_and_reports_errors(self):
        self.install_workflow()
        self.page.locator("#origin").click()
        self.page.locator("#run").click()
        self.page.wait_for_function("!document.querySelector('#map').disabled")
        self.page.evaluate("window.mapFailure = true")
        self.page.locator("#map").click()
        self.assertIn("Map unavailable", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.page.evaluate("document.querySelector('#distance').value = '2'")
        self.page.locator("#map").click()
        self.assertIn("no longer current", self.page.locator("#status").inner_text())
        self.assertTrue(self.page.locator("#map").is_disabled())
        self.assertEqual(self.page.locator("#results tbody tr").count(), 0)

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
            try { await findNearbyRecords(records, origin, distance, null, 'either', badOperator, () => true); }
            catch (error) { errors.push(error.message); }
          }
          for (const time of [-1, 90000001, NaN]) {
            try { await findNearbyRecords([valid], 1, 5, time, 'either', badOperator, () => true); }
            catch (error) { errors.push(error.message); }
          }
          try { await findNearbyRecords([valid], 1, 5, null, 'invalid', badOperator, () => true); }
          catch (error) { errors.push(error.message); }
          return errors;
        }""")
        self.assertEqual(len(result), 11)
        self.assertIn("no results were used", result[6])
        self.assertTrue(all("time difference" in error for error in result[7:10]))
        self.assertIn("time direction", result[10])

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
          const included = await findNearbyRecords(records, 1, 111320, null, 'either', load, () => true);
          const excluded = await findNearbyRecords(records, 1, 111319, null, 'either', load, () => true);
          return {included: included.matches.map(m => ({id: m.record.OBJECTID, distance: m.distance})),
            excluded: excluded.matches.map(m => m.record.OBJECTID)};
        }""")
        self.assertEqual([item["id"] for item in result["included"]], [3, 2])
        self.assertAlmostEqual(result["included"][1]["distance"], 6378137 * 3.141592653589793 / 180, delta=0.01)
        self.assertEqual(result["excluded"], [3])


if __name__ == "__main__":
    unittest.main()
