import os
import json
import re
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from notebooks.aoristic_profile import aoristic_profile
from notebooks.concentration_80_20 import concentration_80_20
from notebooks.descriptive_statistics import descriptive_statistics
from notebooks.narrative_search import narrative_search
from notebooks.near_repeat import near_repeat_analysis

ROOT = Path(__file__).resolve().parent


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class FoundationRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.chdir(ROOT)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.page = self.browser.new_page(timezone_id="America/Chicago")
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace(
            "initializeApp().catch((error) => {",
            """window.testFoundation = {
              autoMapFields, normalizePortalFeature, retrieveCompleteFeatures, createSyntheticFeatureLayer,
              updateChartsAndPatterns, renderTemporalReport,
              loadPortalItem, applyMappingAndRefresh, applyCurrentDatasetFilters, selectMapFeatures, publishSyntheticLayer,
              setLayer: (layer) => { FeatureLayer = layer; },
              setSyntheticRecords: (records) => { syntheticRecords = records; },
              signIn: () => { signedInCredential = { userId: 'test', token: 'test-token' }; },
              mapping: () => mappingState,
              activeLayer: () => syntheticLayer,
              mockMap: (map) => { mapElement = map || document.getElementById('main-map'); },
              stubIdentity: () => { identityManager = { destroyCredentials() {} }; },
              signOut: portalSignOut
            };
            initializeApp().catch((error) => {""",
        )
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/index.html")
        self.page.wait_for_function("window.crimeAnalysisDataFoundation", timeout=30000)

    def tearDown(self):
        self.page.close()

    def install_service(self, options="{}"):
        self.page.evaluate("""(options) => {
          window.events = 0;
          document.addEventListener('working-set-changed', () => window.events++);
          const date = Date.now();
          window.fixture = [1,2,3,4,5].map(i => ({
            attributes: { OID: i, case_number: 'DUPLICATE', incident_date: date,
              crime_type: i % 2 ? '__proto__' : 'OTHER', district: null },
            geometry: { x: -87 + i * .001, y: 41, spatialReference: { wkid: 4326 } }
          }));
          window.calls = [];
          class Service {
            constructor() {
              this.title = 'Mock source'; this.geometryType = 'point';
              this.objectIdField = 'OID'; this.maxRecordCount = 2;
              this.capabilities = { query: { supported: true, maxRecordCount: 2 } };
              this.fields = [
                {name:'OID',type:'oid'}, {name:'case_number',type:'string'},
                {name: options.noDate ? 'mystery' : 'incident_date',type:'date'},
                {name:'crime_type',type:'string'}, {name:'district',type:'string'}
              ];
            }
            async load() {}
            async queryObjectIds() { return [5,4,3,2,1]; }
            async queryFeatureCount() { return 5; }
            async queryFeatures(q) {
              window.calls.push(q);
              if (options.delay) await new Promise(resolve => setTimeout(resolve, options.delay));
              let features = window.fixture.filter(f => q.objectIds.includes(f.attributes.OID));
              if (options.duplicate && q.objectIds.length === 2) features = [features[0], features[0]];
              if (options.missing && q.objectIds.includes(1)) features = features.filter(f => f.attributes.OID !== 1);
              if (options.truncated && q.objectIds.length > 1) features = features.slice(0, 1);
              if (options.projected) features = features.map(f => ({...f, geometry: {...f.geometry, spatialReference: {wkid:3857}}}));
              if (options.invalidCoordinates) features = features.map(f => ({...f, geometry: {...f.geometry, x:999}}));
              return {features, exceededTransferLimit: true};
            }
          }
          window.mockServiceClass = Service;
          window.testFoundation.setLayer(Service);
          window.testFoundation.signIn();
          document.getElementById('item-id').value = 'mock';
        }""", __import__("json").loads(options))

    def install_service_with_client_layer(self):
        self.install_service()
        self.page.evaluate("""async () => {
          const FeatureLayer = await window.$arcgis.import('@arcgis/core/layers/FeatureLayer.js');
          window.testFoundation.setLayer(class {
            constructor(options) {
              return options.source ? new FeatureLayer(options) : new window.mockServiceClass(options);
            }
          });
        }""")

    def test_paged_portal_filters_ids_geometry_choices_and_snapshot(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          const a = document.getElementById('start-date');
          const b = document.getElementById('end-date');
          a.value = '2000-01-01'; b.value = '2100-01-01';
          document.getElementById('text-filter').value = 'other';
          await window.testFoundation.loadPortalItem();
          const first = window.crimeAnalysisDataFoundation.getSnapshot();
          const choices = [...document.querySelectorAll('#crime-filter calcite-option')].map(x => x.value);
          document.getElementById('text-filter').value = '__proto__';
          const beforeApply = window.crimeAnalysisDataFoundation.getSnapshot();
          window.testFoundation.applyCurrentDatasetFilters();
          const afterApply = window.crimeAnalysisDataFoundation.getSnapshot();
          return {first, choices, beforeApply, afterApply, calls, events,
            count: document.getElementById('incident-count').textContent,
            pattern: document.getElementById('pattern-list').textContent};
        }""")
        self.assertEqual(len(result["first"]["records"]), 2)
        self.assertTrue(all(r["victim_count"] is None and r["suspect_count"] is None
                            for r in result["first"]["records"]))
        self.assertEqual(result["first"]["records"], result["beforeApply"]["records"])
        self.assertEqual(len(result["afterApply"]["records"]), 3)
        self.assertEqual(result["count"], "3")
        self.assertEqual([r["OBJECTID"] for r in result["afterApply"]["records"]], [1, 3, 5])
        self.assertEqual([r["source_object_id"] for r in result["afterApply"]["records"]], [1, 3, 5])
        self.assertEqual(result["afterApply"]["itemId"], "mock")
        self.assertEqual(result["afterApply"]["sublayerId"], 0)
        self.assertEqual([r["incident_id"] for r in result["afterApply"]["records"]], ["DUPLICATE"] * 3)
        self.assertIn("__proto__", result["choices"])
        self.assertIn("OTHER", result["choices"])
        self.assertNotIn("undefined", result["pattern"])
        self.assertNotIn("NaN", result["pattern"])
        self.assertTrue(all(c["outSpatialReference"]["wkid"] == 4326 for c in result["calls"]))
        self.assertGreaterEqual(len(result["calls"]), 3)
        self.assertGreaterEqual(result["events"], 3)

    def test_short_batches_are_split_and_retried(self):
        self.install_service('{"truncated":true}')
        result = self.page.evaluate("""async () => {
          await testFoundation.loadPortalItem();
          return {snapshot: crimeAnalysisDataFoundation.getSnapshot(), calls: calls.length};
        }""")
        self.assertEqual(result["snapshot"]["status"], "ready")
        self.assertGreater(result["calls"], 3)

    def test_open_date_boundaries_and_missing_date_accounting(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          fixture[0].attributes.incident_date = null;
          fixture[2].attributes.incident_date = 'not-a-date';
          for (const index of [1, 3, 4]) {
            fixture[index].attributes.incident_date = new Date('2026-03-15T12:00:00').getTime();
          }
          const start = document.getElementById('start-date');
          const end = document.getElementById('end-date');
          start.value = ''; end.value = '';
          await testFoundation.loadPortalItem();
          const all = crimeAnalysisDataFoundation.getSnapshot();
          const chartTotal = [...document.querySelectorAll('#time-chart .bar-row strong')]
            .reduce((sum, item) => sum + Number(item.textContent), 0);
          start.value = '2026-01-01';
          testFoundation.applyCurrentDatasetFilters();
          const bounded = crimeAnalysisDataFoundation.getSnapshot();
          const tableStatus = document.getElementById('feature-table-status').textContent;
          let report = '';
          const open = window.open;
          window.open = () => ({document: {write: value => {report = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          window.open = open;
          document.getElementById('crime-filter').value = 'OTHER';
          testFoundation.applyCurrentDatasetFilters();
          const boundedCrime = crimeAnalysisDataFoundation.getSnapshot();
          start.value = ''; end.value = '2025-12-31';
          document.getElementById('crime-filter').value = 'all';
          testFoundation.applyCurrentDatasetFilters();
          const endOnly = crimeAnalysisDataFoundation.getSnapshot();
          start.value = '2027-01-01';
          testFoundation.applyCurrentDatasetFilters();
          const invalidRange = crimeAnalysisDataFoundation.getSnapshot();
          start.value = ''; end.value = '';
          testFoundation.applyCurrentDatasetFilters();
          const recovered = crimeAnalysisDataFoundation.getSnapshot();
          return {all, chartTotal, bounded, tableStatus, report, boundedCrime, endOnly, invalidRange, recovered};
        }""")
        self.assertEqual(len(result["all"]["records"]), 5)
        self.assertEqual(result["all"]["excludedMissingDate"], 0)
        self.assertEqual(result["chartTotal"], 3)
        self.assertEqual(len(result["bounded"]["records"]), 3)
        self.assertEqual(result["bounded"]["excludedMissingDate"], 2)
        self.assertIn("2 records matching the other filters were excluded", result["tableStatus"])
        self.assertIn("<strong>Excluded for missing or invalid dates:</strong> 2", result["report"])
        self.assertEqual(len(result["boundedCrime"]["records"]), 2)
        self.assertEqual(result["boundedCrime"]["excludedMissingDate"], 0)
        self.assertEqual(result["endOnly"]["records"], [])
        self.assertEqual(result["endOnly"]["excludedMissingDate"], 2)
        self.assertEqual(result["invalidRange"]["status"], "error")
        self.assertEqual(result["invalidRange"]["excludedMissingDate"], 0)
        self.assertEqual(len(result["recovered"]["records"]), 5)

    def test_local_date_boundaries_include_the_complete_day(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          const dates = ['2024-01-15T05:59:59.999Z', '2024-01-15T06:00:00.000Z',
            '2024-01-16T05:59:59.999Z', '2024-01-16T06:00:00.000Z',
            '2024-01-17T06:00:00.000Z'];
          fixture.forEach((f, index) => f.attributes.incident_date = Date.parse(dates[index]));
          document.getElementById('start-date').value = '2024-01-15';
          document.getElementById('end-date').value = '2024-01-15';
          await testFoundation.loadPortalItem();
          return crimeAnalysisDataFoundation.getSnapshot();
        }""")
        self.assertEqual(result["status"], "ready")
        self.assertEqual([r["OBJECTID"] for r in result["records"]], [2, 3])

    def test_new_app_script_tolerates_cached_markup_without_grouped_comparison(self):
        source = (ROOT / "index.html").read_text(encoding="utf-8")
        source, replacements = re.subn(
            r'\s*<calcite-block heading="Before/after counts by group \(local\)" collapsible>.*?</calcite-block>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-block heading="Applied field summary \(local\)" collapsible>.*?</calcite-block>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-block heading="Location text for partial profile" collapsible>.*?</calcite-block>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-block heading="Local regular expression M.O. search" collapsible>.*?</calcite-block>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-block heading="Synthetic projected square-grid counts" collapsible>.*?</calcite-block>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-block heading="Synthetic space-time candidate groups" collapsible>.*?</calcite-block>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-option id="report-location-option"[^>]*></calcite-option>',
            "", source, count=1)
        self.assertEqual(replacements, 1)
        source, replacements = re.subn(
            r'\s*<calcite-label>Exclude literal terms \(optional; one per line\).*?</calcite-label>',
            "", source, count=1, flags=re.DOTALL)
        self.assertEqual(replacements, 1)
        source = source.replace(
            '<calcite-button id="local-lexicon-run" kind="neutral" width="full" disabled>',
            '<calcite-button id="local-lexicon-run" kind="neutral" width="full">')
        source = source.replace(
            '<calcite-block heading="Local literal M.O. search" collapsible>',
            '<calcite-block heading="Local literal M.O. search">')
        self.page.route("**/index.html", lambda route: route.fulfill(
            status=200, content_type="text/html", body=source))
        self.page.reload()
        self.page.wait_for_function(
            "window.crimeAnalysisDataFoundation?.getSnapshot().status === 'ready'", timeout=30000)
        result = self.page.evaluate("""() => ({
          groupControl: !!document.getElementById('grouped-before-after-field'),
          summaryControl: !!document.getElementById('local-data-summary-run'),
          profileControl: !!document.getElementById('report-location-option'),
          regexControl: !!document.getElementById('local-regex-run'),
          gridControl: !!document.getElementById('synthetic-grid-run'),
          seriesControl: !!document.getElementById('synthetic-series-run'),
          excludeControl: !!document.getElementById('local-lexicon-exclude'),
          searchEnabled: !document.getElementById('local-lexicon-run').disabled,
          count: Number(document.getElementById('incident-count').textContent),
          records: crimeAnalysisDataFoundation.getSnapshot().records.length
        })""")
        self.assertFalse(result["groupControl"])
        self.assertFalse(result["summaryControl"])
        self.assertFalse(result["profileControl"])
        self.assertFalse(result["regexControl"])
        self.assertFalse(result["gridControl"])
        self.assertFalse(result["seriesControl"])
        self.assertFalse(result["excludeControl"])
        self.assertTrue(result["searchEnabled"])
        self.assertGreater(result["records"], 0)
        self.assertEqual(result["count"], result["records"])

    def test_new_controls_start_disabled_without_app_initialization(self):
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=""))
        self.page.reload()
        self.assertTrue(self.page.evaluate("""() =>
          document.getElementById('grouped-before-after-run').hasAttribute('disabled') &&
          document.getElementById('local-data-summary-run').hasAttribute('disabled') &&
          document.getElementById('report-location-option').hasAttribute('disabled') &&
          document.getElementById('local-regex-run').hasAttribute('disabled') &&
          document.getElementById('local-regex-cancel').hasAttribute('disabled') &&
          document.getElementById('synthetic-grid-run').hasAttribute('disabled') &&
          document.getElementById('synthetic-series-run').hasAttribute('disabled') &&
          document.getElementById('local-lexicon-run').hasAttribute('disabled')"""))

    def test_new_app_restores_search_disclosures_in_cached_markup(self):
        source = (ROOT / "index.html").read_text(encoding="utf-8")
        for heading in ("Local literal M.O. search", "Local regular expression M.O. search"):
            old = f'<calcite-block heading="{heading}" collapsible>'
            self.assertIn(old, source)
            source = source.replace(old, f'<calcite-block heading="{heading}">')
        self.page.route("**/index.html", lambda route: route.fulfill(
            status=200, content_type="text/html", body=source))
        self.page.reload()
        self.page.wait_for_function(
            "window.crimeAnalysisDataFoundation?.getSnapshot().status === 'ready'", timeout=30000)
        self.page.locator("#narrative-action").click()
        for heading in ("Local literal M.O. search", "Local regular expression M.O. search"):
            with self.subTest(heading=heading):
                button = self.page.get_by_role("button", name=heading, exact=True)
                button.focus()
                self.page.keyboard.press("Enter")
                block = self.page.locator(f'calcite-block[heading="{heading}"]')
                self.assertTrue(block.evaluate("(element) => element.expanded"))
                self.page.keyboard.press("Enter")

    def test_local_field_summary_uses_portal_mapping_and_clears_on_filter(self):
        self.install_service_with_client_layer()
        result = self.page.evaluate("""async () => {
          fixture[0].attributes.crime_type = null;
          fixture[1].attributes.crime_type = 7;
          await testFoundation.loadPortalItem();
          document.getElementById('local-data-summary-run').click();
          const text = document.getElementById('local-data-summary-results').textContent;
          const rows = [...document.querySelectorAll('#local-data-summary-results tbody tr')]
            .map(row => [...row.cells].map(cell => cell.textContent));
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById('text-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
          document.getElementById('export-pdf').click();
          return {text, rows, report, filteredReport:html,
            cleared:document.getElementById('local-data-summary-results').textContent};
        }""")
        crime = next(row for row in result["rows"] if row[0] == "Crime type")
        self.assertEqual(crime[1], "crime_type")
        self.assertEqual(crime[3:], ["3", "1", "1", "2", "60%"])
        self.assertIn("Not mapped", result["text"])
        self.assertIn("Local field summary", result["report"])
        self.assertIn("Mock source", result["report"])
        self.assertIn("No completed result for Local field summary", result["filteredReport"])
        self.assertEqual(result["cleared"], "")

    def test_grouped_before_after_uses_applied_portal_records_and_report(self):
        self.install_service_with_client_layer()
        result = self.page.evaluate("""async () => {
          const dates = ['2024-01-02T00:00:00Z', '2024-01-03T00:00:00Z',
            '2024-02-02T00:00:00Z', '2024-02-03T00:00:00Z', null];
          const groups = ['A', 'B', 'A', 'A', null];
          fixture.forEach((f, index) => {
            f.attributes.incident_date = dates[index] === null ? null : Date.parse(dates[index]);
            f.attributes.district = groups[index];
          });
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          await testFoundation.loadPortalItem();
          const ids = ['before-start', 'before-end', 'after-start', 'after-end']
            .map(part => `grouped-before-after-${part}`);
          const values = ['2024-01-01T00:00:00Z', '2024-02-01T00:00:00Z',
            '2024-02-01T00:00:00Z', '2024-03-03T00:00:00Z'];
          ids.forEach((id, index) => { document.getElementById(id).value = values[index]; });
          document.getElementById('grouped-before-after-run').click();
          const status = document.getElementById('grouped-before-after-status').textContent;
          const text = document.getElementById('grouped-before-after-results').textContent;
          const rows = [...document.querySelectorAll('#grouped-before-after-results tbody tr')]
            .map(row => [...row.cells].map(cell => cell.textContent));
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById(ids[0]).value = '2024-01-02T00:00:00Z';
          document.getElementById('export-pdf').click();
          const editedReport = html;
          document.getElementById('text-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
          return {status, text, rows, report, editedReport,
            cleared: document.getElementById('grouped-before-after-results').textContent};
        }""")
        self.assertIn("completed", result["status"].lower())
        self.assertEqual(result["rows"], [["A", "1", "2", "1"], ["B", "1", "0", "-1"]])
        self.assertIn("Mock source", result["text"])
        self.assertIn("Grouped before/after counts", result["report"])
        self.assertIn('<th scope="row">A</th><td>1</td><td>2</td><td>1</td>', result["report"])
        self.assertIn("No completed result for Grouped before/after counts", result["editedReport"])
        self.assertEqual(result["cleared"], "")

    def test_local_overnight_time_filter_follows_working_set_and_report(self):
        self.install_service_with_client_layer()
        result = self.page.evaluate("""async () => {
          const dates = ['2024-01-16T03:59:59Z', '2024-01-16T04:00:00Z',
            '2024-01-16T07:59:59Z', '2024-01-16T08:00:00Z', null];
          fixture.forEach((f, index) => {
            f.attributes.incident_date = dates[index] === null ? null : Date.parse(dates[index]);
          });
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          await testFoundation.loadPortalItem();
          const all = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('start-time').value = '22:00';
          document.getElementById('end-time').value = '02:00';
          document.getElementById('apply-filter').click();
          const overnight = crimeAnalysisDataFoundation.getSnapshot();
          const count = document.getElementById('incident-count').textContent;
          const layerCount = testFoundation.activeLayer().source.length;
          const chartTotal = [...document.querySelectorAll('#time-chart .bar-row strong')]
            .reduce((sum, item) => sum + Number(item.textContent), 0);
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('end-time').value = '03:00';
          document.getElementById('export-pdf').click();
          const report = html;
          const beforeApply = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('end-time').value = '02:00';
          document.getElementById('weekday-filter').value = 'monday';
          document.getElementById('apply-filter').click();
          const monday = crimeAnalysisDataFoundation.getSnapshot();
          ['before-after-before-start', 'before-after-before-end',
           'before-after-after-start', 'before-after-after-end'].forEach((id, index) => {
            document.getElementById(id).value = ['2024-01-15T00:00:00Z', '2024-01-16T00:00:00Z',
              '2024-01-16T00:00:00Z', '2024-01-17T00:00:00Z'][index];
          });
          document.getElementById('before-after-run').click();
          const beforeAfter = document.getElementById('before-after-results').textContent;
          document.getElementById('end-time').value = '22:00';
          document.getElementById('apply-filter').click();
          const invalid = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('reset-filter').click();
          const reset = crimeAnalysisDataFoundation.getSnapshot();
          return {all, overnight, count, layerCount, chartTotal, report, beforeApply,
            monday, beforeAfter, invalid, reset};
        }""")
        self.assertEqual(len(result["all"]["records"]), 5)
        self.assertEqual(result["all"]["excludedMissingDate"], 0)
        self.assertEqual([r["OBJECTID"] for r in result["overnight"]["records"]], [2, 3])
        self.assertEqual(result["overnight"]["excludedMissingDate"], 1)
        self.assertEqual((result["count"], result["layerCount"], result["chartTotal"]), ("2", 2, 2))
        self.assertEqual(result["beforeApply"], result["overnight"])
        self.assertIn("<strong>Time of day:</strong> 22:00 to 02:00 (start inclusive, end exclusive; crosses midnight)",
                      result["report"])
        self.assertIn("each incident's local calendar day", result["report"])
        self.assertEqual([r["OBJECTID"] for r in result["monday"]["records"]], [2])
        self.assertEqual(result["monday"]["excludedMissingDate"], 1)
        self.assertIn("22:00 to 02:00 (start inclusive, end exclusive; crosses midnight)", result["beforeAfter"])
        self.assertIn("each incident's local calendar day, including after midnight", result["beforeAfter"])
        self.assertEqual(result["invalid"]["status"], "error")
        self.assertEqual(result["reset"]["filters"]["startTime"], "")
        self.assertEqual(result["reset"]["filters"]["endTime"], "")
        self.assertEqual(result["reset"]["filters"]["weekday"], "all")

    def test_synthetic_spatial_tools_are_reachable_with_mobile_keyboard(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.evaluate("document.getElementById('analysis-action').setFocus()")
        self.page.keyboard.press("Enter")
        self.page.wait_for_function("!document.getElementById('analysis-pane').hidden")
        for heading, control_id in (
            ("Synthetic projected square-grid counts", "synthetic-grid-run"),
            ("Synthetic space-time candidate groups", "synthetic-series-run"),
        ):
            with self.subTest(heading=heading):
                button = self.page.get_by_role("button", name=heading, exact=True)
                button.focus()
                self.page.keyboard.press("Enter")
                self.assertTrue(self.page.locator(f"#{control_id}").is_visible())
                button.focus()
                self.page.keyboard.press("Enter")

    def test_synthetic_grid_mobile_region_scrolls_with_keyboard(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.wait_for_function(
            "crimeAnalysisDataFoundation.getSnapshot().status === 'ready' && "
            "!document.getElementById('synthetic-grid-run').disabled", timeout=30000)
        self.page.evaluate("document.getElementById('analysis-action').setFocus()")
        self.page.keyboard.press("Enter")
        self.page.get_by_role(
            "button", name="Synthetic projected square-grid counts", exact=True
        ).click()
        self.page.locator("#synthetic-grid-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-grid-status').textContent.includes('completed')",
            timeout=30000)
        region = self.page.get_by_role(
            "region", name="Synthetic grid results; scroll horizontally to view all columns")
        self.assertIn("Scroll horizontally to view all grid columns.", region.inner_text())
        self.assertTrue(region.evaluate("(element) => element.scrollWidth > element.clientWidth"))
        region.focus()
        self.page.keyboard.press("ArrowRight")
        self.page.wait_for_function(
            "document.getElementById('synthetic-grid-results').scrollLeft > 0")

    def test_synthetic_grid_runs_in_analyze_and_invalidates_its_report(self):
        self.page.wait_for_function(
            "crimeAnalysisDataFoundation.getSnapshot().status === 'ready' && "
            "crimeAnalysisDataFoundation.getSnapshot().records.length > 0 && "
            "!document.getElementById('synthetic-grid-run').disabled", timeout=30000)
        self.page.evaluate("""() => {
          const seed = crimeAnalysisDataFoundation.getSnapshot().records[0];
          testFoundation.setSyntheticRecords([1, 2, 3].map(index => ({
            ...seed, OBJECTID: index, incident_id: `grid-${index}`,
            longitude: -87.63, latitude: 41.88,
            incident_date: '2024-01-01T00:00:00.000Z'
          })));
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
        }""")
        self.page.locator("#analysis-action").click()
        self.page.get_by_role(
            "button", name="Synthetic projected square-grid counts", exact=True
        ).click()
        self.page.locator("#synthetic-grid-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-grid-status').textContent.includes('completed')",
            timeout=30000)
        result = self.page.evaluate("""() => {
          const rows = [...document.querySelectorAll('#synthetic-grid-results tbody tr')]
            .map(row => [...row.cells].map(cell => cell.textContent));
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById('synthetic-grid-size').value = '250';
          document.getElementById('export-pdf').click();
          return {rows, report, staleReport: html,
            cleared: document.getElementById('synthetic-grid-results').textContent};
        }""")
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["rows"][0][2], "3")
        self.assertIn("<h2>Synthetic projected square-grid counts</h2>", result["report"])
        self.assertIn("EPSG:32616", result["report"])
        self.assertIn("No completed result for Synthetic projected square-grid counts is included.",
                      result["staleReport"])
        self.assertEqual(result["cleared"], "")
        self.page.locator("#synthetic-grid-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-grid-status').textContent.includes('completed')",
            timeout=30000)
        self.page.locator("#synthetic-grid-size input").fill("300")
        self.page.wait_for_function(
            "document.getElementById('synthetic-grid-results').textContent === ''")

    def test_synthetic_grid_rejects_applied_portal_records(self):
        self.install_service_with_client_layer()
        self.page.evaluate("async () => { await testFoundation.loadPortalItem(); }")
        self.page.locator("#analysis-action").click()
        self.page.get_by_role(
            "button", name="Synthetic projected square-grid counts", exact=True
        ).click()
        self.page.locator("#synthetic-grid-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-grid-status').textContent.includes('failed:')")
        self.assertIn("portal sources are not accepted",
                      self.page.locator("#synthetic-grid-status").inner_text())
        self.assertEqual(self.page.locator("#synthetic-grid-results table").count(), 0)

    def test_synthetic_candidate_groups_run_and_invalidate_their_report(self):
        self.page.wait_for_function(
            "crimeAnalysisDataFoundation.getSnapshot().status === 'ready' && "
            "crimeAnalysisDataFoundation.getSnapshot().records.length > 0 && "
            "!document.getElementById('synthetic-series-run').disabled", timeout=30000)
        self.page.evaluate("""() => {
          const seed = crimeAnalysisDataFoundation.getSnapshot().records[0];
          testFoundation.setSyntheticRecords([0, 5, 10].map((second, index) => ({
            ...seed, OBJECTID: index + 1, incident_id: `series-${index + 1}`,
            longitude: -87.63, latitude: 41.88,
            incident_date: new Date(Date.UTC(2024, 0, 1, 0, 0, second)).toISOString()
          })));
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
          document.getElementById('synthetic-series-time').value = '5';
          document.getElementById('synthetic-series-distance').value = '10';
        }""")
        self.page.locator("#analysis-action").click()
        self.page.get_by_role(
            "button", name="Synthetic space-time candidate groups", exact=True
        ).click()
        self.page.locator("#synthetic-series-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-series-status').textContent.includes('completed')",
            timeout=30000)
        result = self.page.evaluate("""() => {
          const rows = [...document.querySelectorAll('#synthetic-series-results tbody tr')]
            .map(row => [...row.cells].map(cell => cell.textContent));
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById('synthetic-series-time').value = '6';
          document.getElementById('export-pdf').click();
          return {rows, report, staleReport: html,
            cleared: document.getElementById('synthetic-series-results').textContent};
        }""")
        self.assertEqual(result["rows"], [[
            "Candidate group", "1", "3", "2",
            "series-1, series-2, series-3", "0"
        ]])
        self.assertIn("<h2>Synthetic space-time candidate groups</h2>", result["report"])
        self.assertIn("not validated series", result["report"])
        self.assertIn("No completed result for Synthetic space-time candidate groups is included.",
                      result["staleReport"])
        self.assertEqual(result["cleared"], "")

    def test_synthetic_candidate_groups_reject_applied_portal_records(self):
        self.install_service_with_client_layer()
        self.page.evaluate("async () => { await testFoundation.loadPortalItem(); }")
        self.page.locator("#analysis-action").click()
        self.page.get_by_role(
            "button", name="Synthetic space-time candidate groups", exact=True
        ).click()
        self.page.locator("#synthetic-series-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-series-status').textContent.includes('failed:')")
        self.assertIn("portal data is not processed or sent",
                      self.page.locator("#synthetic-series-status").inner_text())
        self.assertEqual(self.page.locator("#synthetic-series-results table").count(), 0)

    def test_synthetic_candidate_group_incident_opens_its_source(self):
        self.page.wait_for_function(
            "crimeAnalysisDataFoundation.getSnapshot().status === 'ready' && "
            "crimeAnalysisDataFoundation.getSnapshot().records.length >= 2 && "
            "!document.getElementById('synthetic-series-run').disabled", timeout=30000)
        expected = self.page.evaluate("""() => {
          const records = crimeAnalysisDataFoundation.getSnapshot().records.slice(0, 2);
          testFoundation.setSyntheticRecords(records);
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
          document.getElementById('synthetic-series-time').value = '31536000';
          document.getElementById('synthetic-series-distance').value = '100000';
          return {id: records[0].OBJECTID, incidentId: records[0].incident_id};
        }""")
        self.page.locator("#analysis-action").click()
        self.page.get_by_role(
            "button", name="Synthetic space-time candidate groups", exact=True
        ).click()
        self.page.locator("#synthetic-series-run").click()
        self.page.wait_for_function(
            "document.getElementById('synthetic-series-status').textContent.includes('completed')",
            timeout=30000)
        self.page.locator("#synthetic-series-results button").first.click()
        self.page.wait_for_function("""id =>
          document.getElementById('selected-features').features?.[0]?.attributes?.OBJECTID === id""",
                                    arg=expected["id"], timeout=30000)
        self.assertEqual(self.page.evaluate("""() =>
          document.getElementById('selected-features').features[0].attributes.incident_id"""),
                         expected["incidentId"])

    def test_local_daily_trend_follows_applied_portal_set_and_report(self):
        self.install_service_with_client_layer()
        result = self.page.evaluate("""async () => {
          const dates = ['2024-01-01T10:00:00Z', '2024-01-01T20:00:00Z',
            '2024-01-03T10:00:00Z', null, '2024-01-05T00:00:00Z'];
          fixture.forEach((f, index) => {
            f.attributes.incident_date = dates[index] === null ? null : Date.parse(dates[index]);
          });
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          await testFoundation.loadPortalItem();
          document.getElementById('daily-trend-start').value = '2024-01-01';
          document.getElementById('daily-trend-end').value = '2024-01-04';
          document.getElementById('daily-trend-run').click();
          const results = document.getElementById('daily-trend-results');
          const text = results.textContent;
          const rows = [...results.querySelectorAll('tbody tr')].map(row => row.textContent);
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById('daily-trend-end').value = '2024-01-03';
          document.getElementById('export-pdf').click();
          const staleReport = html;
          document.getElementById('daily-trend-end').dispatchEvent(new Event('input'));
          document.getElementById('daily-trend-run').click();
          document.getElementById('crime-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
          document.getElementById('export-pdf').click();
          return {text, rows, report, staleReport, clearedReport: html,
            clearedResults: results.textContent};
        }""")
        self.assertIn("3 in range, 1 outside, 1 missing and 0 invalid", result["text"])
        self.assertIn("OLS slope: -0.5 incidents per day per day", result["text"])
        self.assertIn("zero count does not establish true absence", result["text"])
        self.assertEqual(result["rows"], ["2024-01-012", "2024-01-020", "2024-01-031", "2024-01-040"])
        self.assertIn("<h2>Local daily trend</h2>", result["report"])
        self.assertIn("2024-01-02", result["report"])
        self.assertIn("No completed result for Local daily trend is included.", result["staleReport"])
        self.assertIn("No completed result for Local daily trend is included.", result["clearedReport"])
        self.assertEqual(result["clearedResults"], "")

    def test_local_count_statistics_follow_portal_filters_and_report(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          const Base = window.mockServiceClass;
          window.mockServiceClass = class extends Base {
            constructor(...args) {
              super(...args);
              this.fields.push({name:'victim_count', type:'double'});
            }
          };
          const values = [1, 2, null, 1.5, 4];
          fixture.forEach((f, index) => { f.attributes.victim_count = values[index]; });
          const FeatureLayer = await window.$arcgis.import('@arcgis/core/layers/FeatureLayer.js');
          testFoundation.setLayer(class {
            constructor(options) {
              return options.source ? new FeatureLayer(options) : new window.mockServiceClass(options);
            }
          });
          await testFoundation.loadPortalItem();
          document.getElementById('local-statistics-run').click();
          const initial = document.getElementById('local-statistics-results').textContent;
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById('crime-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
          document.getElementById('export-pdf').click();
          const clearedReport = html;
          document.getElementById('local-statistics-run').click();
          const filtered = document.getElementById('local-statistics-results').textContent;
          document.getElementById('local-statistics-attribute').value = 'suspect_count';
          document.getElementById('local-statistics-attribute').dispatchEvent(new Event('change'));
          document.getElementById('local-statistics-run').click();
          const missing = document.getElementById('local-statistics-status').textContent;
          return {initial, report, clearedReport, filtered, missing};
        }""")
        self.assertIn("3 of 5 records had valid values; 1 were missing and 1 were invalid", result["initial"])
        self.assertIn("Mapped field: victim_count", result["initial"])
        self.assertIn("<h2>Local count statistics</h2>", result["report"])
        self.assertIn("No completed result for Local count statistics is included.", result["clearedReport"])
        self.assertIn("1 of 2 records had valid values; 0 were missing and 1 were invalid", result["filtered"])
        self.assertIn("selected count field is not mapped", result["missing"])

    def test_portal_weekday_uses_browser_local_dst_and_missing_dates(self):
        self.install_service_with_client_layer()
        result = self.page.evaluate("""async () => {
          const defaults = crimeAnalysisDataFoundation.getSnapshot().filters;
          const dates = ['2024-01-15T05:59:59Z', '2024-01-15T06:00:00Z',
            '2024-03-11T04:59:59Z', '2024-03-11T05:00:00Z', null];
          fixture.forEach((f, index) => f.attributes.incident_date =
            dates[index] === null ? null : Date.parse(dates[index]));
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          await testFoundation.loadPortalItem();
          const all = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('weekday-filter').value = 'monday';
          document.getElementById('apply-filter').click();
          const monday = crimeAnalysisDataFoundation.getSnapshot();
          const status = document.getElementById('feature-table-status').textContent;
          const layerCount = testFoundation.activeLayer().source.length;
          const tableSame = document.getElementById('working-feature-table').layer === testFoundation.activeLayer();
          const count = document.getElementById('incident-count').textContent;
          const chartTotal = [...document.querySelectorAll('#time-chart .bar-row strong')]
            .reduce((sum, item) => sum + Number(item.textContent), 0);
          document.getElementById('local-temporal-run').click();
          const summary = document.getElementById('local-temporal-summary').textContent;
          ['before-after-before-start', 'before-after-before-end',
           'before-after-after-start', 'before-after-after-end'].forEach((id, index) => {
            document.getElementById(id).value = ['2024-01-15T00:00:00Z', '2024-01-16T00:00:00Z',
              '2024-03-11T00:00:00Z', '2024-03-12T00:00:00Z'][index];
          });
          document.getElementById('before-after-run').click();
          const beforeAfter = document.getElementById('before-after-results').textContent;
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('weekday-filter').value = 'sunday';
          document.getElementById('export-pdf').click();
          const beforeApply = crimeAnalysisDataFoundation.getSnapshot();
          const mondayReport = html;
          document.getElementById('apply-filter').click();
          document.getElementById('export-pdf').click();
          const sunday = crimeAnalysisDataFoundation.getSnapshot();
          const clearedReport = html;
          document.getElementById('crime-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
          const combined = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('text-filter').value = 'unapplied';
          document.getElementById('reset-filter').click();
          const reset = crimeAnalysisDataFoundation.getSnapshot();
          return {all, monday, status, layerCount, tableSame, count, chartTotal, summary, beforeAfter,
            beforeApply, mondayReport, sunday, clearedReport, combined, reset, defaults};
        }""")
        self.assertEqual(len(result["all"]["records"]), 5)
        self.assertEqual(result["all"]["excludedMissingDate"], 0)
        self.assertEqual([r["OBJECTID"] for r in result["monday"]["records"]], [2, 4])
        self.assertEqual(result["monday"]["filters"]["weekday"], "monday")
        self.assertEqual(result["monday"]["excludedMissingDate"], 1)
        self.assertIn("1 records matching the other filters", result["status"])
        self.assertEqual(result["layerCount"], 2)
        self.assertTrue(result["tableSame"])
        self.assertEqual(result["count"], "2")
        self.assertEqual(result["chartTotal"], 2)
        self.assertIn("2 valid; 0 missing and 0 invalid", result["summary"])
        self.assertIn("weekday monday (browser-local)", result["beforeAfter"])
        self.assertIn("Before [2024-01-15T00:00:00Z, 2024-01-16T00:00:00Z): 1 incidents", result["beforeAfter"])
        self.assertIn("After [2024-03-11T00:00:00Z, 2024-03-12T00:00:00Z): 1 incidents", result["beforeAfter"])
        self.assertEqual(result["beforeApply"], result["monday"])
        self.assertIn("<strong>Weekday:</strong> Monday", result["mondayReport"])
        self.assertIn("<strong>Excluded for missing or invalid dates:</strong> 1", result["mondayReport"])
        self.assertEqual([r["OBJECTID"] for r in result["sunday"]["records"]], [1, 3])
        self.assertIn("<strong>Weekday:</strong> Sunday", result["clearedReport"])
        self.assertIn("No completed local temporal profile is included.", result["clearedReport"])
        self.assertIn("No completed local before/after comparison is included.", result["clearedReport"])
        self.assertEqual(result["combined"]["records"], [])
        self.assertEqual(result["combined"]["excludedMissingDate"], 0)
        self.assertEqual(result["reset"]["filters"]["weekday"], "all")
        self.assertEqual(result["reset"]["filters"]["crime"], "all")
        self.assertEqual(result["reset"]["filters"]["text"], "")
        self.assertEqual(result["reset"]["filters"]["start"], result["defaults"]["start"])
        self.assertEqual(result["reset"]["filters"]["end"], result["defaults"]["end"])

    def test_synthetic_weekday_missing_dates_reset_and_selected_report(self):
        result = self.page.evaluate("""() => {
          const seed = crimeAnalysisDataFoundation.getSnapshot().records[0];
          const dates = ['2024-03-11T05:00:00Z', '2024-03-11T04:59:59Z', null];
          testFoundation.setSyntheticRecords(dates.map((date, index) =>
            ({...seed, OBJECTID: index + 1, incident_id: `fixture-${index + 1}`,
              incident_date: date})));
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
          const all = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('weekday-filter').value = 'monday';
          document.getElementById('apply-filter').click();
          const monday = crimeAnalysisDataFoundation.getSnapshot();
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.add(1);
          document.getElementById('report-type').value = 'incidents';
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const report = html;
          document.getElementById('weekday-filter').value = 'all';
          document.getElementById('apply-filter').click();
          const restored = crimeAnalysisDataFoundation.getSnapshot();
          const selection = ids.toArray();
          return {all, monday, report, restored, selection};
        }""")
        self.assertEqual(len(result["all"]["records"]), 3)
        self.assertEqual(result["all"]["excludedMissingDate"], 0)
        self.assertEqual([r["OBJECTID"] for r in result["monday"]["records"]], [1])
        self.assertEqual(result["monday"]["excludedMissingDate"], 1)
        self.assertIn("<strong>Weekday:</strong> Monday", result["report"])
        self.assertIn("<strong>Excluded for missing or invalid dates:</strong> 1", result["report"])
        self.assertIn("fixture-1", result["report"])
        self.assertNotIn("fixture-2", result["report"])
        self.assertEqual(len(result["restored"]["records"]), 3)
        self.assertEqual(result["restored"]["excludedMissingDate"], 0)
        self.assertEqual(result["selection"], [])

    def test_weekday_and_date_filters_count_invalid_portal_dates_once(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          const dates = [null, 'not-a-date', '2024-01-15T12:00:00Z',
            '2024-01-22T12:00:00Z', '2024-01-16T12:00:00Z'];
          fixture.forEach((f, index) => {
            f.attributes.incident_date = dates[index];
            f.attributes.crime_type = 'OTHER';
          });
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          await testFoundation.loadPortalItem();
          const all = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('weekday-filter').value = 'monday';
          document.getElementById('apply-filter').click();
          const monday = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('start-date').value = '2024-01-20';
          document.getElementById('end-date').value = '2024-01-23';
          document.getElementById('apply-filter').click();
          return {all, monday, bounded: crimeAnalysisDataFoundation.getSnapshot()};
        }""")
        self.assertEqual(len(result["all"]["records"]), 5)
        self.assertEqual(result["all"]["excludedMissingDate"], 0)
        self.assertEqual([r["OBJECTID"] for r in result["monday"]["records"]], [3, 4])
        self.assertEqual(result["monday"]["excludedMissingDate"], 2)
        self.assertEqual([r["OBJECTID"] for r in result["bounded"]["records"]], [4])
        self.assertEqual(result["bounded"]["excludedMissingDate"], 2)

    def test_temporal_controls_run_with_mocked_service_and_clear_on_filter(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace("isSignedIn: () => !!signedInCredential",
                                "isSignedIn: () => true")
        source = source.replace(
            'loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js")',
            "loadGeoprocessor: async () => window.mockGeoprocessor")
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = re.sub(r'temporalProfileWebToolUrl: "[^"]*"',
                        'temporalProfileWebToolUrl: "https://tools.example.test/task"', config)
        config = re.sub(r"trustedWebToolOrigins: \[[^\]]*\]",
                        'trustedWebToolOrigins: ["https://tools.example.test"]', config)
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.add_init_script("""(() => {
          window.mockGeoprocessor = {async submitJob(url, parameters) {
            window.submittedUrl = url;
            const records = JSON.parse(parameters.incidents_json);
            const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
            const counts = days.flatMap((weekday, weekday_index) =>
              Array.from({length: 24}, (_, hour) => ({weekday, weekday_index, hour, count: 0})));
            const daily = new Map();
            records.forEach(({timestamp}) => {
              const date = new Date(timestamp);
              counts[((date.getUTCDay() + 6) % 7) * 24 + date.getUTCHours()].count++;
              const day = date.toISOString().slice(0, 10);
              daily.set(day, (daily.get(day) || 0) + 1);
            });
            const daily_counts = [...daily].sort(([a], [b]) => a.localeCompare(b))
              .map(([date, count]) => ({date, count}));
            const profile = {counts, daily_counts, timezone_offset_minutes: 0, summary: {
              total_records: records.length, valid_records: records.length,
              missing_timestamps: 0, invalid_records: 0}};
            return {jobId: 'mock', jobStatus: 'job-succeeded',
              async waitForJobCompletion() { return this; },
              async fetchResultData() { return {value: JSON.stringify(profile)}; }};
          }};
        })();""")
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation")
        self.page.locator("#analysis-action").click()
        temporal_block = self.page.locator(
            '#analysis-pane calcite-block[heading="Temporal profile (synthetic Notebook)"]')
        temporal_block.click()
        self.assertTrue(temporal_block.evaluate("(block) => block.expanded"))
        self.page.evaluate("document.getElementById('temporal-run').click()")
        self.page.wait_for_function(
            "document.getElementById('temporal-status').textContent.includes('completed')")
        self.assertEqual(self.page.evaluate("window.submittedUrl"), "https://tools.example.test/task")
        self.assertEqual(self.page.locator("#temporal-grid tbody td").count(), 168)
        self.assertGreater(self.page.locator("#temporal-timeline tbody tr").count(), 0)
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const doc = new DOMParser().parseFromString(window.reportHtml, 'text/html');
          return {
            text: doc.body.textContent,
            hourly: [...doc.querySelectorAll('.hourly tbody td')].map(cell => cell.textContent),
            daily: [...doc.querySelectorAll('table:not(.hourly) tbody tr')].map(row => row.textContent),
            uiHourly: [...document.querySelectorAll('#temporal-grid tbody td')].map(cell => cell.textContent),
            uiDaily: [...document.querySelectorAll('#temporal-timeline tbody tr')].map(row => row.textContent)
          };
        }""")
        self.assertIn("Temporal profile", report["text"])
        self.assertIn("Fixed UTC offset: 0 minutes", report["text"])
        self.assertIn("daylight-saving changes are not applied", report["text"])
        self.assertEqual(report["hourly"], report["uiHourly"])
        self.assertEqual(report["daily"], report["uiDaily"])
        self.page.locator("#temporal-offset input").fill("60")
        self.assertEqual(self.page.locator("#temporal-grid tbody td").count(), 0)
        self.assertEqual(self.page.locator("#temporal-summary").inner_text(), "")
        self.page.evaluate("document.getElementById('export-pdf').click()")
        self.assertIn("No completed temporal profile is included.", self.page.evaluate("window.reportHtml"))
        self.page.locator("#temporal-offset input").fill("0")
        self.page.locator("#temporal-run").click()
        self.page.wait_for_function(
            "document.getElementById('temporal-status').textContent.includes('completed')")
        self.page.evaluate("document.getElementById('apply-filter').click()")
        self.assertEqual(self.page.locator("#temporal-grid tbody td").count(), 0)
        self.assertEqual(self.page.locator("#temporal-timeline tbody tr").count(), 0)
        self.page.evaluate("document.getElementById('export-pdf').click()")
        self.assertIn("No completed temporal profile is included.", self.page.evaluate("window.reportHtml"))

    def test_80_20_analysis_control_runs_against_mocked_service(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace("district: district,", "district: '<img src=x onerror=alert(1)>',")
        source = source.replace("isSignedIn: () => !!signedInCredential",
                                "isSignedIn: () => true")
        source = source.replace(
            'loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js")',
            "loadGeoprocessor: async () => window.mockGeoprocessor")
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = re.sub(r'concentration8020WebToolUrl: "[^"]*"',
                        'concentration8020WebToolUrl: "https://tools.example.test/task"', config)
        config = re.sub(r"trustedWebToolOrigins: \[[^\]]*\]",
                        'trustedWebToolOrigins: ["https://tools.example.test"]', config)
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.add_init_script("""(() => {
          window.mockGeoprocessor = {async submitJob(url, parameters) {
            window.submittedUrl = url;
            window.submittedParameters = parameters;
            return {jobId: 'mock-concentration', jobStatus: 'job-succeeded',
              async waitForJobCompletion(options) {
                options.statusCallback?.({jobStatus: 'job-executing'});
                return this;
              },
              async fetchResultData(name) {
                if (name !== 'concentration_json') throw new Error('Unexpected output requested');
                return {value: window.mockConcentrationOutput};
              }};
          }};
        })();""")
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation")
        snapshot = self.page.evaluate("window.crimeAnalysisDataFoundation.getSnapshot()")
        result = concentration_80_20(
            json.dumps([{"district": record.get("district")} for record in snapshot["records"]]),
            "district"
        )
        self.page.evaluate("(result) => { window.mockConcentrationOutput = JSON.stringify(result); }", result)
        self.page.evaluate("document.getElementById('analysis-action').click()")
        concentration_block = self.page.locator(
            '#analysis-pane calcite-block[heading="80/20 group concentration (synthetic Notebook)"]')
        concentration_block.click()
        self.assertTrue(concentration_block.evaluate("(block) => block.expanded"))
        self.page.locator("#concentration-run").click()
        self.page.wait_for_function(
            "document.getElementById('concentration-status').textContent.includes('completed')")
        submitted = self.page.evaluate("""() => ({
          url: window.submittedUrl, params: window.submittedParameters,
          rows: document.querySelectorAll('#concentration-results tbody tr').length,
          accessible: document.querySelector('#concentration-results table caption')?.textContent
        })""")
        self.assertEqual(submitted["url"], "https://tools.example.test/task")
        self.assertEqual(submitted["params"]["group_attribute"], "district")
        self.assertTrue(all(set(record) == {"district"} for record in
                            json.loads(submitted["params"]["records_json"])))
        self.assertEqual(submitted["rows"], result["group_count"])
        self.assertIn("Observed", submitted["accessible"])
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const doc = new DOMParser().parseFromString(window.reportHtml, 'text/html');
          const section = [...doc.querySelectorAll('section')].find(
            element => element.querySelector('h2')?.textContent === '80/20 group concentration');
          const ui = document.getElementById('concentration-results');
          const rows = root => [...root.querySelectorAll('tbody tr')].map(row => row.textContent);
          return {text: section.textContent, rows: rows(section), uiRows: rows(ui),
            notes: [...ui.querySelectorAll('p')].map(p => p.textContent),
            images: section.querySelectorAll('img').length};
        }""")
        self.assertIn("Field: District", report["text"])
        self.assertIn("not vendor-equivalent", report["text"])
        self.assertEqual(report["rows"], report["uiRows"])
        self.assertTrue(all(note in report["text"] for note in report["notes"]))
        self.assertIn("<img src=x onerror=alert(1)>", report["text"])
        self.assertEqual(report["images"], 0)
        self.page.evaluate("""() => {
          const input = document.getElementById('concentration-group');
          input.value = 'crime_type'; input.dispatchEvent(new Event('change'));
          document.getElementById('export-pdf').click();
        }""")
        self.assertIn("No completed result for 80/20 group concentration is included.",
                      self.page.evaluate("window.reportHtml"))

    def test_near_repeat_is_disabled_when_unconfigured(self):
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = re.sub(r'nearRepeatWebToolUrl: "[^"]*"',
                        'nearRepeatWebToolUrl: ""', config)
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation", timeout=30000)
        state = self.page.evaluate("""() => ({
          disabled: document.getElementById('near-repeat-run').disabled,
          status: document.getElementById('near-repeat-status').textContent
        })""")
        self.assertTrue(state["disabled"])
        self.assertIn("published and configured", state["status"])

    def test_proximity_search_links_to_portal_working_set_incidents(self):
        self.install_service_with_client_layer()
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("window.crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.evaluate("""() => {
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.removeAll(); ids.add(1);
          document.getElementById('narrative-action').click();
        }""")
        self.page.locator("#proximity-origin").click()
        self.assertIn("working-set ID 1", self.page.locator("#proximity-origin-status").inner_text())
        self.page.locator("#proximity-distance input").fill("1000000")
        self.page.locator("#proximity-run").click()
        self.page.wait_for_function(
            "document.getElementById('proximity-status').textContent.includes('completed')")
        self.assertIn("4 other incidents", self.page.locator("#proximity-results").inner_text())
        self.assertEqual(self.page.locator("#proximity-results tbody tr").count(), 4)
        self.page.locator("#proximity-map").click()
        map_result = self.page.evaluate("""() => {
          const layer = document.getElementById('main-map').view.map.layers
            .find(item => item.title === 'Temporary proximity results');
          const layers = document.getElementById('main-map').view.map.layers;
          return {visible: layer.visible, count: layer.graphics.length,
            topmost: layers.indexOf(layer) === layers.length - 1,
            styles: layer.graphics.toArray().map(graphic => graphic.symbol.style),
            points: layer.graphics.toArray().map(graphic => [graphic.geometry.longitude, graphic.geometry.latitude]),
            selected: document.getElementById('working-feature-table').highlightIds.toArray()};
        }""")
        self.assertTrue(map_result["visible"])
        self.assertTrue(map_result["topmost"])
        self.assertEqual(map_result["count"], 5)
        self.assertEqual(map_result["styles"], ["square", "circle", "circle", "circle", "circle"])
        self.assertAlmostEqual(map_result["points"][0][0], -86.999)
        self.assertAlmostEqual(map_result["points"][0][1], 41)
        self.assertEqual(map_result["selected"], [1])
        self.page.locator("#proximity-results tbody tr").first.locator("button").click()
        self.page.wait_for_function("""() =>
          document.getElementById('selected-features').features?.[0]?.attributes?.OBJECTID === 2""")
        self.assertIn("working-set ID 1", self.page.locator("#proximity-origin-status").inner_text())
        self.page.evaluate("document.getElementById('apply-filter').click()")
        self.assertEqual(self.page.locator("#proximity-results tbody tr").count(), 0)
        self.assertTrue(self.page.evaluate("document.getElementById('proximity-run').disabled"))
        self.assertEqual(self.page.evaluate("""() => {
          const layer = document.getElementById('main-map').view.map.layers
            .find(item => item.title === 'Temporary proximity results');
          return [layer.visible, layer.graphics.length];
        }"""), [False, 0])

    def test_local_lexicon_links_duplicate_portal_incident_labels_and_invalidates(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const Original = window.mockServiceClass;
          window.mockServiceClass = class extends Original {
            constructor() {
              super();
              this.fields.push({name:'mo',type:'string'});
              ['Red car', 'no car', '', 'carpet', 'red car'].forEach(
                (text, index) => window.fixture[index].attributes.mo = text);
            }
          };
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("window.crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.locator("#narrative-action").click()
        block = self.page.locator('calcite-block[heading="Local literal M.O. search"]')
        block.click()
        self.assertTrue(block.evaluate("(element) => element.expanded"))
        self.page.locator("#local-lexicon-terms textarea").fill("car\nred car")
        self.page.locator("#local-lexicon-run").click()
        self.assertIn("3 matched at least one term", self.page.locator("#local-lexicon-results").inner_text())
        self.assertIn("1 had missing or blank text", self.page.locator("#local-lexicon-results").inner_text())
        rows = self.page.locator("#local-lexicon-results tbody tr")
        self.assertEqual(rows.nth(0).locator("td").first.inner_text(), "3")
        self.assertEqual(rows.nth(1).locator("td").first.inner_text(), "2")
        self.assertIn("source object ID 1", rows.nth(0).locator("button").first.inner_text())
        rows.nth(0).locator("button").first.click()
        self.page.wait_for_function("""() =>
          document.getElementById('selected-features').features?.[0]?.attributes?.OBJECTID === 1""")
        self.page.locator("#local-lexicon-exclude textarea").fill("no")
        self.assertEqual(self.page.locator("#local-lexicon-results tbody tr").count(), 0)
        self.page.locator("#local-lexicon-run").click()
        text = self.page.locator("#local-lexicon-results").inner_text()
        self.assertIn("2 matched at least one term", text)
        self.assertIn("1 matching record was excluded", text)
        self.assertEqual(rows.nth(0).locator("td").first.inner_text(), "2")
        self.assertEqual(rows.nth(1).locator("td").first.inner_text(), "2")
        self.assertNotIn("source object ID 2", text)
        self.page.locator("#local-lexicon-exclude textarea").fill("red")
        self.assertEqual(self.page.locator("#local-lexicon-results tbody tr").count(), 0)
        self.page.locator("#local-lexicon-run").click()
        self.assertIn("1 matched at least one term", self.page.locator("#local-lexicon-results").inner_text())
        self.assertEqual(rows.nth(1).locator("td").first.inner_text(), "0")
        self.page.locator("#local-lexicon-terms textarea").fill("other")
        self.assertEqual(self.page.locator("#local-lexicon-results tbody tr").count(), 0)
        self.page.locator("#local-lexicon-run").click()
        self.page.evaluate("document.getElementById('apply-filter').click()")
        self.assertEqual(self.page.locator("#local-lexicon-results tbody tr").count(), 0)

    def test_local_lexicon_requires_mapped_mo(self):
        self.install_service_with_client_layer()
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("window.crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.evaluate("""() => {
          document.getElementById('narrative-action').click();
          document.querySelector('calcite-block[heading="Local literal M.O. search"]').expanded = true;
        }""")
        self.page.locator("#local-lexicon-terms textarea").fill("car")
        self.page.locator("#local-lexicon-run").click()
        self.assertIn("no mapped field", self.page.locator("#local-lexicon-status").inner_text())

    def test_local_regex_search_uses_applied_portal_rows_and_opens_source_incidents(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const Original = window.mockServiceClass;
          window.mockServiceClass = class extends Original {
            constructor() {
              super();
              this.fields.push({name:'mo',type:'string'});
              ['Red CAR', 'no car', '', 'carpet', 'red car'].forEach(
                (text, index) => window.fixture[index].attributes.mo = text);
            }
          };
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.locator("#narrative-action").click()
        block = self.page.locator('calcite-block[heading="Local regular expression M.O. search"]')
        block.click()
        self.assertTrue(block.evaluate("(element) => element.expanded"))
        self.page.locator("#local-regex-pattern input").fill(r"\bcar\b")
        self.page.locator("#local-regex-run").click()
        self.page.wait_for_function("document.getElementById('local-regex-status').textContent.includes('completed')")
        text = self.page.locator("#local-regex-results").inner_text()
        self.assertIn("2 matched", text)
        self.assertIn("1 had missing or blank text", text)
        self.assertNotIn("no car", text)
        self.assertIn("source object ID 2", text)
        self.page.locator("#local-regex-ignore-case").click()
        self.assertEqual(self.page.locator("#local-regex-results button").count(), 0)
        self.page.locator("#local-regex-run").click()
        self.page.wait_for_function("document.getElementById('local-regex-status').textContent.includes('completed')")
        self.assertIn("3 matched", self.page.locator("#local-regex-results").inner_text())
        self.page.locator("#local-regex-results button").first.click()
        self.page.wait_for_function("""() =>
          document.getElementById('selected-features').features?.[0]?.attributes?.OBJECTID === 1""")
        self.page.evaluate("""() => {
          document.getElementById('crime-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
        }""")
        self.assertEqual(self.page.locator("#local-regex-results button").count(), 0)
        self.page.locator("#local-regex-run").click()
        self.page.wait_for_function("document.getElementById('local-regex-status').textContent.includes('completed')")
        self.assertIn("1 matched", self.page.locator("#local-regex-results").inner_text())
        self.page.locator("#local-regex-pattern input").fill("[")
        self.page.locator("#local-regex-run").click()
        self.page.wait_for_function("document.getElementById('local-regex-status').textContent.includes('failed')")
        self.assertIn("Invalid regular expression", self.page.locator("#local-regex-status").inner_text())
        self.assertEqual(self.page.locator("#local-regex-results button").count(), 0)

    def test_local_regex_search_requires_mapped_mo_and_cancels_on_scope_change(self):
        self.install_service_with_client_layer()
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.evaluate("""() => {
          document.getElementById('narrative-action').click();
          document.querySelector('calcite-block[heading="Local regular expression M.O. search"]').expanded = true;
        }""")
        self.page.locator("#local-regex-pattern input").fill("car")
        self.page.locator("#local-regex-run").click()
        self.assertIn("no mapped field", self.page.locator("#local-regex-status").inner_text())
        result = self.page.evaluate("""() => {
          document.getElementById('use-synthetic').click();
          const pattern = document.getElementById('local-regex-pattern');
          pattern.value = '(a+)+$';
          document.getElementById('local-regex-run').click();
          const busy = document.getElementById('local-regex-run').disabled;
          document.getElementById('apply-filter').click();
          return {busy, status:document.getElementById('local-regex-status').textContent,
            count:document.getElementById('local-regex-results').children.length};
        }""")
        self.assertTrue(result["busy"])
        self.assertIn("cancelled", result["status"])
        self.assertEqual(result["count"], 0)

    def test_local_narrative_searches_are_keyboard_accessible_on_narrow_screen(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.wait_for_function(
            "document.getElementById('primary-shell').displayMode === 'overlay'")
        self.page.evaluate("document.getElementById('narrative-action').setFocus()")
        self.page.keyboard.press("Enter")
        self.page.wait_for_function("!document.getElementById('narrative-pane').hidden")
        for heading, input_selector in (
            ("Local literal M.O. search", "#local-lexicon-terms textarea"),
            ("Local regular expression M.O. search", "#local-regex-pattern input"),
        ):
            with self.subTest(heading=heading):
                block = self.page.locator(f'calcite-block[heading="{heading}"]')
                self.assertFalse(block.evaluate("(element) => element.expanded"))
                self.page.get_by_role("button", name=heading, exact=True).focus()
                self.page.keyboard.press("Enter")
                self.assertTrue(block.evaluate("(element) => element.expanded"))
                self.assertTrue(self.page.locator(input_selector).is_visible())
                self.page.keyboard.press("Enter")
                self.assertFalse(block.evaluate("(element) => element.expanded"))

    def test_proximity_time_limit_on_portal_fixture_counts_missing_dates(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const base = Date.parse('2024-01-01T00:00:00.000Z');
          const offsets = [0, 2, -1, null, 3];
          window.fixture.forEach((feature, index) => {
            feature.attributes.incident_date = offsets[index] === null ? null : base + offsets[index] * 3600000;
          });
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("window.crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.evaluate("""() => {
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.removeAll(); ids.add(1);
          document.getElementById('narrative-action').click();
        }""")
        self.page.locator("#proximity-origin").click()
        self.page.locator("#proximity-distance input").fill("1000000")
        self.page.locator("#proximity-time input").fill("2")
        self.page.locator("#proximity-run").click()
        self.page.wait_for_function(
            "document.getElementById('proximity-status').textContent.includes('completed')")
        text = self.page.locator("#proximity-results").inner_text()
        self.assertIn("2 other incidents", text)
        self.assertIn("1 spatial match was excluded for missing or invalid timestamps", text)
        self.assertEqual(self.page.locator("#proximity-results tbody tr").count(), 2)
        self.page.evaluate("""() => {
          document.getElementById('proximity-time').value = '';
          const direction = document.getElementById('proximity-direction');
          direction.value = 'before';
          direction.dispatchEvent(new CustomEvent('calciteSelectChange', {bubbles: true}));
        }""")
        self.page.locator("#proximity-run").click()
        self.page.wait_for_function(
            "document.getElementById('proximity-status').textContent.includes('completed')")
        text = self.page.locator("#proximity-results").inner_text()
        self.assertIn("1 other incident", text)
        self.assertIn("At or before the origin", text)
        self.assertIn("1 spatial match was excluded for missing or invalid timestamps", text)
        self.assertEqual(self.page.locator("#proximity-results tbody tr").count(), 1)

    def test_portal_frequency_table_and_report_follow_applied_scope(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""async () => {
          window.fixture[0].attributes.crime_type = '<img src=x>';
          await window.testFoundation.loadPortalItem();
          document.getElementById('frequency-run').click();
        }""")
        self.assertIn("5 of 5 applied records", self.page.locator("#frequency-results").inner_text())
        self.assertEqual(self.page.locator("#frequency-results tbody tr").count(), 3)
        self.assertEqual(self.page.locator("#frequency-results img").count(), 0)
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          return window.reportHtml;
        }""")
        self.assertIn("&lt;img src=x&gt;", report)
        self.assertIn("Frequency table", report)
        self.page.evaluate("""() => {
          document.getElementById('text-filter').value = 'OTHER';
          window.testFoundation.applyCurrentDatasetFilters();
        }""")
        self.assertEqual(self.page.locator("#frequency-results tbody tr").count(), 0)
        self.page.evaluate("document.getElementById('export-pdf').click()")
        self.assertIn("No completed result for Frequency table is included.",
                      self.page.evaluate("window.reportHtml"))
        self.page.evaluate("document.getElementById('frequency-run').click()")
        self.assertIn("2 of 2 applied records", self.page.locator("#frequency-results").inner_text())

    def test_portal_location_text_concentration_is_descriptive_and_reported(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""async () => {
          const Original = window.mockServiceClass;
          window.mockServiceClass = class extends Original {
            constructor(...args) {
              super(...args);
              this.fields.push({name:'location', type:'string'});
            }
          };
          [' A ', 'A', 'B', null, null].forEach((value, i) => {
            window.fixture[i].attributes.location = value;
          });
          await window.testFoundation.loadPortalItem();
          const field = document.getElementById('frequency-field');
          field.value = 'location';
          field.dispatchEvent(new CustomEvent('calciteSelectChange', {bubbles:true}));
          document.getElementById('frequency-run').click();
        }""")
        text = self.page.locator("#frequency-results").inner_text()
        self.assertIn("3 of 5 applied records", text)
        self.assertIn("top fifth is 1 of 2 distinct values", text)
        self.assertIn("2 records (66.7% of nonblank records)", text)
        self.assertIn("not verified places", text)
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          return new DOMParser().parseFromString(window.reportHtml, 'text/html').body.textContent;
        }""")
        self.assertIn("Field: Location text", report)
        self.assertIn("not a verified address", report)
        self.assertIn("2 records (66.7% of nonblank records)", report)
        self.assertIn("Cumulative percent of nonblank records", report)

    def test_local_temporal_profile_and_report_follow_portal_filters(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""async () => {
          await window.testFoundation.loadPortalItem();
          document.getElementById('local-temporal-run').click();
        }""")
        self.assertIn("5 valid; 0 missing and 0 invalid",
                      self.page.locator("#local-temporal-summary").inner_text())
        self.assertEqual(self.page.locator("#local-temporal-grid tbody td").count(), 168)
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const doc = new DOMParser().parseFromString(window.reportHtml, 'text/html');
          return {
            text: doc.body.textContent,
            counts: [...doc.querySelectorAll('.hourly tbody td')].map(cell => Number(cell.textContent))
          };
        }""")
        self.assertIn("Local temporal profile", report["text"])
        self.assertIn("Mapped date field: incident_date", report["text"])
        self.assertEqual(sum(report["counts"]), 5)
        self.page.evaluate("""() => {
          document.getElementById('text-filter').value = 'OTHER';
          window.testFoundation.applyCurrentDatasetFilters();
        }""")
        self.assertEqual(self.page.locator("#local-temporal-grid tbody td").count(), 0)
        self.page.evaluate("document.getElementById('export-pdf').click()")
        self.assertIn("No completed local temporal profile is included.",
                      self.page.evaluate("window.reportHtml"))
        self.page.evaluate("document.getElementById('local-temporal-run').click()")
        self.assertIn("2 valid; 0 missing and 0 invalid",
                      self.page.locator("#local-temporal-summary").inner_text())
        self.page.evaluate("""() => {
          const interval = document.getElementById('local-temporal-interval');
          interval.value = 'month';
          interval.dispatchEvent(new CustomEvent('calciteSelectChange', {bubbles:true}));
        }""")
        self.assertEqual(self.page.locator("#local-temporal-grid tbody td").count(), 0)
        self.page.evaluate("""() => {
          document.getElementById('local-temporal-run').click();
          document.getElementById('export-pdf').click();
        }""")
        self.assertIn("Counts by month", self.page.evaluate("window.reportHtml"))

    def test_local_temporal_report_limits_daily_rows_without_losing_grid_counts(self):
        result = self.page.evaluate("""async () => {
          const {localTemporalProfile, localTemporalIntervals} = await import('/temporal-profile.js');
          const records = Array.from({length: 400}, (_, i) =>
            ({incident_date: new Date(Date.UTC(2020, 0, 1 + i)).toISOString()}));
          const profile = localTemporalProfile(records, 0);
          const html = window.testFoundation.renderTemporalReport({
            profile, periods: localTemporalIntervals(profile, 'hour'),
            sourceLabel: 'Fixture', mappedField: 'date', createdAt: 'test'
          }, 'Local temporal profile', 366);
          const doc = new DOMParser().parseFromString(html, 'text/html');
          return {
            caption: doc.querySelector('table:not(.hourly) caption').textContent,
            days: doc.querySelectorAll('table:not(.hourly) tbody tr').length,
            total: [...doc.querySelectorAll('.hourly tbody td')]
              .reduce((sum, cell) => sum + Number(cell.textContent), 0)
          };
        }""")
        self.assertIn("Counts by hour", result["caption"])
        self.assertIn("first 366 of 400 periods", result["caption"])
        self.assertEqual(result["days"], 366)
        self.assertEqual(result["total"], 400)

    def test_convex_hull_uses_selected_portal_incidents_and_clears_on_selection_change(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const points = [[-87,41],[-86,41],[-86,42],[-87,42],[-86.5,41.5]];
          window.fixture.forEach((feature, index) => {
            [feature.geometry.x, feature.geometry.y] = points[index];
          });
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        self.page.evaluate("""() => {
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.removeAll(); ids.addMany([1, 2, 3, 4, 5]);
          document.getElementById('analysis-action').click();
          document.getElementById('hull-block').expanded = true;
        }""")
        self.page.wait_for_function(
            "document.getElementById('hull-status').textContent.includes('selection changed')")
        self.page.locator("#hull-run").click()
        self.page.wait_for_function("document.getElementById('hull-status').textContent.includes('hull created')")
        result = self.page.evaluate("""() => {
          const layer = document.getElementById('main-map').view.map.layers
            .find(item => item.title === 'Temporary convex hull');
          return {visible: layer.visible, count: layer.graphics.length,
            ring: layer.graphics.getItemAt(0).geometry.rings[0],
            selected: document.getElementById('working-feature-table').highlightIds.toArray()};
        }""")
        self.assertTrue(result["visible"])
        self.assertEqual(result["count"], 1)
        self.assertEqual({tuple(point) for point in result["ring"]},
                         {(-87, 41), (-86, 41), (-86, 42), (-87, 42)})
        self.assertEqual(result["selected"], [1, 2, 3, 4, 5])
        self.page.evaluate("document.getElementById('working-feature-table').highlightIds.remove(5)")
        self.page.wait_for_function(
            "document.getElementById('hull-status').textContent.includes('selection changed')")
        self.assertEqual(self.page.evaluate("""() => {
          const layer = document.getElementById('main-map').view.map.layers
            .find(item => item.title === 'Temporary convex hull');
          return [layer.visible, layer.graphics.length];
        }"""), [False, 0])

    def test_near_repeat_control_uses_projected_synthetic_events(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace("isSignedIn: () => !!signedInCredential",
                                "isSignedIn: () => true")
        source = source.replace(
            'loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js")',
            "loadGeoprocessor: async () => window.mockGeoprocessor")
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = config.replace("defaultSampleCount: 1000", "defaultSampleCount: 6")
        config = re.sub(r'nearRepeatWebToolUrl: "[^"]*"',
                        'nearRepeatWebToolUrl: "https://tools.example.test/task"', config)
        config = re.sub(r"trustedWebToolOrigins: \[[^\]]*\]",
                        'trustedWebToolOrigins: ["https://tools.example.test"]', config)
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.add_init_script("""(() => {
          window.mockGeoprocessor = {async submitJob(url, parameters) {
            window.nearRepeatSubmission = {url, parameters};
            return {jobId: 'mock-near-repeat', jobStatus: 'job-succeeded',
              async waitForJobCompletion() { return this; },
              async fetchResultData(name) {
                if (name !== 'analysis_json') throw new Error('Unexpected output requested');
                return {value: window.mockNearRepeatOutput};
              }};
          }};
        })();""")
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation")
        self.page.evaluate("""() => {
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
        }""")
        projected = self.page.evaluate("""async () => {
          const {projectNearRepeatRecords} = await import('/near-repeat-workflow.js');
          const [Point, SpatialReference, projectOperator] = await window.$arcgis.import([
            '@arcgis/core/geometry/Point.js', '@arcgis/core/geometry/SpatialReference.js',
            '@arcgis/core/geometry/operators/projectOperator.js']);
          return projectNearRepeatRecords(window.crimeAnalysisDataFoundation.getSnapshot().records,
            async () => ({Point, SpatialReference, projectOperator}));
        }""")
        self.assertEqual(len(projected), 6)
        result = near_repeat_analysis(json.dumps(projected), "[0,250,500,1000]",
                                      "[0,86400,604800,2592000]", "meters", 99, 2026)
        self.page.evaluate("(result) => { window.mockNearRepeatOutput = JSON.stringify(result); }", result)
        self.page.evaluate("""() => {
          document.getElementById('analysis-action').click();
          document.querySelector('calcite-block[heading="Near-repeat pair analysis (synthetic Notebook)"]').expanded = true;
        }""")
        self.page.locator("#near-repeat-run").click()
        self.page.wait_for_function(
            "document.getElementById('near-repeat-status').textContent.includes('completed')")
        submission = self.page.evaluate("window.nearRepeatSubmission")
        self.assertEqual(submission["url"], "https://tools.example.test/task")
        self.assertEqual(submission["parameters"]["distance_unit"], "meters")
        self.assertEqual(json.loads(submission["parameters"]["records_json"]), projected)
        self.assertEqual(self.page.locator("#near-repeat-results tbody tr").count(), 9)
        self.assertIn("unadjusted for multiple testing", self.page.locator("#near-repeat-results").inner_text())
        self.page.locator("#near-repeat-seed input").fill("2027")
        self.assertEqual(self.page.locator("#near-repeat-results tbody tr").count(), 0)

    def test_aoristic_control_is_disabled_when_unconfigured(self):
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = re.sub(r'aoristicProfileWebToolUrl: "[^"]*"',
                        'aoristicProfileWebToolUrl: ""', config)
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation", timeout=30000)
        self.assertTrue(self.page.evaluate("document.getElementById('aoristic-run').disabled"))
        self.assertIn("published and configured", self.page.locator("#aoristic-status").text_content())

    def test_aoristic_control_runs_only_simulated_synthetic_windows(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace("isSignedIn: () => !!signedInCredential", "isSignedIn: () => true")
        source = source.replace(
            'loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js")',
            "loadGeoprocessor: async () => window.mockGeoprocessor")
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = config.replace("defaultSampleCount: 1000", "defaultSampleCount: 10")
        config = re.sub(r'aoristicProfileWebToolUrl: "[^"]*"',
                        'aoristicProfileWebToolUrl: "https://tools.example.test/task"', config)
        config = re.sub(r"trustedWebToolOrigins: \[[^\]]*\]",
                        'trustedWebToolOrigins: ["https://tools.example.test"]', config)
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.add_init_script("""(() => {
          window.mockGeoprocessor = {async submitJob(url, parameters) {
            window.aoristicSubmission = {url, parameters};
            return {jobId: 'mock-aoristic', jobStatus: 'job-succeeded',
              async waitForJobCompletion() { return this; },
              async fetchResultData(name) {
                if (name !== 'profile_json') throw new Error('Unexpected output requested');
                return {value: window.mockAoristicOutput};
              }};
          }};
        })();""")
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation")
        parameters = self.page.evaluate("""async () => {
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
          const {aoristicParameters} = await import('/aoristic-client.js');
          return aoristicParameters(crimeAnalysisDataFoundation.getSnapshot().records, 0);
        }""")
        self.assertEqual(len(json.loads(parameters["intervals_json"])), 10)
        result = aoristic_profile(parameters["intervals_json"], 0)
        self.page.evaluate("(result) => { window.mockAoristicOutput = JSON.stringify(result); }", result)
        self.page.evaluate("""() => {
          document.getElementById('analysis-action').click();
          document.querySelector('calcite-block[heading="Aoristic time-span profile (synthetic Notebook)"]').expanded = true;
        }""")
        self.page.locator("#aoristic-run").click()
        self.page.wait_for_function("document.getElementById('aoristic-status').textContent.includes('completed')")
        self.assertEqual(self.page.evaluate("window.aoristicSubmission.parameters"), parameters)
        self.assertEqual(self.page.locator("#aoristic-results tbody tr").count(), 7)
        self.assertIn("not real incident intervals", self.page.locator("#aoristic-results").inner_text())
        self.page.locator("#aoristic-offset input").fill("60")
        self.assertEqual(self.page.locator("#aoristic-results table").count(), 0)

    def test_statistics_analysis_control_runs_against_mocked_service(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace("isSignedIn: () => !!signedInCredential",
                                "isSignedIn: () => true")
        source = source.replace(
            'loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js")',
            "loadGeoprocessor: async () => window.mockGeoprocessor")
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = re.sub(r'descriptiveStatisticsWebToolUrl: "[^"]*"',
                        'descriptiveStatisticsWebToolUrl: "https://tools.example.test/task"', config)
        config = re.sub(r"trustedWebToolOrigins: \[[^\]]*\]",
                        'trustedWebToolOrigins: ["https://tools.example.test"]', config)
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.add_init_script("""(() => {
          window.mockGeoprocessor = {async submitJob(url, parameters) {
            window.statisticsSubmission = {url, parameters};
            return {jobId: 'mock-statistics', jobStatus: 'job-succeeded',
              async waitForJobCompletion() { return this; },
              async fetchResultData(name) {
                if (name !== 'statistics_json') throw new Error('Unexpected output requested');
                return {value: window.mockStatisticsOutput};
              }};
          }};
        })();""")
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation")
        records = self.page.evaluate("window.crimeAnalysisDataFoundation.getSnapshot().records")
        result = descriptive_statistics(
            json.dumps([{"victim_count": record.get("victim_count")} for record in records]),
            "victim_count"
        )
        self.page.evaluate("(result) => { window.mockStatisticsOutput = JSON.stringify(result); }", result)
        self.page.evaluate("document.getElementById('analysis-action').click()")
        statistics_block = self.page.locator(
            '#analysis-pane calcite-block[heading="Descriptive statistics (synthetic Notebook)"]')
        statistics_block.click()
        self.assertTrue(statistics_block.evaluate("(block) => block.expanded"))
        self.page.locator("#statistics-run").click()
        self.page.wait_for_function(
            "document.getElementById('statistics-status').textContent.includes('completed')")
        submission = self.page.evaluate("window.statisticsSubmission")
        self.assertEqual(submission["url"], "https://tools.example.test/task")
        self.assertEqual(submission["parameters"]["attribute"], "victim_count")
        self.assertEqual(json.loads(submission["parameters"]["records_json"]),
                         [{"victim_count": record.get("victim_count")} for record in records])
        self.assertEqual(self.page.locator("#statistics-results tbody tr").count(), 11)
        report = self.page.evaluate("""() => {
          window.open = () => ({document: {write: value => {window.reportHtml = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const doc = new DOMParser().parseFromString(window.reportHtml, 'text/html');
          const section = [...doc.querySelectorAll('section')].find(
            element => element.querySelector('h2')?.textContent === 'Descriptive statistics');
          const ui = document.getElementById('statistics-results');
          const rows = root => [...root.querySelectorAll('tbody tr')].map(row => row.textContent);
          return {text: section.textContent, rows: rows(section), uiRows: rows(ui)};
        }""")
        self.assertIn("Field: Victim count", report["text"])
        self.assertIn("Quartiles use linear interpolation", report["text"])
        self.assertEqual(report["rows"], report["uiRows"])
        revision = self.page.evaluate("crimeAnalysisDataFoundation.getSnapshot().revision")
        self.page.evaluate("document.getElementById('report-action').click()")
        self.page.evaluate("document.getElementById('data-action').click()")
        self.page.evaluate("document.getElementById('analysis-action').click()")
        self.assertEqual(self.page.locator("#statistics-results tbody tr").count(), 11)
        self.assertEqual(self.page.evaluate("crimeAnalysisDataFoundation.getSnapshot().revision"), revision)
        self.page.evaluate("document.getElementById('apply-filter').click()")
        self.assertEqual(self.page.locator("#statistics-results tbody tr").count(), 0)
        self.page.evaluate("document.getElementById('export-pdf').click()")
        self.assertIn("No completed result for Descriptive statistics is included.",
                      self.page.evaluate("window.reportHtml"))

    def test_narrative_search_control_runs_against_mocked_service(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        source = source.replace("isSignedIn: () => !!signedInCredential",
                                "isSignedIn: () => true")
        source = source.replace(
            'loadGeoprocessor: () => window.$arcgis.import("@arcgis/core/rest/geoprocessor.js")',
            "loadGeoprocessor: async () => window.mockGeoprocessor")
        config = (ROOT / "config.js").read_text(encoding="utf-8")
        config = re.sub(r'narrativeSearchWebToolUrl: "[^"]*"',
                        'narrativeSearchWebToolUrl: "https://tools.example.test/task"', config)
        config = re.sub(r"trustedWebToolOrigins: \[[^\]]*\]",
                        'trustedWebToolOrigins: ["https://tools.example.test"]', config)
        self.page.route("**/app.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=source))
        self.page.route("**/config.js", lambda route: route.fulfill(
            status=200, content_type="application/javascript", body=config))
        self.page.add_init_script("""(() => {
          window.mockGeoprocessor = {async submitJob(url, parameters) {
            window.narrativeSubmission = {url, parameters};
            return {jobId: 'mock-narrative', jobStatus: 'job-succeeded',
              async waitForJobCompletion() { return this; },
              async fetchResultData(name) {
                if (name !== 'search_results_json') throw new Error('Unexpected output requested');
                return {value: window.mockNarrativeOutput};
              }};
          }};
        })();""")
        self.page.reload()
        self.page.wait_for_function("window.crimeAnalysisDataFoundation")
        records = self.page.evaluate("window.crimeAnalysisDataFoundation.getSnapshot().records")
        projected = [{"id": record["incident_id"], "narrative": record.get("mo")} for record in records]
        result = narrative_search(json.dumps(projected), '["entry","vehicle"]',
                                  '["dispute","unknown"]', False, 40)
        self.page.evaluate("(result) => { window.mockNarrativeOutput = JSON.stringify(result); }", result)
        self.page.evaluate("document.getElementById('narrative-action').click()")
        self.page.evaluate("""() => {
          document.getElementById('narrative-include').value = 'entry\\nvehicle';
          document.getElementById('narrative-exclude').value = 'dispute\\nunknown';
        }""")
        self.page.locator("#narrative-run").click()
        self.page.wait_for_function(
            "document.getElementById('narrative-status').textContent.includes('completed')")
        submission = self.page.evaluate("window.narrativeSubmission")
        self.assertEqual(submission["url"], "https://tools.example.test/task")
        self.assertEqual(json.loads(submission["parameters"]["records_json"]), projected)
        self.assertEqual(json.loads(submission["parameters"]["include_terms_json"]), ["entry", "vehicle"])
        self.assertEqual(json.loads(submission["parameters"]["exclude_terms_json"]), ["dispute", "unknown"])
        self.assertEqual(self.page.locator("#narrative-results tbody tr").count(),
                         min(result["match_count"], 200))
        incident_id = result["matches"][0]["record_id"]
        object_id = next(record["OBJECTID"] for record in records if record["incident_id"] == incident_id)
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.wait_for_function(
            "document.getElementById('primary-shell').displayMode === 'overlay'")
        button = self.page.get_by_role("button", name=f"View incident {incident_id} details").first
        button.focus()
        self.page.keyboard.press("Enter")
        self.page.wait_for_function(
            "(id) => (document.getElementById('selected-features').features || []).some(f => f.getObjectId() === id)",
            arg=object_id)
        self.assertIn(object_id, self.page.evaluate(
            "document.getElementById('working-feature-table').highlightIds.toArray()"))
        self.assertFalse(self.page.locator("#features-pane").evaluate("(pane) => pane.hidden"))
        self.assertTrue(self.page.evaluate("document.getElementById('primary-shell').collapsed"))
        self.page.evaluate("document.getElementById('features-action').click()")

        self.page.evaluate("""() => {
          if (document.getElementById('narrative-pane').hidden) {
            document.getElementById('narrative-action').click();
          }
        }""")
        self.page.evaluate("""() => {
          const table = document.getElementById('working-feature-table');
          table.highlightIds.removeAll();
          document.getElementById('selected-features').features = [];
          window.originalNarrativeQuery = table.layer.queryFeatures.bind(table.layer);
        }""")
        self.page.wait_for_timeout(300)
        self.page.evaluate("""() => {
          document.getElementById('working-feature-table').layer.queryFeatures = async () => ({features: []});
        }""")
        button.click()
        self.page.wait_for_function(
            "document.getElementById('narrative-status').textContent.includes('could not be verified')")

        self.page.evaluate("""() => {
          const layer = document.getElementById('working-feature-table').layer;
          layer.queryFeatures = (...args) => new Promise(resolve => {
            window.releaseNarrativeSelection = () => window.originalNarrativeQuery(...args).then(result => {
              window.narrativeSelectionQueryDone = true;
              resolve(result);
            });
          });
        }""")
        button.click()
        self.page.wait_for_function("typeof window.releaseNarrativeSelection === 'function'")
        self.page.locator("#narrative-include textarea").fill("changed")
        self.page.evaluate("window.releaseNarrativeSelection()")
        self.page.wait_for_function("window.narrativeSelectionQueryDone === true")
        self.page.wait_for_timeout(100)
        self.assertEqual(self.page.evaluate(
            "(document.getElementById('selected-features').features || []).length"), 0)
        self.assertTrue(self.page.locator("#features-pane").evaluate("(pane) => pane.hidden"))
        self.assertEqual(self.page.locator("#narrative-results tbody tr").count(), 0)
        self.page.evaluate("""() => {
          document.getElementById('working-feature-table').layer.queryFeatures = window.originalNarrativeQuery;
        }""")
        self.page.locator("#narrative-include textarea").fill("entry\nvehicle")
        self.page.locator("#narrative-run").click()
        self.page.wait_for_function(
            "document.getElementById('narrative-status').textContent.includes('completed')")
        self.page.evaluate("""() => {
          document.getElementById('working-feature-table').layer.queryFeatures = () =>
            new Promise(resolve => {window.releaseChangedWorkingSet = () => resolve({features: []});});
        }""")
        button.click()
        self.page.wait_for_function("typeof window.releaseChangedWorkingSet === 'function'")
        self.page.evaluate("document.getElementById('apply-filter').click()")
        self.page.evaluate("window.releaseChangedWorkingSet()")
        self.page.wait_for_timeout(100)
        self.assertEqual(self.page.evaluate(
            "(document.getElementById('selected-features').features || []).length"), 0)
        self.assertTrue(self.page.locator("#features-pane").evaluate("(pane) => pane.hidden"))
        self.page.evaluate("document.getElementById('patterns-action').click()")
        self.page.evaluate("document.getElementById('filters-action').click()")
        self.page.evaluate("document.getElementById('narrative-action').click()")
        self.assertEqual(self.page.locator("#narrative-results tbody tr").count(), 0)
        self.page.evaluate("document.getElementById('apply-filter').click()")
        self.assertEqual(self.page.locator("#narrative-results tbody tr").count(), 0)

    def test_sdk_geoprocessor_loader_exposes_submit_job(self):
        result = self.page.evaluate("""async () => {
          const module = await window.$arcgis.import("@arcgis/core/rest/geoprocessor.js");
          return typeof module?.submitJob;
        }""")
        self.assertEqual(result, "function")

    def test_mobile_rails_are_keyboard_operable_and_theme_switches(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.wait_for_function(
            "document.getElementById('primary-shell').displayMode === 'overlay'")
        self.page.evaluate("document.getElementById('patterns-action').setFocus()")
        self.page.keyboard.press("Enter")
        self.page.wait_for_function("!document.getElementById('patterns-pane').hidden")
        self.assertTrue(self.page.evaluate("document.getElementById('primary-shell').collapsed"))
        self.page.evaluate("document.getElementById('filters-action').setFocus()")
        self.page.keyboard.press("Enter")
        self.page.wait_for_function("!document.getElementById('filters-pane').hidden")
        self.assertTrue(self.page.evaluate("document.getElementById('secondary-shell').collapsed"))
        before = self.page.evaluate("document.documentElement.classList.contains('calcite-mode-dark')")
        self.page.evaluate("document.getElementById('theme-button').click()")
        after = self.page.evaluate("document.documentElement.classList.contains('calcite-mode-dark')")
        self.assertNotEqual(before, after)

    def test_analyze_groups_tools_and_preserves_collapsed_notebook_results(self):
        self.page.set_viewport_size({"width": 1280, "height": 900})
        self.page.locator("#analysis-action").click()
        analysis = self.page.locator("#analysis-pane")
        self.assertTrue(analysis.is_visible())

        group_data = self.page.locator("#analysis-pane .analysis-group").evaluate_all(
            """groups => groups.map(group => ({
              label: group.querySelector("h2")?.textContent,
              labelledBy: group.getAttribute("aria-labelledby"),
              headingId: group.querySelector("h2")?.id,
              nestedBlocks: group.querySelectorAll("calcite-block calcite-block").length
            }))"""
        )
        self.assertEqual([group["label"] for group in group_data], [
            "Spatial analysis",
            "Time patterns and comparisons",
            "Counts and group summaries",
            "Experimental spatial-temporal methods",
        ])
        self.assertTrue(all(group["labelledBy"] == group["headingId"] for group in group_data))
        self.assertTrue(all(group["nestedBlocks"] == 0 for group in group_data))
        blocks = analysis.locator("calcite-block")
        self.assertEqual(blocks.count(), 14)
        self.assertTrue(blocks.evaluate_all(
            "elements => elements.every(element => element.collapsible && !element.expanded)"))

        required_ids = [
            "hull-run", "hull-clear", "synthetic-grid-run", "synthetic-series-run", "before-after-run", "grouped-before-after-run", "daily-trend-run",
            "local-temporal-run", "temporal-run", "aoristic-run",
            "local-statistics-run", "frequency-run", "statistics-run",
            "concentration-run", "near-repeat-run",
        ]
        for control_id in required_ids:
            with self.subTest(control_id=control_id):
                self.assertEqual(self.page.locator(f"#{control_id}").count(), 1)

        block = self.page.locator(
            '#analysis-pane calcite-block[heading="Temporal profile (synthetic Notebook)"]')
        self.assertFalse(block.evaluate("(element) => element.expanded"))
        results = self.page.locator("#temporal-summary")
        results.evaluate("(element) => element.textContent = 'Completed result stays in place'")
        self.page.get_by_role(
            "button", name="Temporal profile (synthetic Notebook)", exact=True
        ).focus()
        self.page.keyboard.press("Enter")
        self.assertTrue(block.evaluate("(element) => element.expanded"))
        self.page.keyboard.press("Enter")
        self.assertFalse(block.evaluate("(element) => element.expanded"))
        self.assertEqual(results.text_content(), "Completed result stays in place")

        self.page.locator("#patterns-action").click()
        self.page.locator("#analysis-action").click()
        self.assertEqual(results.text_content(), "Completed result stays in place")
        self.assertFalse(block.evaluate("(element) => element.expanded"))
        self.assertTrue(results.evaluate("(element) => element.isConnected"))

        dark_color = self.page.locator(".analysis-group > h2").first.evaluate(
            "(element) => getComputedStyle(element).color")
        self.page.locator("#theme-button").click()
        light_color = self.page.locator(".analysis-group > h2").first.evaluate(
            "(element) => getComputedStyle(element).color")
        self.assertNotEqual(dark_color, light_color)

    def test_analysis_navigation_works_with_keyboard_on_narrow_screen(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.wait_for_function(
            "document.getElementById('primary-shell').displayMode === 'overlay'")
        for action, pane, control, shell, other in (
            ("patterns-action", "patterns-pane", "crime-chart", "secondary-shell", "primary-shell"),
            ("analysis-action", "analysis-pane", "temporal-run", "primary-shell", "secondary-shell"),
            ("narrative-action", "narrative-pane", "narrative-include", "primary-shell", "secondary-shell"),
            ("report-action", "report-pane", "export-pdf", "secondary-shell", "primary-shell"),
        ):
            with self.subTest(pane=pane):
                self.page.evaluate("(id) => document.getElementById(id).setFocus()", action)
                self.page.keyboard.press("Enter")
                self.page.wait_for_function(
                    "(id) => !document.getElementById(id).hidden", arg=pane)
                self.assertTrue(self.page.evaluate("(id) => document.getElementById(id).collapsed", other))
                self.assertEqual(self.page.locator(f"#{pane} #{control}").count(), 1)
                self.assertTrue(self.page.evaluate("(id) => document.getElementById(id).active", action))
                self.assertEqual(self.page.evaluate("""(id) => [...document.getElementById(id)
                    .querySelectorAll(':scope > calcite-panel:not([hidden])')].length""", shell), 1)
                if pane == "analysis-pane":
                    block = self.page.locator(
                        '#analysis-pane calcite-block[heading="Temporal profile (synthetic Notebook)"]')
                    self.assertFalse(block.evaluate("(element) => element.expanded"))
                    self.page.get_by_role(
                        "button", name="Temporal profile (synthetic Notebook)", exact=True
                    ).focus()
                    self.page.keyboard.press("Enter")
                    self.assertTrue(block.evaluate("(element) => element.expanded"))
                self.page.evaluate("(id) => document.querySelector(`#${id} .close-pane`).setFocus()", pane)
                self.page.keyboard.press("Enter")
                self.page.wait_for_function(
                    "(id) => document.getElementById(id).collapsed", arg=shell)
                self.assertEqual(self.page.evaluate("document.activeElement.id"), action)

    def test_synthetic_publishing_checks_results_and_private_item_access(self):
        for scenario in ("success", "partial", "shared", "count", "definition", "http", "untrusted", "wrong-service"):
            with self.subTest(scenario=scenario):
                result = self.page.evaluate("""async scenario => {
                  testFoundation.signIn();
                  const original = window.fetch;
                  let submitted = 0;
                  let calls = [];
                  window.fetch = async (url, options) => {
                    calls.push(url);
                    let value;
                    if (url.endsWith('/createService')) {
                      value = {success: true, itemId: 'mock-item',
                        encodedServiceURL: scenario === 'untrusted'
                          ? 'https://other.example.test/arcgis/rest/services/mock/FeatureServer'
                          : 'https://services.arcgis.com/arcgis/rest/services/mock/FeatureServer'};
                    } else if (url.endsWith('/addToDefinition')) {
                      value = {success: scenario !== 'definition'};
                    } else if (url.endsWith('/addFeatures')) {
                      submitted = JSON.parse(options.body.get('features')).length;
                      value = {addResults: Array.from({length: submitted},
                        (_, index) => ({success: scenario !== 'partial' || index !== 0}))};
                    } else if (url.endsWith('/content/items/mock-item?f=json')) {
                      if (options.headers?.Authorization !== 'Bearer test-token') throw new Error('Missing authorization header');
                      value = {id: 'mock-item', type: 'Feature Service', owner: 'test',
                        url: scenario === 'wrong-service'
                          ? 'https://services.arcgis.com/arcgis/rest/services/wrong/FeatureServer'
                          : 'https://services.arcgis.com/arcgis/rest/services/mock/FeatureServer',
                        access: scenario === 'shared' ? 'org' : 'private'};
                    } else if (url.endsWith('/query')) {
                      value = {count: scenario === 'count' ? submitted - 1 : submitted};
                    } else { throw new Error('Unexpected mocked URL'); }
                    return {ok: scenario !== 'http', status: 500, async json() { return value; }};
                  };
                  try { await testFoundation.publishSyntheticLayer(); }
                  finally { window.fetch = original; }
                  return {status: document.getElementById('publish-status').textContent,
                    alert: document.getElementById('alert-message').textContent,
                    itemId: document.getElementById('item-id').value,
                    disabled: document.getElementById('publish-synthetic').disabled, calls};
                }""", scenario)
                self.assertFalse(result["disabled"])
                if scenario == "success":
                    self.assertIn("private item access", result["status"])
                    self.assertEqual(result["itemId"], "mock-item")
                    self.assertTrue(result["calls"][-1].endswith("/query"))
                else:
                    self.assertIn("failed", result["status"])
                    self.assertNotIn("verified", result["status"])
                    if scenario != "http":
                        self.assertIn("mock-item", result["status"])

    def test_synthetic_publishing_stops_after_signout(self):
        result = self.page.evaluate("""async () => {
          testFoundation.signIn();
          testFoundation.stubIdentity();
          const original = window.fetch;
          let calls = [];
          let release;
          let started;
          const waiting = new Promise(resolve => { started = resolve; });
          window.fetch = async url => {
            calls.push(url);
            if (url.endsWith('/createService')) return {ok: true, async json() {
              return {success: true, itemId: 'mock-item',
                encodedServiceURL: 'https://services.arcgis.com/arcgis/rest/services/mock/FeatureServer'};
            }};
            if (url.endsWith('/addToDefinition')) {
              started();
              await new Promise(resolve => { release = resolve; });
              return {ok: true, async json() { return {success: true}; }};
            }
            throw new Error('Publishing continued after sign-out');
          };
          try {
            const publishing = testFoundation.publishSyntheticLayer();
            await waiting;
            await testFoundation.signOut();
            release();
            await publishing;
          } finally { window.fetch = original; }
          return {calls, status: document.getElementById('publish-status').textContent};
        }""")
        self.assertEqual(len(result["calls"]), 2)
        self.assertIn("mock-item", result["status"])
        self.assertIn("failed", result["status"])

    def test_missing_mapping_can_be_corrected(self):
        self.install_service('{"noDate":true}')
        result = self.page.evaluate("""async () => {
          await testFoundation.loadPortalItem();
          const invalid = crimeAnalysisDataFoundation.getSnapshot();
          for (const f of fixture) f.attributes.mystery = f.attributes.incident_date;
          const selector = document.querySelector('[data-mapping-key=incidentDate]');
          selector.value = 'mystery';
          selector.dispatchEvent(new CustomEvent('calciteSelectChange'));
          return {invalid, fixed: crimeAnalysisDataFoundation.getSnapshot(),
            disabled: document.getElementById('export-pdf').disabled};
        }""")
        self.assertEqual(result["invalid"]["status"], "error")
        self.assertEqual(result["invalid"]["records"], [])
        self.assertEqual(result["fixed"]["status"], "ready")
        self.assertFalse(result["disabled"])

    def test_failed_or_stale_load_invalidates_snapshot_and_table(self):
        for options in ('{"duplicate":true}', '{"missing":true}', '{"projected":true}', '{"invalidCoordinates":true}'):
            with self.subTest(options=options):
                self.install_service(options)
                result = self.page.evaluate("""async () => {
                  const previous = crimeAnalysisDataFoundation.getSnapshot().revision;
                  await testFoundation.loadPortalItem();
                  return {snapshot: crimeAnalysisDataFoundation.getSnapshot(), previous,
                    disabled: document.getElementById('export-pdf').disabled,
                    layer: !!document.getElementById('working-feature-table').layer};
                }""")
                self.assertEqual(result["snapshot"]["status"], "error")
                self.assertGreater(result["snapshot"]["revision"], result["previous"])
                self.assertEqual(result["snapshot"]["records"], [])
                self.assertTrue(result["disabled"])
                self.assertFalse(result["layer"])

    def test_mapping_exact_priority_and_incompatible_fields(self):
        result = self.page.evaluate("""() => testFoundation.autoMapFields([
          {name:'date_extra',type:'date'}, {name:'incident_date',type:'date'},
          {name:'event_date',type:'date'}, {name:'incident_id',type:'date'},
          {name:'moose',type:'string'}])""")
        self.assertEqual(result["mappings"]["incidentDate"], "incident_date")
        self.assertIn("Ambiguous", result["uncertainties"]["incidentDate"])
        self.assertIsNone(result["mappings"]["mo"])
        self.assertIsNone(result["mappings"]["incidentId"])

    def test_grid_concentration_reports_the_cell_center(self):
        patterns = self.page.evaluate("""() => {
          testFoundation.updateChartsAndPatterns([
            {latitude: 41.891, longitude: -87.641, incident_date: '', crime_type: '', district: ''}
          ]);
          const chicago = document.getElementById('pattern-list').textContent;
          testFoundation.updateChartsAndPatterns([
            {latitude: 90, longitude: 180, incident_date: '', crime_type: '', district: ''}
          ]);
          return {chicago, boundary: document.getElementById('pattern-list').textContent};
        }""")
        self.assertIn("0.02-degree latitude/longitude cell centered near 41.89, -87.65", patterns["chicago"])
        self.assertIn("not a statistical hot spot", patterns["chicago"])
        self.assertIn("cell centered near 89.99, 179.99", patterns["boundary"])

    def test_missing_portal_counts_are_not_converted_to_zero(self):
        result = self.page.evaluate("""async () => {
          const feature = {attributes: {OID: 8, victims: 0, suspects: null},
            geometry: {x: -87, y: 41}};
          const record = crimeAnalysisDataFoundation.getSnapshot().records[0];
          const layer = testFoundation.createSyntheticFeatureLayer([
            {...record, incident_date: '', victim_count: null, suspect_count: 0}
          ]);
          const stored = (await layer.queryFeatures({where: '1=1', outFields: ['*']}))
            .features[0].attributes;
          return {
            unmapped: testFoundation.normalizePortalFeature(feature, {}, 0, 'OID'),
            mapped: testFoundation.normalizePortalFeature(feature,
              {victimCount: 'victims', suspectCount: 'suspects'}, 0, 'OID'),
            absent: testFoundation.normalizePortalFeature(feature,
              {victimCount: 'absent'}, 0, 'OID'),
            stored: {victim: stored.victim_count, suspect: stored.suspect_count,
              date: stored.incident_date}
          };
        }""")
        self.assertIsNone(result["unmapped"]["victim_count"])
        self.assertIsNone(result["unmapped"]["suspect_count"])
        self.assertEqual(result["mapped"]["victim_count"], 0)
        self.assertIsNone(result["mapped"]["suspect_count"])
        self.assertIsNone(result["absent"]["victim_count"])
        self.assertEqual(result["stored"], {"victim": None, "suspect": 0, "date": None})

    def test_loading_event_and_stale_query_on_source_switch(self):
        self.install_service('{"delay":150}')
        result = self.page.evaluate("""async () => {
          const before = crimeAnalysisDataFoundation.getSnapshot();
          const pending = testFoundation.loadPortalItem();
          const during = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('use-synthetic').click();
          const switched = crimeAnalysisDataFoundation.getSnapshot();
          await pending;
          return {before, during, switched, after: crimeAnalysisDataFoundation.getSnapshot(), events};
        }""")
        self.assertEqual(result["during"]["status"], "loading")
        self.assertEqual(result["during"]["records"], [])
        self.assertGreater(result["during"]["revision"], result["before"]["revision"])
        self.assertEqual(result["after"]["source"], "synthetic")
        self.assertEqual(result["after"]["revision"], result["switched"]["revision"])
        self.assertGreaterEqual(result["events"], 3)

    def test_report_and_snapshot_ignore_unapplied_filter_edits(self):
        result = self.page.evaluate("""() => {
          const before = crimeAnalysisDataFoundation.getSnapshot();
          document.getElementById('start-date').value = '2000-01-01';
          document.getElementById('text-filter').value = 'unapplied text';
          let html = '';
          const original = window.open;
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          window.open = original;
          return {before, after: crimeAnalysisDataFoundation.getSnapshot(), html};
        }""")
        self.assertEqual(result["before"], result["after"])
        self.assertIn(result["before"]["filters"]["start"], result["html"])
        self.assertNotIn("2000-01-01", result["html"])
        self.assertNotIn("unapplied text", result["html"])

    def test_report_contains_applied_filters_and_portal_identity(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          document.getElementById('text-filter').value = '<other>';
          await testFoundation.loadPortalItem();
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('text-filter').value = 'unapplied text';
          document.getElementById('export-pdf').click();
          return html;
        }""")
        self.assertIn("&lt;other&gt;", result)
        self.assertIn("<strong>Item ID:</strong> mock", result)
        self.assertIn("<strong>Sublayer:</strong> 0", result)
        self.assertNotIn("unapplied text", result)

    def test_selected_incident_reports_require_a_bounded_current_selection(self):
        result = self.page.evaluate("""() => {
          const defaultType = document.getElementById('report-type').value;
          document.getElementById('report-type').value = 'incidents';
          let opens = 0;
          let html = '';
          window.open = () => {
            opens++;
            return {document: {write(value){ html = value; }, close(){}}};
          };
          document.getElementById('export-pdf').click();
          const empty = document.getElementById('alert-message').textContent;
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
          document.getElementById('apply-filter').click();
          const records = crimeAnalysisDataFoundation.getSnapshot().records;
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.removeAll(); ids.addMany(records.slice(0, 101).map(record => record.OBJECTID));
          document.getElementById('export-pdf').click();
          const tooMany = document.getElementById('alert-message').textContent;
          ids.removeAll(); ids.add(99999999);
          document.getElementById('export-pdf').click();
          const stale = document.getElementById('alert-message').textContent;
          ids.removeAll(); ids.addMany(records.slice(0, 100).map(record => record.OBJECTID));
          document.getElementById('export-pdf').click();
          const count = new DOMParser().parseFromString(html, 'text/html')
            .querySelectorAll('.incident-summary').length;
          return {defaultType, empty, tooMany, stale, opens, count};
        }""")
        self.assertEqual(result["defaultType"], "patterns")
        self.assertIn("Select 1 to 100 incidents", result["empty"])
        self.assertIn("Select 1 to 100 incidents", result["tooMany"])
        self.assertIn("could not be verified", result["stale"])
        self.assertEqual(result["opens"], 1)
        self.assertEqual(result["count"], 100)

    def test_selected_incident_reports_include_only_selected_records_and_safe_headings(self):
        result = self.page.evaluate("""() => {
          const snapshot = crimeAnalysisDataFoundation.getSnapshot();
          const selected = snapshot.records.slice(0, 2);
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.removeAll(); ids.addMany(selected.map(record => record.OBJECTID));
          document.getElementById('report-type').value = 'incidents';
          document.getElementById('report-agency').value = '<img src=x>';
          document.getElementById('report-analyst').value = 'Analyst One';
          document.getElementById('report-banner').value = 'Internal use';
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const doc = new DOMParser().parseFromString(html, 'text/html');
          const articles = [...doc.querySelectorAll('.incident-summary')].map(article =>
            Object.fromEntries([...article.querySelectorAll(':scope > table > tbody > tr')].map(row =>
              [row.querySelector('th').textContent, row.querySelector('td').textContent])));
          return {selected, articles, text: doc.body.textContent, images: doc.querySelectorAll('img').length};
        }""")
        self.assertEqual(len(result["articles"]), 2)
        for record, article in zip(result["selected"], result["articles"]):
            self.assertEqual(article["Incident ID"], record["incident_id"])
            self.assertEqual(article["Working-set ID"], str(record["OBJECTID"]))
            self.assertEqual(article["Incident timestamp (UTC)"], record["incident_date"])
        self.assertIn("Selected Incident Summaries (partial)", result["text"])
        self.assertIn("maps, photos", result["text"])
        self.assertIn("<img src=x>", result["text"])
        self.assertIn("Analyst One", result["text"])
        self.assertIn("Internal use", result["text"])
        self.assertEqual(result["images"], 0)

    def test_incident_report_selection_is_cleared_after_filter_change(self):
        result = self.page.evaluate("""() => {
          const record = crimeAnalysisDataFoundation.getSnapshot().records[0];
          const ids = document.getElementById('working-feature-table').highlightIds;
          ids.removeAll(); ids.add(record.OBJECTID);
          document.getElementById('report-type').value = 'incidents';
          document.getElementById('text-filter').value = record.incident_id;
          document.getElementById('apply-filter').click();
          let opens = 0;
          window.open = () => { opens++; };
          document.getElementById('export-pdf').click();
          return {selection: ids.toArray(), message: document.getElementById('alert-message').textContent, opens};
        }""")
        self.assertEqual(result["selection"], [])
        self.assertIn("Select 1 to 100 incidents", result["message"])
        self.assertEqual(result["opens"], 0)

    def test_selected_portal_report_preserves_missing_counts_and_escapes_values(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const Service = window.mockServiceClass;
          window.mockServiceClass = class extends Service {
            constructor() {
              super();
              this.fields.push({name: 'victim_count', type: 'integer'},
                {name: 'suspect_count', type: 'integer'});
            }
            async queryObjectIds() { return [701, 5, 4, 3, 2]; }
          };
          window.fixture[0].attributes.OID = 701;
          window.fixture[0].attributes.case_number = '<img src=x onerror=alert(1)>';
          window.fixture[0].attributes.victim_count = null;
          window.fixture[0].attributes.suspect_count = 0;
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        result = self.page.evaluate("""() => {
          const ids = document.getElementById('working-feature-table').highlightIds;
          const record = crimeAnalysisDataFoundation.getSnapshot().records
            .find(item => item.source_object_id === 701);
          ids.removeAll(); ids.add(record.OBJECTID);
          document.getElementById('report-type').value = 'incidents';
          let html = '';
          window.open = () => ({document: {write: value => {html = value;}, close(){}}});
          document.getElementById('export-pdf').click();
          const doc = new DOMParser().parseFromString(html, 'text/html');
          const rows = Object.fromEntries([...doc.querySelectorAll('.incident-summary > table tbody tr')].map(row =>
            [row.querySelector('th').textContent, row.querySelector('td').textContent]));
          return {rows, text: doc.body.textContent, images: doc.querySelectorAll('img').length};
        }""")
        self.assertEqual(result["rows"]["Incident ID"], "<img src=x onerror=alert(1)>")
        self.assertEqual(result["rows"]["Source object ID"], "701")
        self.assertEqual(result["rows"]["Victim count"], "Not available")
        self.assertEqual(result["rows"]["Suspect count"], "0")
        self.assertIn("Item ID:", result["text"])
        self.assertEqual(result["images"], 0)

    def test_incident_report_location_matches_use_only_the_applied_scope(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const Service = window.mockServiceClass;
          window.mockServiceClass = class extends Service {
            constructor() { super(); this.fields.push({name: 'location', type: 'string'}); }
            async queryObjectIds() { return window.fixture.map(feature => feature.attributes.OID); }
            async queryFeatureCount() { return window.fixture.length; }
          };
          const template = window.fixture[0];
          window.fixture = Array.from({length: 15}, (_, index) => ({
            ...template,
            attributes: {...template.attributes, OID: index + 1,
              case_number: index === 1 ? '<img src=x>' : `CASE-${index + 1}`,
              crime_type: index % 2 ? 'OTHER' : '__proto__',
              location: index < 13 ? (index % 2 ? ' 123  MAIN St ' : '123 main st') :
                index === 13 ? '   ' : 'different'
            }
          }));
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        result = self.page.evaluate("""() => {
          const table = document.getElementById('working-feature-table');
          const selectSources = sources => {
            const records = crimeAnalysisDataFoundation.getSnapshot().records;
            table.highlightIds.removeAll();
            table.highlightIds.addMany(sources.map(source =>
              records.find(record => record.source_object_id === source).OBJECTID));
          };
          const report = () => {
            let html = '';
            window.open = () => ({document: {write: value => {html = value;}, close(){}}});
            document.getElementById('export-pdf').click();
            return new DOMParser().parseFromString(html, 'text/html');
          };
          document.getElementById('report-type').value = 'incidents';
          selectSources([1, 14, 15]);
          const doc = report();
          const sections = [...doc.querySelectorAll('.matching-location')];
          const initial = sections.map(section => ({
            text: section.textContent,
            sources: [...section.querySelectorAll('tbody tr')].map(row => row.cells[2].textContent)
          }));
          document.getElementById('crime-filter').value = 'OTHER';
          document.getElementById('apply-filter').click();
          selectSources([2]);
          const filtered = report().querySelector('.matching-location').textContent;
          return {initial, filtered, images: doc.querySelectorAll('img').length};
        }""")
        self.assertIn("12 other applied records", result["initial"][0]["text"])
        self.assertIn("Showing 10", result["initial"][0]["text"])
        self.assertEqual(result["initial"][0]["sources"], [str(value) for value in range(2, 12)])
        self.assertIn("<img src=x>", result["initial"][0]["text"])
        self.assertIn("does not verify an address", result["initial"][0]["text"])
        self.assertIn("Location text is unavailable", result["initial"][1]["text"])
        self.assertIn("0 other applied records", result["initial"][2]["text"])
        self.assertIn("5 other applied records", result["filtered"])
        self.assertEqual(result["images"], 0)

    def test_partial_location_profile_uses_applied_portal_rows_and_escapes_text(self):
        self.install_service_with_client_layer()
        self.page.evaluate("""() => {
          const Service = window.mockServiceClass;
          window.mockServiceClass = class extends Service {
            constructor() {
              super();
              this.fields.push({name:'location', type:'string'}, {name:'offense', type:'string'});
            }
            async queryObjectIds() { return fixture.map(feature => feature.attributes.OID); }
            async queryFeatureCount() { return fixture.length; }
          };
          const template = fixture[0];
          const locations = ['<img src=x>', ' <IMG  SRC=X> ', '<img src=x>',
            'Other', 'other', 'OTHER', 'third', 'third', ' '];
          fixture = locations.map((location, index) => ({
            ...template, attributes: {...template.attributes, OID:index + 1, location,
              offense:index === 0 ? '<script>alert(1)</script>' : 'Theft',
              crime_type:[0,2,3,4,5].includes(index) ? 'A' : 'B',
              incident_date:index === 2 ? null :
                Date.parse(index === 0 ? '2024-01-01T22:15:00Z' :
                  index === 1 ? '2024-01-02T02:15:00Z' : '2024-01-01T12:00:00Z')}
          }));
          document.getElementById('start-date').value = '';
          document.getElementById('end-date').value = '';
        }""")
        self.page.evaluate("window.testFoundation.loadPortalItem()")
        self.page.wait_for_function("crimeAnalysisDataFoundation.getSnapshot().source === 'portal'")
        result = self.page.evaluate("""() => {
          const option = document.getElementById('report-location-option');
          const input = document.getElementById('report-location-text');
          document.getElementById('report-type').value = 'location-text-profile';
          input.value = '<img src=x>';
          let html = '', opens = 0;
          window.open = () => {
            opens++;
            return {document:{write: value => {html = value;}, close(){}}};
          };
          const report = () => {
            document.getElementById('export-pdf').click();
            const doc = new DOMParser().parseFromString(html, 'text/html');
            const tables = [...doc.querySelectorAll('.location-profile-table')];
            return {text:doc.body.textContent, images:doc.querySelectorAll('img,svg').length,
              hours:Object.fromEntries([...tables[0].querySelectorAll('tbody tr')].map(
                row => [row.cells[0].textContent, Number(row.cells[1].textContent)])),
              offenses:[...tables[1].querySelectorAll('tbody tr')].map(
                row => [row.cells[0].textContent, Number(row.cells[1].textContent)])};
          };
          document.getElementById('text-filter').value = 'unapplied text';
          const initial = report();
          document.getElementById('text-filter').value = '';
          document.getElementById('crime-filter').value = 'A';
          document.getElementById('apply-filter').click();
          const filtered = report();
          input.value = 'not present';
          document.getElementById('export-pdf').click();
          const noMatch = document.getElementById('alert-message').textContent;
          input.value = ' ';
          document.getElementById('export-pdf').click();
          const blank = document.getElementById('alert-message').textContent;
          return {enabled:!option.disabled, initial, filtered, noMatch, blank, opens};
        }""")
        self.assertTrue(result["enabled"])
        initial = result["initial"]
        self.assertIn("Location Text Profile (partial)", initial["text"])
        self.assertIn("3 of 8 nonblank location-text records match (37.50%", initial["text"])
        self.assertIn("Rank: 1 of 3 distinct text groups; 2 groups have", initial["text"])
        self.assertIn("2 valid, 1 missing or blank, 0 invalid", initial["text"])
        self.assertIn("not a verified address", initial["text"])
        self.assertIn("Item ID: mock", initial["text"])
        self.assertNotIn("unapplied text", initial["text"])
        self.assertEqual(initial["hours"]["22:00"], 1)
        self.assertEqual(initial["hours"]["02:00"], 1)
        self.assertEqual(sum(initial["hours"].values()), 2)
        self.assertIn(["<script>alert(1)</script>", 1], initial["offenses"])
        self.assertEqual(initial["images"], 0)
        self.assertIn("2 of 5 nonblank location-text records match (40.00%", result["filtered"]["text"])
        self.assertIn("Rank: 2 of 2 distinct text groups; 1 group has", result["filtered"]["text"])
        self.assertEqual(sum(result["filtered"]["hours"].values()), 1)
        self.assertIn("No applied records match", result["noMatch"])
        self.assertIn("nonblank", result["blank"])
        self.assertEqual(result["opens"], 2)

    def test_signout_invalidates_and_restores_synthetic(self):
        self.install_service()
        result = self.page.evaluate("""async () => {
          await testFoundation.loadPortalItem();
          const before = crimeAnalysisDataFoundation.getSnapshot();
          const states = [];
          document.addEventListener('working-set-changed', () => states.push(crimeAnalysisDataFoundation.getSnapshot()));
          testFoundation.stubIdentity();
          await testFoundation.signOut();
          return {before, states, after: crimeAnalysisDataFoundation.getSnapshot()};
        }""")
        self.assertEqual(result["states"][0]["status"], "loading")
        self.assertEqual(result["states"][0]["records"], [])
        self.assertGreater(result["states"][0]["revision"], result["before"]["revision"])
        self.assertEqual(result["after"]["source"], "synthetic")
        self.assertEqual(result["after"]["status"], "ready")

    def test_feature_table_selection_drives_details_and_map_selection_drives_table(self):
        self.page.wait_for_function(
            "document.getElementById('working-feature-table').highlightIds != null", timeout=30000)
        result = self.page.evaluate("""async () => {
          const table = document.getElementById('working-feature-table');
          await table.layer.load();
          const feature = (await table.layer.queryFeatures({where:'1=1', outFields:['*'], num:1})).features[0];
          const id = feature.getObjectId();
          table.highlightIds.add(id);
          await new Promise(resolve => setTimeout(resolve, 300));
          const details = document.getElementById('selected-features').features || [];
          table.highlightIds.removeAll();
          await new Promise(resolve => setTimeout(resolve, 300));
          feature.layer = table.layer;
          testFoundation.mockMap({fetchPopupFeatures: async () => (async function* () { yield feature; })()});
          await testFoundation.selectMapFeatures({detail:{screenPoint:{x:1,y:1},pointerType:'mouse'}});
          testFoundation.mockMap(null);
          return {id, detailIds: details.map(f => f.getObjectId()), tableIds: table.highlightIds.toArray(),
            layerMatches: feature.layer === table.layer, aggregate: feature.isAggregate,
            activeMatches: feature.layer === testFoundation.activeLayer(),
            activeTool: document.getElementById('map-sketch').activeTool,
            status: document.getElementById('feature-status').textContent};
        }""")
        self.assertIn(result["id"], result["detailIds"])
        self.assertIn(result["id"], result["tableIds"], str(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
