"""The Experience debugger's panel, in the Debugger tab, as the user uses it:
its projects by name alone, a new one made in a folder with its subfolder
shown, its way - one model alone - started with its own limits (empty:
none), and the way's runs drawn and continued as any run is. (Ways B and C
- a builder and a reviewer, with and without the user's context - their
tabs, and each way's own tree of stages went with the thorough way,
2026-12-16: "thorough 可以都删掉".)"""

from __future__ import annotations

import html
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


def _render(engine, stub, steps, budget=30000, width=1500):
    page = re.sub(r"<script[^>]*src=[^>]*></script>", "",
                  (WEB / "index.html").read_text(encoding="utf-8"))
    harness = (
        "<style>" + (WEB / "styles.css").read_text(encoding="utf-8") + "</style>"
        "<script>window.__posts=[];window.__gets=[];const STUB=" + json.dumps(stub) + ";"
        "window.fetch=(u,o)=>{const p=String(u).split('?')[0];"
        "if(o&&o.method==='POST')window.__posts.push({p,body:JSON.parse(o.body||'{}')});"
        "else window.__gets.push(String(u));"
        "const said=STUB[String(u)]||STUB[p]||{};"
        "return Promise.resolve({ok:true,status:200,statusText:'OK',"
        "headers:{get:()=>null},json:()=>Promise.resolve(said)});};</script>"
        "<script>" + (WEB / "app.js").read_text(encoding="utf-8") + "</script>"
        "<script>window.addEventListener('load',async()=>{let err='';const out={};"
        "const wait=(ms)=>new Promise(r=>setTimeout(r,ms||120));"
        "const click=(el)=>el.dispatchEvent(new MouseEvent('click',{bubbles:true}));"
        "const text=(el)=>el?el.textContent.replace(/\\s+/g,' ').trim():'';"
        "const type=(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));};"
        "activeTab='xdebug';"
        "document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active',t.id==='xdebug'));"
        "document.body.style.minHeight='5000px';"
        "try{" + steps + "}catch(e){err=String(e&&e.stack?e.stack:e);}"
        "document.title=JSON.stringify({err,out});});</script>")
    with tempfile.TemporaryDirectory() as work:
        probe = Path(work) / "probe.html"
        probe.write_text(page + harness, encoding="utf-8")
        completed = subprocess.run(
            [engine, "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
             f"--user-data-dir={work}/profile", f"--virtual-time-budget={budget}",
             f"--window-size={width},900", "--dump-dom", probe.as_uri()],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    match = re.search(r"<title>(.*?)</title>", completed.stdout or "", re.S)
    assert match, "the page never finished rendering"
    return json.loads(html.unescape(match.group(1)))


def _variants(alive=False):
    return [{"variant": "single", "label": "Single model", "unit": "dbg_1:single",
             "folder": "C:\\bench\\A", "runs": 0, "alive": alive}]


def _project(alive=False):
    return {"id": "dbg_1", "name": "Project: Notes", "description": "a short note",
            "instruction": "write the notes", "folder": "C:\\bench",
            "variants": _variants(alive)}


RUN = {"id": "run_going", "folder": "C:\\bench\\A", "alive": True, "status": "running",
       "continuable": False, "paused": False, "started_at": "2026-10-08T12:00:00",
       "instruction": "write the notes", "final": {}, "log": [], "versions": {"count": 0},
       "plan": {"packages": {"mode": "ask", "requests": []}, "phase": "alone"},
       "calls": [{"n": 1, "started": "2026-10-08T12:00:00+00:00",
                  "finished": "2026-10-08T12:00:30+00:00", "seconds": 30, "who": "single",
                  "part": "turn 1", "tokens_in": 40000, "tokens_out": 900},
                 {"n": 2, "started": "2026-10-08T12:00:40+00:00",
                  "finished": "2026-10-08T12:01:00+00:00", "seconds": 20, "who": "single",
                  "part": "turn 1", "tokens_in": 52000, "tokens_out": 300}]}

DONE = {"id": "run_single", "folder": "C:\\bench\\A", "alive": False,
        "status": "not finished", "continuable": True, "extendable": False, "paused": False,
        "started_at": "2026-10-08T11:00:00", "instruction": "write the notes",
        "final": {"answer": "I wrote notes.md - THE REPORT"}, "log": [],
        "versions": {"count": 1}, "plan": {"packages": {"mode": "ask", "requests": []},
                                           "phase": "alone"}}

LIVE = {"run": "run_going", "events": [], "last": 0, "state": "going", "status": "running",
        "resumes_from": None, "requests": {}, "pending": [], "contract": None,
        "progress": {"stage": "turn 1", "phase": "alone", "round": 1, "rounds_done": 0,
                     "used": {"minutes": 1, "tokens": 10, "tokens_in": 6, "tokens_out": 4,
                              "calls": 1},
                     "limits": {"minutes": 0, "tokens": 0, "calls": 0}, "activity": "working",
                     "pause_asked": False, "held": False, "stopping": False}}

RUNS = "/api/debugger/experience/runs?project=dbg_1&variant=single"


def _stub(runs=None, going=False):
    """The panel's answers: the project, its way's runs - the one done by default, the one going if `going`."""
    if runs is None:
        runs = [json.loads(json.dumps(RUN if going else DONE))]
    return {"/api/debugger/experience/projects": {"projects": [_project(going)]},
            RUNS: {"runs": runs},
            "/api/debugger/experience/start": {"run": "run_new"},
            "/api/debugger/experience/continue": {"run": "run_single"},
            "/api/settings/choose-directory": {"selected": "C:\\Users\\me\\bench_b"},
            "/api/work/live": json.loads(json.dumps(LIVE)), "/api/work/reading": {"roots": []}}


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        from test_panels import _javascript_engine
        self.kind, self.engine = _javascript_engine()
        if self.kind != "chrome":
            self.skipTest("no browser available to render the page")


class TheExperienceDebuggerPanelTests(_Base):

    def test_its_way_started_with_its_limits(self) -> None:
        steps = (
            "await loadDebuggerExperience(true);await wait();"
            "out.names=[...document.querySelectorAll('[data-xd-open]')].map(text);"
            "click(document.querySelector('[data-xd-open=\"dbg_1\"]'));await wait(400);"
            "const ways=[...document.querySelectorAll('#dbg-xd [data-xd-variant]')];"
            "out.ways=ways.map(w=>w.dataset.xdVariant);"
            "out.labels=ways.map(w=>text(w.querySelector('.xd-way-head h4')));"
            "out.shown=ways.filter(w=>!w.hidden&&w.offsetParent).map(w=>w.dataset.xdVariant);"
            "out.tabs=[...document.querySelectorAll('[data-xd-tab] .xd-tab-name')].map(text);"
            "out.words=text(document.querySelector('.xd-project-view'));"
            "const way=ways[0];"
            "out.startDisabled=way.querySelector('[data-xd-start]').disabled;"
            "out.placeholders=[...way.querySelectorAll('[data-xd-limit]')].map(i=>[i.value,i.placeholder]);"
            "out.limits=text(way.querySelector('.xd-limits'));"
            "out.fields=[...way.querySelectorAll('[data-xd-limit]')].map(i=>i.dataset.xdLimit);"
            "out.soundLabel=text(way.querySelector('[data-xd-sound]').closest('label'));"
            # Ticked from the start: a sound when it ends is the default.
            "out.soundDefault=way.querySelector('[data-xd-sound]').checked;"
            # Started with one limit set.
            "type(way.querySelector('[data-xd-limit=\"calls\"]'),'40');"
            "type(way.querySelector('[data-xd-limit=\"tokens_out\"]'),'30000');"
            "click(way.querySelector('[data-xd-start]'));await wait(400);"
            "out.starts=window.__posts.filter(x=>x.p==='/api/debugger/experience/start').map(x=>x.body);")
        result = _render(self.engine, _stub(runs=[]), steps)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        # Its name alone - no "Project:" before it.
        self.assertEqual(out["names"], ["Notes"])
        self.assertEqual(out["ways"], ["single"])
        # Which letter is its folder is said here only: the folder says nothing.
        self.assertEqual(out["labels"], ["Single model · folder A"])
        self.assertEqual(out["shown"], ["single"])
        self.assertEqual(out["tabs"], ["Single model · A"])
        self.assertIn("write the notes", out["words"])
        self.assertIn("a short note", out["words"])
        self.assertFalse(out["startDisabled"])
        # Minutes, input tokens, output tokens, model calls: none unless set.
        self.assertEqual(out["placeholders"], [["", "no limit"]] * 4)
        self.assertEqual(out["fields"], ["minutes", "tokens_in", "tokens_out", "calls"])
        self.assertIn("input tokens", out["limits"])
        self.assertIn("output tokens", out["limits"])
        self.assertEqual(out["soundLabel"], "Play a sound when it ends")
        self.assertTrue(out["soundDefault"])
        # Started with the words typed as it starts - offered the last ones.
        self.assertEqual(out["starts"], [{"project": "dbg_1", "variant": "single",
                                          "instruction": "write the notes",
                                          "limits": {"calls": 40, "tokens_out": 30000},
                                          "packages": "auto", "sound": True}])

    def test_its_run_continued_with_words(self) -> None:
        steps = (
            "await loadDebuggerExperience(true);await wait();"
            "click(document.querySelector('[data-xd-open=\"dbg_1\"]'));await wait(400);"
            "const way=document.querySelector('#dbg-xd [data-xd-variant=\"single\"]');"
            "out.report=text(way.querySelector('.xp-answer'));"
            "out.continueSound=!!way.querySelector('[data-xp-continue-sound=\"run_single\"]');"
            "const box=document.querySelector('[data-xp-continue-instruction=\"run_single\"]');"
            "type(box,'add a title');"
            "click(way.querySelector('[data-xp-continue=\"run_single\"]'));"
            "await wait(400);"
            "out.continues=window.__posts.filter(x=>x.p==='/api/debugger/experience/continue').map(x=>x.body);"
            "out.workContinues=window.__posts.filter(x=>x.p==='/api/work/continue').length;")
        result = _render(self.engine, _stub(), steps)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertIn("THE REPORT", out["report"])
        self.assertTrue(out["continueSound"])
        self.assertEqual(out["continues"], [{"run": "run_single", "project": "dbg_1",
                                             "variant": "single", "limits": {},
                                             # Auto by default (the user, 2026-10-27).
                                             "sound": False, "packages": "auto",
                                             "instruction": "add a title"}])
        self.assertEqual(out["workContinues"], 0)

    def test_a_going_way_is_followed_and_its_tokens_charted(self) -> None:
        steps = (
            "await loadDebuggerExperience(true);await wait();"
            "click(document.querySelector('[data-xd-open=\"dbg_1\"]'));await wait(400);"
            "const way=document.querySelector('#dbg-xd [data-xd-variant=\"single\"]');"
            "out.run=!!way.querySelector('.xp-run');"
            "out.stop=!!way.querySelector('.xd-way-head [data-xp-stop=\"run_going\"]');"
            "out.start=!!way.querySelector('[data-xd-start]');"
            "out.clear=way.querySelector('[data-xd-clear]').disabled;"
            # Its run's chart of tokens added up: the single model and the total, in and out.
            "const lines=()=>[...way.querySelectorAll('[data-xp-calls-chart=\"run_going\"] .xp-calls-line')].map(p=>p.dataset.xpLine+':'+p.dataset.xpPanel);"
            "out.chart=[...way.querySelectorAll('[data-xp-calls-chart=\"run_going\"] .xp-calls-line')].map(p=>p.dataset.xpLine+':'+p.dataset.xpPanel+':'+p.dataset.xpSum);"
            "out.legend=text(document.querySelector('[data-xp-calls-legend=\"run_going\"]'));"
            # A line hidden by clicking its name, and shown again.
            "const key=(k)=>document.querySelector('[data-xp-calls-legend=\"run_going\"] [data-xp-calls-key=\"'+k+'\"]');"
            "click(key('total'));await wait(200);"
            "out.hiddenLines=lines();out.pressed=key('total').getAttribute('aria-pressed');"
            "click(key('total'));await wait(200);"
            "out.shownAgain=lines().length;"
            # The live session of the going way is followed here.
            "await wait(1500);"
            "out.liveGets=window.__gets.filter(g=>g.includes('/api/work/live?run=run_going')).length;")
        result = _render(self.engine, _stub(going=True), steps)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertTrue(out["run"])
        self.assertTrue(out["stop"])
        self.assertFalse(out["start"], "no Start while it goes")
        self.assertTrue(out["clear"], "the going way's Clear is not to be pressed")
        self.assertEqual(out["chart"], ["single:in:92000", "all:in:92000",
                                        "single:out:1200", "all:out:1200"])
        self.assertIn("single model", out["legend"])
        self.assertEqual(out["hiddenLines"], ["single:in", "single:out"])
        self.assertEqual(out["pressed"], "false")
        self.assertEqual(out["shownAgain"], 4)
        self.assertGreater(out["liveGets"], 0)

    def test_an_interrupted_way_resumes_and_says_it_has_begun(self) -> None:
        interrupted = dict(DONE, id="run_cut", status="interrupted", continuable=True,
                           milestone={"version": "v18", "label": "Round 7"})
        steps = (
            "await loadDebuggerExperience(true);await wait();"
            "click(document.querySelector('[data-xd-open=\"dbg_1\"]'));await wait(400);"
            "const way=document.querySelector('[data-xd-variant=\"single\"]');"
            "const row=way.querySelector('.xd-actions');"
            "out.row=text(row);"
            "const resume=row.querySelector('[data-xp-continue=\"run_cut\"]');"
            "out.label=text(resume);"
            "out.noStart=!row.querySelector('[data-xd-start]');"
            "out.inRun=text(way.querySelector('.xp-continue-row [data-xp-continue]'));"
            "click(resume);"
            "out.said=text(resume);out.disabled=resume.disabled;"
            "await wait(400);"
            "out.continues=window.__posts.filter(x=>x.p==='/api/debugger/experience/continue')"
            "  .map(x=>[x.body.run,x.body.variant]);")
        result = _render(self.engine, _stub(runs=[interrupted]), steps)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        # Continue - not Resume beside it (the user, 2026-10-28: one way to
        # go on, from where it is chosen).
        self.assertEqual(out["label"], "Continue")
        self.assertTrue(out["noStart"], "Continue where Start was")
        # It did not stop cleanly: back to its last save point (2026-10-26).
        self.assertIn("it goes back to its last save point, Round 7", out["row"])
        self.assertEqual(out["inRun"], "Continue from here")
        self.assertEqual(out["said"], "Starting\u2026")
        self.assertTrue(out["disabled"])
        self.assertEqual(out["continues"], [["run_cut", "single"]])

    def test_the_way_shown_fills_a_wide_window(self) -> None:
        # The page's usual width cap is lifted on this tab: on a wide window
        # the way shown takes nearly all of it.
        steps = ("await loadDebuggerExperience(true);await wait(400);"
                 "out.widths=[];for(const tab of document.querySelectorAll('[data-xd-tab]')){"
                 "  click(tab);await wait();"
                 "  out.widths.push([...document.querySelectorAll('#dbg-xd [data-xd-variant]')]"
                 "    .filter(w=>!w.hidden).map(w=>Math.round(w.getBoundingClientRect().width)));}"
                 "out.window=window.innerWidth;")
        result = _render(self.engine, _stub(), steps, width=2200)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertEqual([len(one) for one in out["widths"]], [1], "its one way")
        for (width,) in out["widths"]:
            self.assertGreater(width, out["window"] * 0.9, out)

    def test_a_project_is_open_again_after_a_reload(self) -> None:
        # Loaded afresh, the page opens a project - the one open last, else
        # the newest - so a project just made never seems to be gone.
        steps = ("await loadDebuggerExperience(true);await wait(400);"
                 "out.open=!!document.querySelector('.xd-project-view');"
                 "out.kept=localStorage.getItem('pa.xdebug.open');")
        result = _render(self.engine, _stub(), steps)
        self.assertEqual(result["err"], "", result["err"])
        self.assertTrue(result["out"]["open"])
        self.assertEqual(result["out"]["kept"], "dbg_1")

    def test_clearing_its_way(self) -> None:
        stub = _stub()
        stub["/api/debugger/experience/projects"] = {
            "projects": [_project()], "cleared": "dbg_1:single", "variant": "single",
            "files": 12, "folders": 3, "links": 1, "runs": 2, "not_removed": [],
            "left_alone": []}
        steps = (
            "await loadDebuggerExperience(true);await wait();"
            "click(document.querySelector('[data-xd-open=\"dbg_1\"]'));await wait(400);"
            # A Clear for its way, in its own heading.
            "out.clears=[...document.querySelectorAll('[data-xd-clear]')].map(b=>[b.dataset.xdClear,b.disabled,!!b.closest('[data-xd-variant=\"'+b.dataset.xdClear+'\"] .xd-way-head')]);"
            "out.projectClear=!!document.querySelector('.xd-project-view > p [data-xd-clear]');"
            # Asked in the page first, naming its folder - then done.
            "click(document.querySelector('[data-xd-clear=\"single\"]'));await wait(300);"
            "out.ask=text(document.querySelector('[data-xd-variant=\"single\"] .xd-clear-ask'));"
            "out.askUnderHead=document.querySelector('[data-xd-variant=\"single\"] .xd-clear-ask').previousElementSibling.className;"
            "out.asks=document.querySelectorAll('.xd-clear-ask').length;"
            "out.postsBefore=window.__posts.filter(x=>x.body.action==='clear').length;"
            "click(document.querySelector('[data-xd-clear-yes=\"single\"]'));await wait(400);"
            "out.posted=window.__posts.filter(x=>x.body.action==='clear').map(x=>x.body);"
            "out.toast=document.body.textContent.includes('Cleared: 12 files, 3 folders, 1 link and 2 runs.');"
            "out.askAfter=!!document.querySelector('.xd-clear-ask');"
            # Asked, and kept: nothing is cleared.
            "click(document.querySelector('[data-xd-clear=\"single\"]'));await wait(300);"
            "click(document.querySelector('[data-xd-clear-no=\"single\"]'));await wait(300);"
            "out.postedAfterNo=window.__posts.filter(x=>x.body.action==='clear').length;")
        result = _render(self.engine, stub, steps)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        # Its own Clear, in its own section - and none for the project as a whole.
        self.assertEqual(out["clears"], [["single", False, True]])
        self.assertFalse(out["projectClear"])
        self.assertIn("Clear everything this way wrote in C:\\bench\\A?", out["ask"])
        self.assertEqual(out["asks"], 1)
        self.assertEqual(out["askUnderHead"], "xd-way-head", "asked just under the heading")
        self.assertEqual(out["postsBefore"], 0, "nothing is cleared before it is confirmed")
        self.assertEqual(out["posted"], [{"action": "clear", "id": "dbg_1",
                                          "variant": "single"}])
        self.assertTrue(out["toast"])
        self.assertFalse(out["askAfter"])
        self.assertEqual(out["postedAfterNo"], 1)

    def test_a_new_project_shows_its_subfolder(self) -> None:
        stub = _stub()
        stub["/api/debugger/experience/projects"] = {"projects": [], "project": _project()}
        steps = (
            "await loadDebuggerExperience(true);await wait();"
            "click(document.querySelector('[data-xd-new]'));await wait();"
            "type(document.querySelector('[data-xd-field=\"new-name\"]'),'Notes');"
            "type(document.querySelector('[data-xd-field=\"new-description\"]'),'short');"
            "out.askedWords=!!document.querySelector('[data-xd-field=\"new-instruction\"]');"
            "click(document.querySelector('[data-xd-choose]'));await wait(300);"
            "out.form=text(document.querySelector('#xd-new'));"
            "out.kept=document.querySelector('[data-xd-field=\"new-name\"]').value;"
            "click(document.querySelector('[data-xd-create]'));await wait(300);"
            "out.creates=window.__posts.filter(x=>x.p==='/api/debugger/experience/projects').map(x=>x.body);")
        result = _render(self.engine, stub, steps)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertIn("C:\\Users\\me\\bench_b\\A", out["form"])
        for gone in ("B", "C"):
            self.assertNotIn("C:\\Users\\me\\bench_b\\" + gone, out["form"])
        self.assertEqual(out["kept"], "Notes")
        # No instruction to make a project: it is given as the way starts.
        self.assertFalse(out["askedWords"])
        self.assertEqual(out["creates"], [{"action": "create", "name": "Notes",
                                           "description": "short",
                                           "folder": "C:\\Users\\me\\bench_b"}])


class AWaysHeadingAndItsLivePartsTests(_Base):
    """The way's heading says where its run stands - going with a spinner,
    paused, ended and how - with Stop and Clear beside the name. While the
    way goes, the panel is asked again and again: the heading and the run's
    live parts change in place, nothing else of the panel is drawn again, and
    nothing the user looks at moves. The run's end draws it whole - the view
    put back."""

    def test_heading_says_it_and_only_the_live_parts_change(self) -> None:
        stub = _stub(going=True)
        stub["/api/work/live"]["events"] = [
            {"seq": n, "at": "2026-10-08T12:00:00+00:00", "who": "worker", "kind": "turn",
             "text": f"line {n}"} for n in range(1, 61)]
        stub["/api/work/live"]["last"] = 60
        steps = (
            "await loadDebuggerExperience(true);await wait(1500);"
            "const way=()=>document.querySelector('#dbg-xd [data-xd-variant=\"single\"]');"
            "const head=()=>way().querySelector('.xd-way-head');"
            "out.head=text(head());"
            "out.spin=!!head().querySelector('.xp-live-spin');"
            "out.stop=!!head().querySelector('[data-xp-stop]');"
            "out.clear=head().querySelector('[data-xd-clear]').disabled;"
            "out.stopBelow=!!way().querySelector('.xd-actions [data-xp-stop]');"
            "out.chipInRun=getComputedStyle(way().querySelector('.xp-live-line .xp-live-state')).display;"
            "out.spinInRun=getComputedStyle(way().querySelector('.xp-live-doing .xp-live-spin')).display;"
            # Marked: what is not live.
            "const marks={limits:way().querySelector('.xd-limits'),"
            "  name:head().querySelector('h4'),run:way().querySelector('[data-xp-run-box=\"run_going\"]'),"
            "  words:document.querySelector('.xd-project-view .xd-words')};"
            "Object.values(marks).forEach(el=>{el.__mine=1;});"
            "const scroller=way().querySelector('.xp-live-scroll');"
            "scroller.scrollTop=200;window.scrollTo(0,700);await wait();"
            "const seen=[scroller.scrollTop,window.scrollY];"
            "const where=()=>Math.round(way().querySelector('.xp-live-scroll').getBoundingClientRect().top);"
            "out.seenTop=where();"
            # Ticks: the session paused, new lines, a new call.
            "for(let n=0;n<3;n++){"
            "  STUB['/api/work/live']=Object.assign({},STUB['/api/work/live'],{state:'paused',"
            "    events:Array.from({length:5},(_,i)=>({seq:61+n*5+i,at:'2026-10-08T12:02:00+00:00',"
            "      who:'worker',kind:'turn',text:'more'})),last:65+n*5,"
            "    calls:[{n:3+n,started:'2026-10-08T12:02:00+00:00',finished:'2026-10-08T12:02:3'+n+'+00:00',"
            "      seconds:30,who:'single',part:'turn 1',tokens_in:1000,tokens_out:10}]});"
            "  await loadDebuggerExperience();await wait(1300);}"
            "out.same=Object.entries(marks).filter(([k,el])=>!(document.contains(el)&&el.__mine===1)).map(([k])=>k);"
            "out.headPaused=text(head());"
            "out.spinPaused=!!head().querySelector('.xp-live-spin');"
            "out.lines=scroller.querySelectorAll('.xp-live-ev').length;"
            "out.total=Number(way().querySelector('.xp-calls-line[data-xp-line=\"all\"][data-xp-panel=\"in\"]').dataset.xpSum);"
            "out.hint=text(way().querySelector('.xp-live-new'));"
            "out.now=[scroller.scrollTop,window.scrollY];out.seen=seen;"
            # It ends: drawn whole, the view put back.
            "const run=STUB['" + RUNS + "'].runs[0];"
            "run.alive=false;run.status='done';"
            "STUB['/api/work/live']=Object.assign({},STUB['/api/work/live'],{state:'ended',events:[]});"
            "STUB['/api/debugger/experience/projects'].projects[0].variants.forEach(v=>{v.alive=false;});"
            "await loadDebuggerExperience();await wait(1300);"
            "out.redrawn=!(way().querySelector('[data-xp-run-box=\"run_going\"]').__mine===1);"
            "out.headEnded=text(head());"
            "out.endedStop=!!head().querySelector('[data-xp-stop]');"
            "out.endedClear=head().querySelector('[data-xd-clear]').disabled;"
            "out.after=way().querySelector('.xp-live-scroll').scrollTop;"
            "out.afterTop=where();"
            "out.startBack=!!way().querySelector('.xd-actions');")
        result = _render(self.engine, stub, steps, budget=60000)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        # Beside its name: where its run stands, Stop while it goes, Clear.
        self.assertIn("Single model · folder A", out["head"])
        self.assertIn("going", out["head"])
        self.assertTrue(out["spin"])
        self.assertTrue(out["stop"])
        self.assertTrue(out["clear"])
        self.assertFalse(out["stopBelow"], "Stop is beside the name, not below")
        self.assertEqual(out["chipInRun"], "none", "said once, in the heading")
        self.assertEqual(out["spinInRun"], "none")
        # Ticks: nothing but the live parts drawn again.
        self.assertEqual(out["same"], [])
        self.assertIn("paused", out["headPaused"])
        self.assertFalse(out["spinPaused"])
        self.assertEqual(out["lines"], 75)
        self.assertEqual(out["total"], 92_000 + 3_000)
        self.assertEqual(out["hint"], "15 new ↓")
        self.assertEqual(out["now"], out["seen"])
        # Ended: drawn whole, said in the heading, the view where it was.
        self.assertTrue(out["redrawn"])
        self.assertIn("ended", out["headEnded"])
        self.assertIn("done", out["headEnded"])
        self.assertFalse(out["endedStop"])
        self.assertFalse(out["endedClear"])
        # Start is offered again above the run - the page grew above what
        # was being read, and the window followed it: the session is where
        # it was on the screen, scrolled where it was.
        self.assertTrue(out["startBack"])
        self.assertEqual(out["after"], out["seen"][0])
        self.assertEqual(out["afterTop"], out["seenTop"])


class TheWayAsATabTests(_Base):
    """The way is a tab saying how it stands - a spinner while it goes - and
    no tree of stages is asked for it. (Switching between three ways, and
    each builder-and-reviewer way's own tree, went with the thorough way,
    2026-12-16: "thorough 可以都删掉".)"""

    def test_its_badge_follows_it_and_no_tree_is_asked(self) -> None:
        steps = (
            "await loadDebuggerExperience(true);await wait(1500);"
            "const tabs=()=>[...document.querySelectorAll('[data-xd-tab]')];"
            "const shown=()=>[...document.querySelectorAll('#dbg-xd [data-xd-variant]')].filter(w=>!w.hidden&&w.offsetParent).map(w=>w.dataset.xdVariant);"
            "out.badges=tabs().map(t=>text(t.querySelector('.xd-tab-badge')));"
            "out.spins=tabs().map(t=>!!t.querySelector('.xp-live-spin'));"
            "out.selected=tabs().map(t=>t.getAttribute('aria-selected'));"
            "out.shown=shown();"
            "out.treeGets=window.__gets.filter(g=>g.includes('/tree')).length;"
            "out.workTree=!!document.querySelector('#xp-work-tree');"
            # A tick: its badge follows.
            "STUB['/api/work/live']=Object.assign({},STUB['/api/work/live'],{state:'paused'});"
            "await loadDebuggerExperience();await wait(1300);"
            "out.badgeAfter=text(tabs()[0].querySelector('.xd-tab-badge'));"
            # Drawn whole again (the project reopened): still the one shown.
            "await loadDebuggerExperience(true);await wait(400);"
            "out.shownAgain=shown();")
        result = _render(self.engine, _stub(going=True), steps, budget=60000)
        self.assertEqual(result["err"], "", result["err"])
        out = result["out"]
        self.assertEqual(out["badges"], ["going"])
        self.assertEqual(out["spins"], [True])
        self.assertEqual(out["selected"], ["true"])
        self.assertEqual(out["shown"], ["single"])
        self.assertEqual(out["treeGets"], 0)
        self.assertFalse(out["workTree"])
        self.assertEqual(out["badgeAfter"], "paused")
        self.assertEqual(out["shownAgain"], ["single"])


class ItsOwnTabTests(unittest.TestCase):
    """The Experience debugger is a tab of its own, next to Experience - not
    a panel at the foot of the Debugger tab, where it was not found."""

    def test_the_panel_is_in_its_own_tab(self) -> None:
        page = (WEB / "index.html").read_text(encoding="utf-8")
        tabs = re.findall(r'<button data-tab="([^"]+)"', page)
        # With every debugger, after the Debugger (the user's own tabs first).
        self.assertEqual(tabs[tabs.index("debugger") + 1], "xdebug")
        own = page[page.index('<section id="xdebug"'):]
        own = own[:own.index("</section>")]
        self.assertIn('id="dbg-xd"', own)
        debugger = page[page.index('<section id="debugger"'):]
        self.assertNotIn('id="dbg-xd"', debugger[:debugger.index("</section>")])


if __name__ == "__main__":
    unittest.main()
