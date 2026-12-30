import http.server
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        files = {
            "/": ("text/html", b"<!doctype html><title>Local regex test</title>"),
            "/local-regex-search.js": ("text/javascript", (ROOT / "local-regex-search.js").read_bytes()),
            "/local-regex-worker.js": ("text/javascript", (ROOT / "local-regex-worker.js").read_bytes()),
        }
        if self.path not in files:
            self.send_error(404)
            return
        content_type, body = files[self.path]
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


class LocalRegexSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True,
            executable_path=str(CHROME) if CHROME.is_file() else None,
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                  "--proxy-server=http://127.0.0.1:9"],
        )
        cls.context = cls.browser.new_context(service_workers="block")
        origin = f"http://127.0.0.1:{cls.server.server_port}"
        cls.context.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(origin + "/") else route.abort())
        cls.page = cls.context.new_page()
        cls.page.goto(origin + "/")
        cls.page.evaluate("""async () => {
          window.search = (await import('/local-regex-search.js')).startLocalRegexSearch;
        }""")

    @classmethod
    def tearDownClass(cls):
        cls.context.close()
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def evaluate(self, script):
        return self.page.evaluate(script)

    def test_unicode_case_metadata_missing_and_order(self):
        result = self.evaluate(r"""async () => {
          const snapshot = {status:'ready', incomplete:false, revision:17, records:[
            {OBJECTID:44, incident_id:'same', source_object_id:0, mo:'SECRET café ☃'},
            {OBJECTID:2, incident_id:'same', source_object_id:'source-2', mo:'CAFÉ ☃'},
            {OBJECTID:9, mo:null}, {OBJECTID:3}, {OBJECTID:4, mo:' \t\u00a0'},
            {OBJECTID:7, mo:'different'}]};
          const a = await search(snapshot, 'café\\s+☃', true).promise;
          const b = await search(snapshot, 'café\\s+☃', false).promise;
          const c = await search(snapshot, '^ ', false).promise;
          return {a, b, c};
        }""")
        a = result["a"]
        self.assertEqual((a["revision"], a["total_records"], a["valid_count"],
                          a["missing_count"], a["matched_record_count"]), (17, 6, 3, 3, 2))
        self.assertEqual(a["matched_working_set_ids"], [44, 2])
        self.assertEqual(result["b"]["matched_working_set_ids"], [44])
        self.assertEqual(result["c"]["matched_working_set_ids"], [])
        self.assertEqual(a["records"], [
            {"OBJECTID": 44, "incident_id": "same", "source_object_id": 0, "missing_text": False},
            {"OBJECTID": 2, "incident_id": "same", "source_object_id": "source-2", "missing_text": False},
            {"OBJECTID": 9, "incident_id": None, "source_object_id": None, "missing_text": True},
            {"OBJECTID": 3, "incident_id": None, "source_object_id": None, "missing_text": True},
            {"OBJECTID": 4, "incident_id": None, "source_object_id": None, "missing_text": True},
            {"OBJECTID": 7, "incident_id": None, "source_object_id": None, "missing_text": False},
        ])
        self.assertNotIn("SECRET", str(result))
        self.assertNotIn("'mo'", str(result))

    def test_invalid_inputs_fail_without_results(self):
        errors = self.evaluate(r"""async () => {
          const good = {status:'ready', incomplete:false, revision:1, records:[{OBJECTID:1, mo:'abc'}]};
          const cases = [
            [null,'a',false], [{...good,status:'loading'},'a',false],
            [{...good,incomplete:true},'a',false], [{...good,incomplete:undefined},'a',false],
            [{...good,revision:-1},'a',false], [{...good,revision:1.5},'a',false],
            [{...good,revision:Number.MAX_SAFE_INTEGER+1},'a',false],
            [{...good,records:null},'a',false], [{...good,records:[null]},'a',false],
            [{...good,records:new Array(1)},'a',false],
            [{...good,records:[{OBJECTID:0}]},'a',false],
            [{...good,records:[{OBJECTID:'1'}]},'a',false],
            [{...good,records:[{OBJECTID:Number.MAX_SAFE_INTEGER+1}]},'a',false],
            [{...good,records:[{OBJECTID:1},{OBJECTID:1}]},'a',false],
            [{...good,records:[{OBJECTID:1,mo:1}]},'a',false],
            [{...good,records:[{OBJECTID:1,incident_id:1}]},'a',false],
            [{...good,records:[{OBJECTID:1,source_object_id:''}]},'a',false],
            [{...good,records:[{OBJECTID:1,source_object_id:1.5}]},'a',false],
            [{...good,records:[{OBJECTID:1,source_object_id:{}}]},'a',false],
            [good,'',false], [good,1,false], [good,'a',0], [good,'a',undefined],
            [good,'[',false], [good,'\\p{BadProperty}',false],
            [good,'a'.repeat(101),false],
            [{...good,records:Array.from({length:5001},(_,i)=>({OBJECTID:i+1}))},'a',false],
            [{...good,records:[{OBJECTID:1,mo:'x'.repeat(50001)}]},'a',false],
            [{...good,records:[{OBJECTID:1,incident_id:'x'.repeat(257)}]},'a',false],
            [{...good,records:[{OBJECTID:1,source_object_id:'x'.repeat(257)}]},'a',false],
            [{...good,records:[...Array.from({length:8},(_,i)=>({OBJECTID:i+1,mo:' '.repeat(50000)})),
              {OBJECTID:9,mo:' '}]},'a',false]
          ];
          return await Promise.all(cases.map(async args => {
            try { await search(...args).promise; return null; }
            catch (e) { return e.message; }
          }));
        }""")
        self.assertTrue(all(errors), errors)
        self.assertIn("Invalid regular expression", errors[23])
        self.assertIn("Invalid regular expression", errors[24])

    def test_inclusive_limits_utf16_and_no_trimming(self):
        result = self.evaluate("""async () => {
          const snap = records => ({status:'ready', incomplete:false, revision:0, records});
          const full = await search(snap(Array.from({length:8},(_,i)=>({
            OBJECTID:i+1, mo:' '.repeat(50000), incident_id:'i'.repeat(256),
            source_object_id:'s'.repeat(256)}))), 'x'.repeat(100), false).promise;
          const many = await search(snap(Array.from({length:5000},(_,i)=>({OBJECTID:i+1}))),
            'x', false).promise;
          const spaces = await search(snap([{OBJECTID:1,mo:' a '},{OBJECTID:2,mo:'a'}]),
            ' a ', false).promise;
          const unicode = await search(snap([{OBJECTID:1,mo:'😀'}]), '😀'.repeat(50), false).promise;
          const empty = await search(snap([]), 'x', false).promise;
          let tooLong;
          try { await search(snap([]), '😀'.repeat(51), false).promise; }
          catch (e) { tooLong = e.message; }
          return [full.missing_count, many.total_records, spaces.matched_working_set_ids,
            unicode.matched_working_set_ids, tooLong, empty.total_records, empty.records];
        }""")
        self.assertEqual(result[:4], [8, 5000, [1], []])
        self.assertIn("100", result[4])
        self.assertEqual(result[5:], [0, []])

    def test_timeout_and_cancel_keep_ui_responsive_and_allow_later_search(self):
        result = self.evaluate("""async () => {
          const snapshot = {status:'ready', incomplete:false, revision:3,
            records:[{OBJECTID:5,mo:'a'.repeat(40000)+'!'}]};
          let ticks = 0;
          const heartbeat = setInterval(() => ticks++, 25);
          const start = performance.now();
          let timeout;
          try { await search(snapshot, '(a+)+$', false).promise; }
          catch (e) { timeout = {name:e.name, message:e.message, elapsed:performance.now()-start}; }
          const ticksAtTimeout = ticks;
          const pending = search(snapshot, '(a+)+$', false);
          let cancelAt;
          setTimeout(() => { cancelAt = performance.now(); pending.cancel(); }, 100);
          let cancelled;
          try { await pending.promise; }
          catch (e) { cancelled = {name:e.name, message:e.message, delay:performance.now()-cancelAt}; }
          const ticksAfterCancel = ticks;
          const later = await search(snapshot, '^a+', false).promise;
          clearInterval(heartbeat);
          return {timeout, cancelled, ticksAtTimeout, ticksAfterCancel,
            ids:later.matched_working_set_ids};
        }""")
        self.assertIn("timed out", result["timeout"]["message"])
        self.assertGreaterEqual(result["timeout"]["elapsed"], 1900)
        self.assertLess(result["timeout"]["elapsed"], 5000)
        self.assertGreater(result["ticksAtTimeout"], 5)
        self.assertGreater(result["ticksAfterCancel"], result["ticksAtTimeout"])
        self.assertEqual(result["cancelled"]["name"], "AbortError")
        self.assertLess(result["cancelled"]["delay"], 500)
        self.assertEqual(result["ids"], [5])

    def test_bad_worker_replies_and_worker_errors_are_explicit(self):
        result = self.evaluate("""async () => {
          const RealWorker = window.Worker;
          const snapshot = {status:'ready', incomplete:false, revision:1, records:[{OBJECTID:1,mo:'a'}]};
          const failures = [];
          for (const kind of ['scope','text','error','messageerror']) {
            window.Worker = class {
              postMessage() {
                queueMicrotask(() => {
                  if (kind === 'error') { this.onerror({preventDefault(){}}); return; }
                  if (kind === 'messageerror') { this.onmessageerror(); return; }
                  const record = {OBJECTID:1, incident_id:null, source_object_id:null, missing_text:false};
                  if (kind === 'text') record.mo = 'a';
                  this.onmessage({data:{type:'result',result:{
                    revision:1,total_records:1,valid_count:1,missing_count:0,
                    matched_record_count:1,matched_working_set_ids:[kind === 'scope' ? 2 : 1],
                    records:[record]}}});
                });
              }
              terminate() {}
            };
            try { await search(snapshot, 'a', false).promise; failures.push(null); }
            catch (e) { failures.push(e.message); }
          }
          window.Worker = RealWorker;
          return failures;
        }""")
        self.assertTrue(all(result), result)
        self.assertIn("Malformed", result[0])
        self.assertIn("Malformed", result[1])
        self.assertIn("failed", result[2])
        self.assertIn("unreadable", result[3])


if __name__ == "__main__":
    unittest.main()
