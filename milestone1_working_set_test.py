import os
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class Milestone1WorkingSetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.chdir(ROOT)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_required_milestone_foundation_markers_exist(self):
        app = (ROOT / "app.js").read_text(encoding="utf-8")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("arcgis-feature-table", html)
        self.assertIn("field-mapping-list", html)
        self.assertIn("sublayer-index", html)
        self.assertIn("queryObjectIds", app)
        self.assertIn("outSpatialReference", app)
        self.assertIn("crimeAnalysisDataFoundation", app)
        self.assertIn("excludedMissingDate", app)
        self.assertNotIn("Portal layer filtering must be submitted", app)

    def test_synthetic_working_set_filter_and_empty_result_in_browser(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Python Playwright is not installed")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html",
                      wait_until="domcontentloaded")
            page.wait_for_function(
                "window.crimeAnalysisDataFoundation && "
                "document.getElementById('incident-count').textContent !== '0'",
                timeout=30000,
            )
            initial = page.evaluate("window.crimeAnalysisDataFoundation.getSnapshot()")
            self.assertEqual(initial["source"], "synthetic")
            self.assertGreater(len(initial["records"]), 0)

            page.evaluate("""
                () => {
                    document.getElementById('start-date').value = '2000-01-01';
                    document.getElementById('end-date').value = '2000-12-31';
                    document.getElementById('crime-filter').value = 'all';
                    document.getElementById('text-filter').value = '';
                    document.getElementById('apply-filter').click();
                }
            """)
            page.wait_for_function(
                "document.getElementById('incident-count').textContent === '0'",
                timeout=10000,
            )
            empty = page.evaluate("window.crimeAnalysisDataFoundation.getSnapshot()")
            self.assertEqual(empty["records"], [])
            self.assertEqual(document_count(page, "#crime-chart"), 0)
            browser.close()


def document_count(page, selector):
    return page.locator(selector).locator("*").count()


if __name__ == "__main__":
    unittest.main(verbosity=2)
