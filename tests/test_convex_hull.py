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


class ConvexHullTests(unittest.TestCase):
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
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_convex_hull.py")

    def tearDown(self):
        self.page.close()

    def install_workflow(self):
        self.page.evaluate("""async () => {
          document.body.innerHTML = `<button id="run">Create</button><button id="clear">Clear</button>
            <div id="selection"></div><p id="status"></p>`;
          const {initializeConvexHull} = await import('/convex-hull.js');
          window.snapshot = {status: 'ready', revision: 1, records: [
            {OBJECTID: 1, longitude: 0, latitude: 0},
            {OBJECTID: 2, longitude: 1, latitude: 0},
            {OBJECTID: 3, longitude: 0, latitude: 1},
            {OBJECTID: 4, longitude: 1, latitude: 1}
          ]};
          window.selected = [1, 2, 3];
          window.mapped = null;
          window.holdLoad = false;
          window.operatorFailure = false;
          class Multipoint { constructor(values) { Object.assign(this, values); } }
          initializeConvexHull({
            getSnapshot: () => window.snapshot,
            getSelectedIds: () => window.selected,
            selectionTarget: document.querySelector('#selection'),
            loadOperator: async () => {
              if (window.holdLoad) await new Promise(resolve => { window.releaseLoad = resolve; });
              return {Multipoint, convexHullOperator: {execute(points) {
                if (window.operatorFailure) throw new Error('Operator failed');
                return {type: 'polygon', spatialReference: {wkid: 4326}, points: points.points};
              }}};
            },
            setMapHull: hull => {window.mapped = hull;},
            runButton: document.querySelector('#run'),
            clearButton: document.querySelector('#clear'),
            status: document.querySelector('#status')
          });
        }""")

    def test_selection_validation_fails_closed(self):
        self.install_workflow()
        cases = [
            ("window.selected = [1, 2]", "Select 3 to 10,000"),
            ("window.selected = Array.from({length: 10001}, (_, i) => i + 1)", "Select 3 to 10,000"),
            ("window.selected = [1, 2, 2]", "could not be verified"),
            ("window.selected = [1, 2, 99]", "could not be verified"),
            ("window.selected = [1, 2, 3]; window.snapshot.records[0].latitude = 86", "latitude range"),
            ("window.snapshot.records[0].latitude = 0; window.snapshot.records[1].longitude = 180",
             "span 180 degrees"),
            ("window.snapshot.status = 'loading'", "No complete applied working set")
        ]
        for setup, message in cases:
            with self.subTest(message=message):
                self.page.evaluate(setup)
                self.page.locator("#run").click()
                self.assertIn(message, self.page.locator("#status").inner_text())
                self.assertIsNone(self.page.evaluate("window.mapped"))

    def test_hull_clears_on_selection_or_working_set_change(self):
        self.install_workflow()
        self.page.locator("#run").click()
        self.page.wait_for_function("window.mapped !== null")
        self.assertIn("3 selected incidents", self.page.locator("#status").inner_text())
        self.assertFalse(self.page.locator("#clear").is_disabled())
        self.page.locator("#clear").click()
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.page.locator("#run").click()
        self.page.wait_for_function("window.mapped !== null")
        self.page.evaluate("""() => {
          window.selected = [2, 3, 4];
          document.querySelector('#selection').dispatchEvent(new Event('arcgisSelectionChange'));
        }""")
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.assertTrue(self.page.locator("#clear").is_disabled())
        self.page.locator("#run").click()
        self.page.wait_for_function("window.mapped !== null")
        self.page.evaluate("document.dispatchEvent(new Event('working-set-changed'))")
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.assertIn("working set changed", self.page.locator("#status").inner_text())

    def test_inflight_changes_and_operator_failure_never_display_a_hull(self):
        self.install_workflow()
        self.page.evaluate("window.holdLoad = true")
        self.page.locator("#run").click()
        self.page.wait_for_function("typeof window.releaseLoad === 'function'")
        self.page.evaluate("window.selected = [2, 3, 4]; window.releaseLoad()")
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertIsNone(self.page.evaluate("window.mapped"))
        self.assertIn("discarded", self.page.locator("#status").inner_text())
        self.page.evaluate("window.holdLoad = false; window.operatorFailure = true")
        self.page.locator("#run").click()
        self.page.wait_for_function("!document.querySelector('#run').disabled")
        self.assertIn("Operator failed", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("window.mapped"))

    def test_maximum_selection_is_not_sampled(self):
        self.install_workflow()
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 10000}, (_, index) =>
            ({OBJECTID: index + 1, longitude: index % 100, latitude: Math.floor(index / 100) % 50}));
          window.selected = window.snapshot.records.map(record => record.OBJECTID);
        }""")
        self.page.locator("#run").click()
        self.page.wait_for_function("window.mapped !== null")
        self.assertEqual(self.page.evaluate("window.mapped.points.length"), 10000)
        self.assertIn("10,000 selected incidents", self.page.locator("#status").inner_text())

    def test_arcgis_operator_hull_and_degenerate_cases(self):
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html")
        self.page.wait_for_function("!!window.$arcgis", timeout=30000)
        result = self.page.evaluate("""async () => {
          const {buildConvexHull} = await import('/convex-hull.js');
          const [Multipoint, convexHullOperator] = await window.$arcgis.import([
            '@arcgis/core/geometry/Multipoint.js', '@arcgis/core/geometry/operators/convexHullOperator.js']);
          const load = async () => ({Multipoint, convexHullOperator});
          const records = points => points.map(([longitude, latitude]) => ({longitude, latitude}));
          const hull = await buildConvexHull(records([[0,0],[1,0],[1,1],[0,1],[0.5,0.5]]), load);
          const large = await buildConvexHull(Array.from({length: 10000}, (_, index) =>
            ({longitude: index % 100, latitude: Math.floor(index / 100) % 50})), load);
          const errors = [];
          for (const points of [[[0,0],[1,0],[2,0]], [[0,0],[0,0],[0,0]]]) {
            try { await buildConvexHull(records(points), load); }
            catch (error) { errors.push(error.message); }
          }
          return {ring: hull.rings[0], largeRing: large.rings[0], errors};
        }""")
        self.assertEqual({tuple(point) for point in result["ring"]}, {(0, 0), (1, 0), (1, 1), (0, 1)})
        self.assertEqual(result["ring"][0], result["ring"][-1])
        self.assertEqual({tuple(point) for point in result["largeRing"]}, {(0, 0), (99, 0), (99, 49), (0, 49)})
        self.assertEqual(len(result["errors"]), 2)
        self.assertTrue(all("collinear" in error for error in result["errors"]))


if __name__ == "__main__":
    unittest.main()
