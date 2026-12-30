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


class ReportTimezoneTests(unittest.TestCase):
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

    def test_report_records_timezone_when_filters_were_applied(self):
        page = self.browser.new_page()
        try:
            session = page.context.new_cdp_session(page)
            session.send("Emulation.setTimezoneOverride", {"timezoneId": "America/Chicago"})
            page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html",
                      wait_until="domcontentloaded")
            page.wait_for_function(
                "window.crimeAnalysisDataFoundation?.getSnapshot().status === 'ready'",
                timeout=30000)
            page.evaluate("""() => {
              window.reportHtml = '';
              window.open = () => ({document: {
                write: value => { window.reportHtml = value; }, close() {}
              }});
            }""")
            self.assertEqual(page.evaluate(
                "crimeAnalysisDataFoundation.getSnapshot().filters.browserTimeZone"),
                "America/Chicago")
            session.send("Emulation.setTimezoneOverride", {"timezoneId": "America/New_York"})
            old = page.evaluate("""() => {
              document.getElementById('export-pdf').click();
              return window.reportHtml;
            }""")
            self.assertIn("<strong>Browser time zone at filter application:</strong> America/Chicago", old)
            selected = page.evaluate("""() => {
              const record = crimeAnalysisDataFoundation.getSnapshot().records[0];
              document.getElementById('working-feature-table').highlightIds.add(record.OBJECTID);
              document.getElementById('report-type').value = 'incidents';
              document.getElementById('export-pdf').click();
              return window.reportHtml;
            }""")
            self.assertIn("<strong>Browser time zone at filter application:</strong> America/Chicago", selected)
            result = page.evaluate("""() => {
              document.getElementById('apply-filter').click();
              document.getElementById('report-type').value = 'patterns';
              document.getElementById('export-pdf').click();
              return {zone: crimeAnalysisDataFoundation.getSnapshot().filters.browserTimeZone,
                      report: window.reportHtml};
            }""")
            self.assertEqual(result["zone"], "America/New_York")
            self.assertIn("<strong>Browser time zone at filter application:</strong> America/New_York",
                          result["report"])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
