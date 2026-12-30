import collections
import datetime
import functools
import http.server
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
BOUNDS = ["2024-01-01T00:00:00Z", "2024-01-02T00:00:00Z",
          "2024-01-03T00:00:00Z", "2024-01-04T00:00:00Z"]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def independent_counts(records):
    boundaries = [datetime.datetime.fromisoformat(x.replace("Z", "+00:00")) for x in BOUNDS]
    totals = collections.Counter()
    groups = collections.defaultdict(collections.Counter)
    for record in records:
        value = record.get("incident_date")
        if value is None or not value.strip():
            period = "missing"
        else:
            try:
                date = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
                if date.tzinfo is None:
                    raise ValueError()
                period = ("before" if boundaries[0] <= date < boundaries[1] else
                          "after" if boundaries[2] <= date < boundaries[3] else "outside")
            except ValueError:
                period = "invalid"
        totals[period] += 1
        group = (record.get("district") or "").strip()
        groups[group][period] += 1
    return totals, groups


class GroupedBeforeAfterTests(unittest.TestCase):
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
        self.context = self.browser.new_context(service_workers="block")
        port = self.server.server_port
        self.context.route("**/*", lambda route: route.continue_()
                           if route.request.url.startswith(f"http://127.0.0.1:{port}/")
                           else route.abort())
        self.page = self.context.new_page()
        self.page.goto(f"http://127.0.0.1:{port}/tests/test_grouped_before_after.py")
        self.page.evaluate("""async bounds => {
          document.body.innerHTML = `<select id="field"><option value="district">District</option>
            <option value="location">Location</option><option value="crime_type">Crime type</option>
            <option value="offense">Offense</option></select>
            <input id="bs"><input id="be"><input id="as"><input id="ae">
            <button id="run">Run</button><p id="status"></p><div id="results"></div>`;
          ['bs','be','as','ae'].forEach((id, i) => document.getElementById(id).value = bounds[i]);
          window.snapshot = {status:'ready', revision:1, sourceLabel:'Fixture',
            mapping:{incidentDate:'event_date', district:'precinct', location:'address',
              crimeType:'type', offense:'description'}, records:[],
            filters:{startTime:'', endTime:'', browserTimeZone:'America/Chicago'},
            excludedMissingDate:3};
          const mod = await import('/grouped-before-after.js');
          window.compare = mod.compareGroupedBeforeAfter;
          window.workflow = mod.initializeGroupedBeforeAfter({
            getSnapshot: () => window.snapshot, fieldInput: document.querySelector('#field'),
            beforeStart: document.querySelector('#bs'), beforeEnd: document.querySelector('#be'),
            afterStart: document.querySelector('#as'), afterEnd: document.querySelector('#ae'),
            runButton: document.querySelector('#run'), status: document.querySelector('#status'),
            results: document.querySelector('#results')});
        }""", BOUNDS)

    def tearDown(self):
        self.context.close()

    def test_independent_counts_grouping_exclusions_and_report(self):
        records = [
            {"district": " A ", "incident_date": BOUNDS[0]},
            {"district": "A", "incident_date": "2024-01-01T23:59:59Z"},
            {"district": "A", "incident_date": BOUNDS[2]},
            {"district": "a", "incident_date": "2024-01-03T01:00:00+01:00"},
            {"district": "<img src=x onerror=alert(1)>", "incident_date": BOUNDS[2]},
            {"district": "outside only", "incident_date": BOUNDS[1]},
            {"district": "invalid only", "incident_date": "2024-02-30T00:00:00Z"},
            {"district": "missing only", "incident_date": None},
            {"district": None, "incident_date": BOUNDS[0]},
            {"district": " ", "incident_date": BOUNDS[2]},
            {"district": "", "incident_date": BOUNDS[3]},
            {"district": None, "incident_date": ""},
        ]
        totals, groups = independent_counts(records)
        self.page.evaluate("records => window.snapshot.records = records", records)
        result = self.page.evaluate("bounds => window.compare(window.snapshot, 'district', bounds)", BOUNDS)
        for key in ("before", "after", "outside", "missing", "invalid"):
            self.assertEqual(result["counts"][key], totals[key])
        self.assertEqual(result["ungrouped"]["total"], sum(groups[""].values()))
        for key in ("before", "after"):
            self.assertEqual(result["ungrouped"][key], groups[""][key])
            self.assertEqual(result["counts"][key], result["included"][key] +
                             result["other"][key] + result["ungrouped"][key])
        for group in result["groups"]:
            self.assertEqual(group["before"], groups[group["value"]]["before"])
            self.assertEqual(group["after"], groups[group["value"]]["after"])
            self.assertEqual(group["difference"], group["after"] - group["before"])
        self.page.locator("#run").click()
        text = self.page.locator("#results").inner_text()
        for expected in ("event_date", "precinct", "Fixture", BOUNDS[0], BOUNDS[3],
                         "missing or blank dates: 2", "invalid dates: 1",
                         "Location text is not a verified address", "Zero counts",
                         "Portal normalization", "not rates", "America/Chicago",
                         "otherwise matching records: 3"):
            self.assertIn(expected, text)
        self.assertEqual(self.page.locator("#results img").count(), 0)
        self.assertEqual(self.page.locator("#results tbody th").first.inner_text(), "A")
        self.assertEqual(self.page.locator("#results th[scope=col]").count(), 4)
        report = self.page.evaluate("window.workflow.getReport()")
        self.assertEqual(len(report["content"]["rows"]), len(groups) - 1)
        self.assertTrue(report["createdAt"].endswith("Z"))
        self.assertEqual(report["content"]["columns"],
                         ["Group", "Before", "After", "Difference (after minus before)"])
        self.assertIn("mapped group field: precinct", " ".join(report["content"]["notes"]))
        self.assertIn("Mapped date field: event_date", " ".join(report["content"]["notes"]))
        self.assertIn("86,400 seconds", " ".join(report["content"]["notes"]))
        self.assertIn("<img src=x onerror=alert(1)>", str(report["content"]["rows"]))

    def test_applied_overnight_filter_provenance(self):
        self.page.evaluate("""() => {
          window.snapshot.filters.startTime = '22:00';
          window.snapshot.filters.endTime = '02:00';
          window.snapshot.filters.weekday = 'monday';
        }""")
        self.page.locator("#run").click()
        text = self.page.locator("#results").inner_text()
        self.assertIn("22:00 to 02:00 (start inclusive, end exclusive; crosses midnight)", text)
        self.assertIn("weekday: monday (each incident's local calendar day)", text)
        self.assertIn("Browser time zone at filter application: America/Chicago", text)

    def test_empty_groups_and_empty_snapshot(self):
        for records in ([], [{"district": None, "incident_date": BOUNDS[0]},
                             {"district": "  ", "incident_date": BOUNDS[2]}]):
            self.page.evaluate("records => window.snapshot.records = records", records)
            self.page.locator("#run").click()
            self.assertEqual(self.page.locator("#results tbody tr").count(), 0)
            result = self.page.evaluate("bounds => window.compare(window.snapshot, 'district', bounds)", BOUNDS)
            self.assertEqual(result["ungrouped"]["total"], len(records))
            self.assertEqual(result["counts"]["total"], len(records))
            self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))

    def test_supported_mappings_and_text_content_are_safe(self):
        self.page.evaluate("""() => {
          window.snapshot.sourceLabel = '<img src=x>';
          window.snapshot.mapping.location = '<svg onload=alert(1)>';
          window.snapshot.records = [{location:'<b>address</b>', offense:'Offense',
            crime_type:'Type', district:'District', incident_date:'2024-01-01T00:00:00Z'}];
        }""")
        for field, value in (("district", "District"), ("crime_type", "Type"),
                             ("offense", "Offense"), ("location", "<b>address</b>")):
            self.page.locator("#field").select_option(field)
            self.page.locator("#run").click()
            self.assertEqual(self.page.locator("#results tbody th").inner_text(), value)
            self.assertEqual(self.page.locator("#results img, #results svg, #results b").count(), 0)
            self.assertEqual(self.page.evaluate("window.workflow.getReport().field"), field)
        self.assertIn("<svg onload=alert(1)>", self.page.locator("#results").inner_text())

    def test_limit_sort_ties_and_reconciliation(self):
        self.page.evaluate("""() => {
          window.snapshot.records = Array.from({length: 205}, (_, i) =>
            ({district: 'group-' + String(i).padStart(3,'0'), incident_date:
              i % 2 ? '2024-01-03T00:00:00Z' : '2024-01-01T00:00:00Z'}));
          window.snapshot.records.push({district:null, incident_date:'2024-01-03T00:00:00Z'});
        }""")
        self.page.locator("#run").click()
        self.assertEqual(self.page.locator("#results tbody tr").count(), 200)
        self.assertIn("205 distinct nonblank groups; showing 200",
                      self.page.locator("#results").inner_text())
        self.assertIn("A tie spans the display cutoff", self.page.locator("#results").inner_text())
        rows = self.page.evaluate("window.workflow.getReport().content.rows")
        self.assertEqual([row[0] for row in rows], [f"group-{i:03}" for i in range(200)])
        self.assertEqual(sum(int(row[1]) for row in rows), 100)
        self.assertEqual(sum(int(row[2]) for row in rows), 100)
        text = self.page.locator("#results").inner_text()
        self.assertIn("other, undisplayed groups include 3 before and 2 after", text)
        self.assertIn("including 0 before and 1 after", text)

    def test_limit_with_ten_thousand_distinct_groups(self):
        result = self.page.evaluate("""bounds => {
          window.snapshot.records = Array.from({length: 10000}, (_, i) =>
            ({district: `group-${String(i).padStart(5, '0')}`,
              incident_date: '2024-01-01T00:00:00Z'}));
          const result = window.compare(window.snapshot, 'district', bounds);
          return {groups: result.groups.length, before: result.counts.before,
            shown: result.included.before, other: result.other.before,
            tie: result.tieAtCutoff};
        }""", BOUNDS)
        self.assertEqual(result, {"groups": 10000, "before": 10000,
                                  "shown": 200, "other": 9800, "tie": True})

    def test_period_validation_and_adjacent_periods(self):
        cases = [
            ("2024-01-01T00:00:00Z", BOUNDS[1], BOUNDS[1], "2024-01-03T00:00:00Z", None),
            (BOUNDS[0], BOUNDS[1], "2024-01-01T12:00:00Z", BOUNDS[3], "positive duration"),
            (BOUNDS[0], BOUNDS[1], BOUNDS[2], "2024-01-05T00:00:00Z", "equal duration"),
            ("2024-02-30T00:00:00Z", BOUNDS[1], BOUNDS[2], BOUNDS[3], "valid UTC"),
            ("2024-01-01T00:00:00+00:00", BOUNDS[1], BOUNDS[2], BOUNDS[3], "valid UTC"),
            (BOUNDS[0], BOUNDS[0], BOUNDS[2], BOUNDS[3], "positive duration"),
        ]
        for *values, error in cases:
            self.page.evaluate("""values => ['bs','be','as','ae'].forEach(
              (id, i) => document.getElementById(id).value = values[i])""", values)
            self.page.locator("#run").click()
            if error:
                self.assertIn(error, self.page.locator("#status").inner_text())
                self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
            else:
                self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))

    def test_validation_mapping_nontext_incomplete_and_limit(self):
        cases = [
            ("window.snapshot.mapping.district = null", "no mapped field"),
            ("window.snapshot.mapping.district = 'd'; window.snapshot.mapping.incidentDate = null", "no mapped field"),
            ("window.snapshot.mapping.incidentDate = 'date'; window.snapshot.records = [{district:7}]", "non-text"),
            ("window.snapshot.records = []; window.snapshot.incomplete = true", "No complete applied"),
            ("window.snapshot.incomplete = false; window.snapshot.status = 'loading'", "No complete applied"),
            ("window.snapshot.status = 'ready'; window.snapshot.records = Array(10001).fill({})", "at most 10,000"),
        ]
        for mutation, error in cases:
            self.page.evaluate(mutation)
            self.page.locator("#run").click()
            self.assertIn(error, self.page.locator("#status").inner_text())
            self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.evaluate("window.snapshot.records = Array(10000).fill({district:'A', incident_date:null})")
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))
        message = self.page.evaluate("""bounds => {
          try { window.compare(window.snapshot, '__proto__', bounds); } catch (e) { return e.message; }
        }""", BOUNDS)
        self.assertIn("supported frequency field", message)

    def test_edit_and_snapshot_invalidation_including_exact_values(self):
        for field in ("bs", "be", "as", "ae"):
            self.page.locator("#run").click()
            self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))
            self.page.evaluate("id => document.getElementById(id).value += ' '", field)
            self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#be").fill(BOUNDS[1] + " ")
        self.assertEqual(self.page.locator("#results").inner_text(), "")
        self.assertIn("changed", self.page.locator("#status").inner_text())
        self.page.locator("#run").click()
        self.page.evaluate("document.querySelector('#field').value = 'location'")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#run").click()
        self.page.evaluate("window.snapshot.revision++")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#run").click()
        self.page.evaluate("document.dispatchEvent(new CustomEvent('working-set-changed'))")
        self.assertEqual(self.page.locator("#results").inner_text(), "")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.page.locator("#run").click()
        self.page.locator("#field").select_option("district")
        self.assertIsNone(self.page.evaluate("window.workflow.getReport()"))
        self.assertEqual(self.page.locator("#results").inner_text(), "")


if __name__ == "__main__":
    unittest.main()
