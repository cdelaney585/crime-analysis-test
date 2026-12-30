import base64
import json
import pathlib
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def module_url(source):
    return "data:text/javascript;base64," + base64.b64encode(source.encode("utf-8")).decode("ascii")


class LocalDataSummaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporal = module_url((ROOT / "temporal-profile.js").read_text(encoding="utf-8"))
        report = module_url((ROOT / "analysis-report.js").read_text(encoding="utf-8"))
        source = (ROOT / "local-data-summary.js").read_text(encoding="utf-8")
        source = source.replace('"./temporal-profile.js"', json.dumps(temporal))
        source = source.replace('"./analysis-report.js"', json.dumps(report))
        cls.url = module_url(source)
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True, executable_path=str(CHROME) if CHROME.is_file() else None
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.context.route("**/*", lambda route: route.abort())
        self.page = self.context.new_page()
        self.page.evaluate("""async url => {
          window.api = await import(url);
          document.body.innerHTML = '<button id="run">Run</button><p id="status"></p><div id="results"></div>';
          window.snapshot = {status:'ready', incomplete:false, revision:1, sourceLabel:'Fixture',
            records:[], mapping:{}, uncertainties:{}, excludedMissingDate:0};
          window.workflow = api.initializeLocalDataSummary({
            getSnapshot:() => window.snapshot, runButton:document.querySelector('#run'),
            status:document.querySelector('#status'), results:document.querySelector('#results')
          });
        }""", self.url)

    def tearDown(self):
        self.context.close()

    def test_counts_types_distinct_dates_and_unmapped(self):
        result = self.page.evaluate("""() => {
          snapshot.mapping = {incidentDate:'DATE', crimeType:'TYPE', victimCount:'VICTIMS'};
          snapshot.uncertainties = {crimeType:'Ambiguous: review'};
          snapshot.records = [
            {incident_date:'2024-01-01T00:00:00Z', crime_type:' A ', victim_count:0},
            {incident_date:'2023-12-31T19:00:00-05:00', crime_type:'A', victim_count:1000000000},
            {incident_date:'2024-01-01T00:00:00.000999Z', crime_type:'a', victim_count:0},
            {incident_date:'2024-02-30T00:00:00Z', crime_type:'  ', victim_count:' '},
            {incident_date:' ', crime_type:null, victim_count:null},
            {incident_date:20240101, crime_type:42, victim_count:'0'},
            {incident_date:null, crime_type:{}, victim_count:-1},
            {incident_date:' 2024-01-01T00:00:00Z ', crime_type:'B', victim_count:1000000001},
            {incident_date:'2024-01-01', victim_count:1.5},
            {incident_date:undefined, crime_type:undefined, victim_count:NaN}
          ];
          return api.summarizeLocalFields(snapshot);
        }""")
        fields = {field["field"]: field for field in result["fields"]}
        self.assertEqual(result["total"], 10)
        for field, counts in {
            "incident_date": (3, 3, 4, 1, 30),
            "crime_type": (4, 4, 2, 3, 40),
            "victim_count": (3, 2, 5, 2, 30),
        }.items():
            row = fields[field]
            self.assertEqual(tuple(row[k] for k in ("valid", "missing", "invalid", "unique", "validPercent")), counts)
            self.assertEqual(row["valid"] + row["missing"] + row["invalid"], result["total"])
        self.assertEqual(fields["crime_type"]["uncertainty"], "Ambiguous: review")
        self.assertFalse(fields["weapon"]["mapped"])
        self.assertIsNone(fields["weapon"]["valid"])
        self.assertNotIn("2024-01-01T", json.dumps(result))
        self.assertNotIn("incident_id", json.dumps(result))
        self.page.locator("#run").click()
        self.assertIn("Not mapped", self.page.locator("#results table").inner_text())
        self.assertIn("Ambiguous: review", self.page.locator("#results table").inner_text())
        self.assertIn("TYPE", self.page.locator("#results table").inner_text())

    def test_empty_snapshot_and_report_capture(self):
        self.page.evaluate("snapshot.mapping = {crimeType:'TYPE'}")
        self.page.locator("#run").click()
        report = self.page.evaluate("workflow.getReport()")
        self.assertEqual(report["field"], "fields")
        self.assertEqual(report["sourceLabel"], "Fixture")
        self.assertTrue(report["createdAt"].endswith("Z"))
        self.assertEqual(len(report["content"]["rows"]), 9)
        self.assertEqual(report["content"]["rows"][1][3:], ["0", "0", "0", "0", "Unavailable"])
        notes = " ".join(report["content"]["notes"])
        for phrase in ("invalid dates into blanks", "Source coverage is not verified",
                       "not case IDs, rates, or causal conclusions", "50,000", "4,000,000"):
            self.assertIn(phrase, notes)
        self.assertEqual(self.page.locator("#results caption").count(), 1)
        self.assertEqual(self.page.locator("#results th[scope=col]").count(), 8)
        self.assertEqual(self.page.locator("#results th[scope=row]").count(), 9)

    def test_snapshot_bounds_and_invalid_records(self):
        cases = [
            ("snapshot.incomplete = true", "complete ready"),
            ("snapshot.incomplete = undefined", "complete ready"),
            ("snapshot.status = 'loading'", "complete ready"),
            ("snapshot.revision = -1", "complete ready"),
            ("snapshot.records = null", "complete ready"),
            ("snapshot.records = Array(10001).fill({})", "10,000"),
            ("snapshot.records = [[]]", "record is invalid"),
            ("snapshot.records = [null]", "record is invalid"),
        ]
        for mutation, message in cases:
            with self.subTest(mutation=mutation):
                self.page.evaluate("""() => {
                  snapshot = {status:'ready', incomplete:false, revision:1, records:[], mapping:{}};
                }""")
                self.page.evaluate(mutation)
                self.page.locator("#run").click()
                self.assertIn(message, self.page.locator("#status").inner_text())
                self.assertEqual(self.page.locator("#results table").count(), 0)
                self.assertIsNone(self.page.evaluate("workflow.getReport()"))
        self.page.evaluate("snapshot.records = Array(10000).fill({})")
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("workflow.getReport()"))

    def test_inclusive_string_limits_utf16_and_visible_failure(self):
        self.page.evaluate("""() => {
          snapshot.mapping = {mo:'MO'};
          snapshot.records = Array.from({length:80}, () => ({mo:'x'.repeat(50000)}));
        }""")
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("workflow.getReport()"))
        self.assertIn("4,000,000", self.page.locator("#results").inner_text())
        self.page.evaluate("snapshot.records.push({mo:'x'})")
        self.page.locator("#run").click()
        self.assertIn("4,000,000", self.page.locator("#status").inner_text())
        self.assertEqual(self.page.locator("#results").inner_text(), "")
        self.assertIsNone(self.page.evaluate("workflow.getReport()"))
        self.page.evaluate("snapshot.records = [{mo:'😀'.repeat(25000)}]")
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("workflow.getReport()"))
        self.page.evaluate("snapshot.records[0].mo += 'x'")
        self.page.locator("#run").click()
        self.assertIn("50,000", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("workflow.getReport()"))
        self.page.evaluate("""() => {
          snapshot.mapping = {incidentDate:'DATE', victimCount:'COUNT'};
          snapshot.records = [{incident_date:' '.repeat(50001), victim_count:'0'}];
        }""")
        self.page.locator("#run").click()
        self.assertIn("50,000", self.page.locator("#status").inner_text())
        self.page.evaluate("""() => {
          snapshot.mapping = {mo:'MO', offense:'OFFENSE'};
          snapshot.records = Array.from({length:40}, () =>
            ({mo:'x'.repeat(50000), offense:'y'.repeat(50000), weapon:'z'.repeat(50001)}));
        }""")
        self.page.locator("#run").click()
        self.assertIsNotNone(self.page.evaluate("workflow.getReport()"))
        self.page.evaluate("snapshot.records.push({offense:' '})")
        self.page.locator("#run").click()
        self.assertIn("4,000,000", self.page.locator("#status").inner_text())
        self.assertIsNone(self.page.evaluate("workflow.getReport()"))

    def test_safe_dom_and_invalidation(self):
        self.page.evaluate("""() => {
          snapshot.sourceLabel = '<img src=x onerror=alert(1)>';
          snapshot.mapping = {crimeType:'<svg onload=alert(2)>'};
          snapshot.uncertainties = {crimeType:'<script>alert(3)</script>'};
          snapshot.records = [{crime_type:'<b>private raw value</b>', incident_id:'PORTAL-1'}];
        }""")
        self.page.locator("#run").click()
        self.assertEqual(self.page.locator("#results img, #results svg, #results script, #results b").count(), 0)
        self.assertIn("<svg onload=alert(2)>", self.page.locator("#results").inner_text())
        self.assertNotIn("private raw value", self.page.locator("#results").inner_text())
        self.assertNotIn("PORTAL-1", json.dumps(self.page.evaluate("workflow.getReport()")))
        self.page.evaluate("snapshot.revision++")
        self.assertIsNone(self.page.evaluate("workflow.getReport()"))
        self.page.locator("#run").click()
        self.page.evaluate("snapshot.incomplete = true")
        self.assertIsNone(self.page.evaluate("workflow.getReport()"))
        self.page.evaluate("document.dispatchEvent(new CustomEvent('working-set-changed'))")
        self.assertEqual(self.page.locator("#results").inner_text(), "")
        self.assertIsNone(self.page.evaluate("workflow.getReport()"))


if __name__ == "__main__":
    unittest.main()
