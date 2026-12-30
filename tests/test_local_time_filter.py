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


class LocalTimeFilterTests(unittest.TestCase):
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
        self.page = self.browser.new_page(timezone_id="America/Chicago")
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/tests/test_local_time_filter.py")
        self.page.evaluate("""async () => {
          const module = await import('/local-time-filter.js');
          window.range = module.localTimeRange;
          window.matches = module.matchesLocalTime;
        }""")

    def tearDown(self):
        self.page.close()

    def test_half_open_and_overnight_ranges(self):
        result = self.page.evaluate("""() => {
          const times = ['2024-01-15T13:59:59Z', '2024-01-15T14:00:00Z',
            '2024-01-15T15:59:59Z', '2024-01-15T16:00:00Z',
            '2024-01-16T03:59:59Z', '2024-01-16T04:00:00Z',
            '2024-01-16T07:59:59Z', '2024-01-16T08:00:00Z'];
          return {
            day: times.map(time => matches(Date.parse(time), range('08:00', '10:00'))),
            overnight: times.map(time => matches(Date.parse(time), range('22:00', '02:00'))),
            all: range('', ''), unboundedInvalid: matches(NaN, range('', ''))
          };
        }""")
        self.assertEqual(result["day"], [False, True, True, False, False, False, False, False])
        self.assertEqual(result["overnight"], [False, False, False, False, False, True, True, False])
        self.assertIsNone(result["all"])
        self.assertTrue(result["unboundedInvalid"])

    def test_dst_spring_gap_and_repeated_autumn_hour(self):
        result = self.page.evaluate("""() => ({
          spring: ['2024-03-10T07:59:59Z', '2024-03-10T08:00:00Z']
            .map(time => matches(Date.parse(time), range('01:30', '03:30'))),
          fall: ['2024-11-03T06:30:00Z', '2024-11-03T07:30:00Z']
            .map(time => matches(Date.parse(time), range('01:00', '02:00')))
        })""")
        self.assertEqual(result["spring"], [True, True])
        self.assertEqual(result["fall"], [True, True])

    def test_partial_invalid_and_equal_boundaries_are_rejected(self):
        result = self.page.evaluate("""() => {
          const cases = [['', '09:00'], ['09:00', ''], ['9:00', '10:00'],
            ['24:00', '10:00'], ['12:60', '13:00'], ['08:00', '08:00'],
            [' 08:00', '10:00'], [null, '10:00']];
          return cases.map(([start, end]) => {
            try { range(start, end); return false; } catch (error) { return !!error.message; }
          });
        }""")
        self.assertEqual(result, [True] * 8)
        invalid = self.page.evaluate("""() => [null, '2024-01-01', NaN, Infinity].map(value => {
          try { matches(value, range('08:00', '10:00')); return false; }
          catch (error) { return !!error.message; }
        })""")
        self.assertEqual(invalid, [True] * 4)
        invalid_ranges = self.page.evaluate("""() => [undefined, {}, {startMinute:0, endMinute:0},
          {startMinute:-1, endMinute:60}, {startMinute:0, endMinute:1440}].map(value => {
          try { matches(0, value); return false; } catch (error) { return !!error.message; }
        })""")
        self.assertEqual(invalid_ranges, [True] * 5)


if __name__ == "__main__":
    unittest.main()
