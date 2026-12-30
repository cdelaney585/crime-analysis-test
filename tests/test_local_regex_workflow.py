import http.server
import pathlib
import threading
import unittest

from playwright.sync_api import sync_playwright


ROOT = pathlib.Path(__file__).resolve().parents[1]
CHROME = pathlib.Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        names = {"/local-regex-workflow.js", "/local-regex-search.js", "/local-regex-worker.js"}
        if self.path == "/":
            content_type, body = "text/html", b"<!doctype html><title>Local workflow test</title>"
        elif self.path in names:
            content_type, body = "text/javascript", (ROOT / self.path[1:]).read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


class LocalRegexWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(
            headless=True, executable_path=str(CHROME) if CHROME.is_file() else None,
            args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                  "--proxy-server=http://127.0.0.1:9"],
        )
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.context = self.browser.new_context(service_workers="block")
        self.context.route("**/*", lambda route: route.continue_()
                           if route.request.url.startswith(self.origin + "/") else route.abort())
        self.page = self.context.new_page()
        self.page.goto(self.origin + "/")
        self.page.evaluate("""async () => {
          window.init = (await import('/local-regex-workflow.js')).initializeLocalRegexWorkflow;
          window.setup = (records = [{OBJECTID:1, mo:'car'}]) => {
            const patternInput = document.createElement('input');
            const ignoreCaseInput = document.createElement('input');
            ignoreCaseInput.type = 'checkbox';
            const runButton = document.createElement('button');
            const cancelButton = document.createElement('button');
            const status = document.createElement('p');
            const results = document.createElement('div');
            document.body.append(patternInput, ignoreCaseInput, runButton, cancelButton, status, results);
            const state = {snapshot:{status:'ready', incomplete:false, revision:7,
              mapping:{mo:'narrative'}, records}, calls:[]};
            const controls = {patternInput,ignoreCaseInput,runButton,cancelButton,status,results};
            init({...controls, getSnapshot:()=>{
              if (state.snapshotError) throw new Error(state.snapshotError);
              return state.snapshot;
            },
              selectIncident:(id,revision,isCurrent)=>{
                state.calls.push({id,revision,isCurrent});
                return state.select ? state.select(id,revision,isCurrent) : Promise.resolve(true);
              }});
            return {state, ...controls};
          };
          window.waitFinished = async ui => {
            const end = performance.now() + 6000;
            while (ui.runButton.disabled && performance.now() < end)
              await new Promise(resolve => setTimeout(resolve, 10));
            if (ui.runButton.disabled) throw Error('search did not finish');
          };
        }""")

    def tearDown(self):
        self.context.close()

    def test_success_safe_metadata_truncation_and_selection(self):
        result = self.page.evaluate("""async () => {
          const records = Array.from({length:202},(_,i)=>({OBJECTID:i+1,
            incident_id:i ? 'shared' : '<img src=x onerror=alert(1)>',
            source_object_id:i ? i : '<svg>', mo:'PRIVATE car'}));
          records.push({OBJECTID:203,mo:'  '});
          const ui = setup(records);
          ui.patternInput.value = 'CAR';
          ui.ignoreCaseInput.checked = true;
          ui.runButton.click();
          await waitFinished(ui);
          const before = {status:ui.status.textContent, text:ui.results.textContent,
            images:ui.results.querySelectorAll('img,svg').length,
            buttons:ui.results.querySelectorAll('button').length,
            first:ui.results.querySelector('button').textContent,
            aria:ui.results.querySelector('button').getAttribute('aria-label'),
            disabled:ui.runButton.disabled, cancelDisabled:ui.cancelButton.disabled};
          ui.results.querySelector('button').click();
          await new Promise(resolve=>setTimeout(resolve,0));
          return {...before, call:{id:ui.state.calls[0].id,revision:ui.state.calls[0].revision,
            current:ui.state.calls[0].isCurrent()}, after:ui.status.textContent};
        }""")
        self.assertIn("completed", result["status"])
        self.assertIn("203 applied records", result["text"])
        self.assertIn("1 had missing or blank text", result["text"])
        self.assertIn("202 matched", result["text"])
        self.assertIn("text-pattern matches", result["text"])
        self.assertNotIn("literal observations", result["text"])
        self.assertIn("Showing 200 of 202 links", result["text"])
        self.assertNotIn("PRIVATE", result["text"])
        self.assertEqual((result["images"], result["buttons"]), (0, 200))
        self.assertIn("<img", result["first"])
        self.assertIn("<svg>", result["aria"])
        self.assertEqual(result["call"], {"id": 1, "revision": 7, "current": True})
        self.assertEqual(result["after"], "Incident details opened.")
        self.assertFalse(result["disabled"])
        self.assertTrue(result["cancelDisabled"])

    def test_zero_matches_input_errors_and_mapping_requirements(self):
        result = self.page.evaluate("""async () => {
          const ui = setup([{OBJECTID:1,mo:'car'},{OBJECTID:2,mo:null}]);
          const output = [];
          async function run(pattern) {
            ui.patternInput.value = pattern;
            ui.runButton.click();
            await waitFinished(ui);
            output.push({status:ui.status.textContent, text:ui.results.textContent});
          }
          await run('no-match');
          await run('[');
          await run('');
          ui.state.snapshot.mapping = {};
          await run('car');
          ui.state.snapshot.mapping = {mo:'narrative'};
          ui.state.snapshot.incomplete = undefined;
          await run('car');
          ui.state.snapshot.incomplete = false;
          ui.state.snapshot.revision = -1;
          await run('car');
          return output;
        }""")
        self.assertIn("0 matched", result[0]["text"])
        self.assertIn("No matching incidents", result[0]["text"])
        for item in result[1:]:
            self.assertIn("failed", item["status"])
            self.assertEqual(item["text"], "")
        self.assertIn("Invalid regular expression", result[1]["status"])
        self.assertIn("mapped field", result[3]["status"])
        self.assertIn("complete", result[4]["status"])

    def test_explicit_cancellation_and_timeout_keep_ui_responsive(self):
        result = self.page.evaluate("""async () => {
          const ui = setup([{OBJECTID:1,mo:'a'.repeat(40000)+'!'}]);
          ui.patternInput.value = '(a+)+$';
          let ticks = 0;
          const heartbeat = setInterval(()=>ticks++,25);
          ui.runButton.click();
          const busy = {run:ui.runButton.disabled, cancel:ui.cancelButton.disabled,
            status:ui.status.textContent};
          setTimeout(()=>ui.cancelButton.click(),100);
          await waitFinished(ui);
          const cancelled = {status:ui.status.textContent, ticks};
          ui.runButton.click();
          await waitFinished(ui);
          const timedOut = {status:ui.status.textContent, ticks, text:ui.results.textContent};
          ui.patternInput.value = '^a+';
          ui.runButton.click();
          await waitFinished(ui);
          clearInterval(heartbeat);
          return {busy,cancelled,timedOut,later:ui.results.textContent};
        }""")
        self.assertTrue(result["busy"]["run"])
        self.assertFalse(result["busy"]["cancel"])
        self.assertIn("when the browser can run the timer", result["busy"]["status"])
        self.assertIn("throttling may delay", result["busy"]["status"])
        self.assertIn("cancelled", result["cancelled"]["status"])
        self.assertGreater(result["cancelled"]["ticks"], 0)
        self.assertIn("timed out", result["timedOut"]["status"])
        self.assertGreater(result["timedOut"]["ticks"], result["cancelled"]["ticks"] + 5)
        self.assertEqual(result["timedOut"]["text"], "")
        self.assertIn("1 matched", result["later"])

    def test_invalidation_terminates_pending_and_blocks_stale_results(self):
        result = self.page.evaluate("""async () => {
          const real = window.Worker;
          const workers = [];
          window.Worker = class {
            constructor(){ this.terminated = false; workers.push(this); }
            postMessage(data){ this.data = data; }
            terminate(){ this.terminated = true; }
            reply(){
              if (!this.onmessage) return;
              this.onmessage({data:{type:'result',result:{
                revision:7,total_records:1,valid_count:1,missing_count:0,
                matched_record_count:1,matched_working_set_ids:[1],
                records:[{OBJECTID:1,incident_id:null,source_object_id:null,missing_text:false}]
              }}});
            }
          };
          const ui = setup();
          ui.patternInput.value = 'car';
          ui.runButton.click();
          ui.runButton.dispatchEvent(new Event('click'));
          const doubleCount = workers.length;
          ui.patternInput.value = 'different';
          ui.patternInput.dispatchEvent(new Event('input'));
          const pattern = {terminated:workers[0].terminated, status:ui.status.textContent};
          ui.runButton.click();
          ui.ignoreCaseInput.checked = true;
          ui.ignoreCaseInput.dispatchEvent(new Event('change'));
          const caseEdit = {terminated:workers[1].terminated, status:ui.status.textContent};
          ui.runButton.click();
          document.dispatchEvent(new Event('working-set-changed'));
          const scope = {terminated:workers[2].terminated, status:ui.status.textContent};
          ui.runButton.click();
          ui.state.snapshot.revision = 8;
          workers[3].reply();
          await new Promise(resolve=>setTimeout(resolve,0));
          const silentScope = {status:ui.status.textContent,text:ui.results.textContent,
            terminated:workers[3].terminated};
          ui.state.snapshot.revision = 7;
          ui.runButton.click();
          ui.patternInput.value = 'silent edit';
          workers[4].reply();
          await new Promise(resolve=>setTimeout(resolve,0));
          const silentEdit = {status:ui.status.textContent,text:ui.results.textContent};
          window.Worker = real;
          return {doubleCount,pattern,caseEdit,scope,silentScope,silentEdit};
        }""")
        self.assertEqual(result["doubleCount"], 1)
        for key in ("pattern", "caseEdit", "scope"):
            self.assertTrue(result[key]["terminated"], result)
            self.assertIn("cancelled", result[key]["status"])
        self.assertTrue(result["silentScope"]["terminated"])
        for key in ("silentScope", "silentEdit"):
            self.assertEqual(result[key]["text"], "")
            self.assertIn("changed", result[key]["status"])

    def test_selection_is_guarded_after_edit(self):
        result = self.page.evaluate("""async () => {
          const ui = setup();
          let finish;
          ui.state.select = () => new Promise(resolve=>{finish=resolve;});
          ui.patternInput.value = 'car';
          ui.runButton.click();
          await waitFinished(ui);
          ui.results.querySelector('button').click();
          const before = ui.state.calls[0].isCurrent();
          ui.patternInput.value = 'other';
          ui.patternInput.dispatchEvent(new Event('input'));
          const after = ui.state.calls[0].isCurrent();
          finish(true);
          await new Promise(resolve=>setTimeout(resolve,0));
          return {before,after,status:ui.status.textContent,children:ui.results.children.length};
        }""")
        self.assertTrue(result["before"])
        self.assertFalse(result["after"])
        self.assertEqual(result["children"], 0)
        self.assertIn("changed", result["status"])
        self.assertNotIn("opened", result["status"])

    def test_missing_and_invalid_initializer_arguments_fail_explicitly(self):
        messages = self.page.evaluate("""() => {
          const valid = {
            getSnapshot:()=>null, selectIncident:()=>{},
            patternInput:document.createElement('input'),
            ignoreCaseInput:document.createElement('input'),
            runButton:document.createElement('button'),
            cancelButton:document.createElement('button'),
            status:document.createElement('p'), results:document.createElement('div')
          };
          const cases = [undefined,null,{}, {getSnapshot:()=>null},
            {...valid, cancelButton:null}, {...valid, patternInput:{}},
            {...valid, patternInput:document.createElement('div')},
            {...valid, ignoreCaseInput:document.createElement('div')},
            {...valid, runButton:document.createElement('div')},
            {...valid, results:'not an element'}, {...valid, getSnapshot:'not a function'},
            {...valid, selectIncident:null}];
          return cases.map(value => {
            try {init(value); return null;} catch (error) {return error.message;}
          });
        }""")
        for message in messages:
            self.assertIsNotNone(message)
            self.assertIn("requires valid controls", message)

    def test_snapshot_verification_failure_blocks_success_and_search_errors(self):
        result = self.page.evaluate("""async () => {
          const ui = setup();
          const outcomes = [];
          for (const pattern of ['car', '[']) {
            ui.state.snapshotError = null;
            ui.patternInput.value = pattern;
            ui.runButton.click();
            ui.state.snapshotError = '<snapshot unavailable>';
            await waitFinished(ui);
            outcomes.push({status:ui.status.textContent, children:ui.results.children.length,
              html:ui.status.querySelectorAll('snapshot').length,
              cancelDisabled:ui.cancelButton.disabled});
          }
          return outcomes;
        }""")
        for outcome in result:
            self.assertIn("Could not verify", outcome["status"])
            self.assertIn("<snapshot unavailable>", outcome["status"])
            self.assertEqual(outcome["children"], 0)
            self.assertEqual(outcome["html"], 0)
            self.assertTrue(outcome["cancelDisabled"])

    def test_snapshot_verification_failure_prevents_stale_link_selection(self):
        result = self.page.evaluate("""async () => {
          const ui = setup();
          ui.patternInput.value = 'car';
          ui.runButton.click();
          await waitFinished(ui);
          const link = ui.results.querySelector('button');
          ui.state.snapshotError = 'snapshot unavailable';
          link.click();
          return {status:ui.status.textContent, calls:ui.state.calls.length,
            children:ui.results.children.length};
        }""")
        self.assertIn("Could not verify", result["status"])
        self.assertIn("snapshot unavailable", result["status"])
        self.assertEqual((result["calls"], result["children"]), (0, 0))

    def test_verification_failure_during_async_selection_stays_explicit(self):
        result = self.page.evaluate("""async () => {
          const ui = setup();
          const outcomes = [];
          for (const mode of ['callback','resolve','reject']) {
            ui.state.snapshotError = null;
            ui.patternInput.value = 'car';
            ui.runButton.click();
            await waitFinished(ui);
            let finish;
            ui.state.select = () => new Promise((resolve,reject) => {
              finish = mode === 'reject' ? () => reject(new Error('selection failed')) : () => resolve(true);
            });
            ui.results.querySelector('button').click();
            const call = ui.state.calls[ui.state.calls.length-1];
            ui.state.snapshotError = 'snapshot unavailable';
            const current = mode === 'callback' ? call.isCurrent() : null;
            finish();
            await new Promise(resolve=>setTimeout(resolve,0));
            outcomes.push({mode,current,status:ui.status.textContent,children:ui.results.children.length});
          }
          return outcomes;
        }""")
        self.assertFalse(result[0]["current"])
        for outcome in result:
            self.assertIn("Could not verify", outcome["status"])
            self.assertIn("snapshot unavailable", outcome["status"])
            self.assertNotIn("opened", outcome["status"])
            self.assertEqual(outcome["children"], 0)

    def test_native_and_calcite_events_invalidate_pending_work(self):
        result = self.page.evaluate("""async () => {
          const real = window.Worker;
          const workers = [];
          window.Worker = class {
            constructor(){ workers.push(this); }
            postMessage() {}
            terminate(){ this.terminated = true; }
          };
          const ui = setup();
          ui.patternInput.value = 'car';
          const events = [
            [ui.patternInput,'input'], [ui.patternInput,'change'],
            [ui.patternInput,'calciteInputInput'], [ui.patternInput,'calciteInputChange'],
            [ui.patternInput,'calciteTextAreaInput'], [ui.patternInput,'calciteTextAreaChange'],
            [ui.ignoreCaseInput,'input'], [ui.ignoreCaseInput,'change'],
            [ui.ignoreCaseInput,'calciteCheckboxChange']
          ];
          const outcomes = [];
          for (const [input,event] of events) {
            ui.runButton.click();
            input.dispatchEvent(new Event(event));
            outcomes.push([workers[workers.length-1].terminated, ui.status.textContent,
              ui.runButton.disabled, ui.cancelButton.disabled]);
          }
          window.Worker = real;
          await new Promise(resolve=>setTimeout(resolve,0));
          return outcomes;
        }""")
        for terminated, status, run_disabled, cancel_disabled in result:
            self.assertTrue(terminated)
            self.assertIn("cancelled", status)
            self.assertFalse(run_disabled)
            self.assertTrue(cancel_disabled)

    def test_stale_link_click_checks_both_inputs_and_revision_scope(self):
        result = self.page.evaluate("""async () => {
          const ui = setup();
          const outcomes = [];
          const mutations = [
            () => {ui.patternInput.value = 'different';},
            () => {ui.ignoreCaseInput.checked = !ui.ignoreCaseInput.checked;},
            () => {ui.state.snapshot.revision++;},
            () => {ui.state.snapshot.mapping.mo = 'different';},
            () => {ui.state.snapshot.status = 'loading';}
          ];
          for (const mutate of mutations) {
            ui.state.snapshot.status = 'ready';
            ui.state.snapshot.mapping.mo = 'narrative';
            ui.patternInput.value = 'car';
            ui.ignoreCaseInput.checked = false;
            ui.runButton.click();
            await waitFinished(ui);
            const button = ui.results.querySelector('button');
            mutate();
            button.click();
            outcomes.push({calls:ui.state.calls.length, status:ui.status.textContent,
              children:ui.results.children.length});
          }
          return outcomes;
        }""")
        for outcome in result:
            self.assertEqual(outcome["calls"], 0)
            self.assertIn("changed", outcome["status"])
            self.assertEqual(outcome["children"], 0)

    def test_selection_finishing_after_silent_scope_change_is_not_success(self):
        result = self.page.evaluate("""async () => {
          const ui = setup();
          let finish;
          ui.state.select = () => new Promise(resolve=>{finish=resolve;});
          ui.patternInput.value = 'car';
          ui.runButton.click();
          await waitFinished(ui);
          ui.results.querySelector('button').click();
          ui.state.snapshot.revision++;
          const current = ui.state.calls[0].isCurrent();
          finish(true);
          await new Promise(resolve=>setTimeout(resolve,0));
          return {current,status:ui.status.textContent,children:ui.results.children.length};
        }""")
        self.assertFalse(result["current"])
        self.assertIn("changed", result["status"])
        self.assertEqual(result["children"], 0)


if __name__ == "__main__":
    unittest.main()
