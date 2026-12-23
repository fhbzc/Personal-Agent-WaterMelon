"""The work panel in the Experience tab, as the user uses it: never drawn
again under their typing; every line of the live session reachable whole;
the instruction in force shown whole; tokens in and out, apart; and how far
making their files readable to the agents' code has got."""

from __future__ import annotations

import html
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"

CODE = ("import pandas as pd\n"
        "frame = pd.read_csv(r\"C:\\Users\\someone\\census_api\\weights_analysis\\works.csv\")\n"
        + "".join(f"step_{n} = frame.groupby('year').size() * {n}\n" for n in range(30))
        + "print('THE END OF THE CODE')")

INSTRUCTION = "Read every paper in the folder and " + "say what each one adds; " * 40 + "THE END."
LOGS = "C:/w/agent_work/x/run_logs/2026-10-08_12-00-00_run_1"

AMENDED = "From here, also " + "keep the tables as they are; " * 20 + "AMENDED END."


def _render(engine, stub, steps, budget=30000, flags=()):
    page = re.sub(r"<script[^>]*src=[^>]*></script>", "",
                  (WEB / "index.html").read_text(encoding="utf-8"))
    harness = (
        "<style>" + (WEB / "styles.css").read_text(encoding="utf-8") + "</style>"
        "<script>window.__posts=[];window.__gets=[];const STUB=" + json.dumps(stub) + ";"
        "window.fetch=(u,o)=>{const p=String(u).split('?')[0];"
        "if(o&&o.method==='POST')window.__posts.push({p,body:JSON.parse(o.body||'{}')});"
        "else window.__gets.push(String(u));"
        "return Promise.resolve({ok:true,status:200,statusText:'OK',"
        "headers:{get:()=>null},json:()=>Promise.resolve(STUB[p]||{})});};</script>"
        "<script>" + (WEB / "app.js").read_text(encoding="utf-8") + "</script>"
        "<script>window.addEventListener('load',async()=>{let err='';const out={};"
        "const wait=(ms)=>new Promise(r=>setTimeout(r,ms||80));"
        "const click=(el)=>el.dispatchEvent(new MouseEvent('click',{bubbles:true}));"
        "const text=(el)=>el?el.textContent.replace(/\\s+/g,' ').trim():'';"
        "activeTab='experience';"
        "document.querySelectorAll('.tab').forEach(t=>t.classList.toggle('active',t.id==='experience'));"
        "document.body.style.minHeight='5000px';"
        "try{" + steps + "}catch(e){err=String(e&&e.stack?e.stack:e);}"
        "document.title=JSON.stringify({err,out});});</script>")
    with tempfile.TemporaryDirectory() as work:
        probe = Path(work) / "probe.html"
        probe.write_text(page + harness, encoding="utf-8")
        completed = subprocess.run(
            [engine, "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
             f"--user-data-dir={work}/profile", f"--virtual-time-budget={budget}",
             "--window-size=1200,800", *flags, "--dump-dom", probe.as_uri()],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    match = re.search(r"<title>(.*?)</title>", completed.stdout or "", re.S)
    assert match, "the page never finished rendering"
    return json.loads(html.unescape(match.group(1)))


def _event(seq, who, kind, text, **detail):
    return {"seq": seq, "at": "2026-10-08T12:00:%02d+00:00" % (seq % 60), "who": who,
            "kind": kind, "text": text, **({"detail": detail} if detail else {})}


def _live(state="going", events=None, last=3):
    return {"run": "run_1", "events": events or [], "last": last, "state": state,
            "status": "running", "resumes_from": None, "requests": {}, "pending": [],
            "contract": {"goal": "Each paper summarised, " + "with its key result, " * 10
                         + "GOAL END", "branch": "main", "since": "v1", "done": 0,
                         "total": 2, "amended": True},
            "progress": {"stage": "round 1", "phase": "rounds", "round": 1, "rounds_done": 0,
                         "cards": 2, "cards_done": 0,
                         "used": {"minutes": 3, "tokens": 1285000, "tokens_in": 1200000,
                                  "tokens_out": 85000, "calls": 9},
                         "limits": {"minutes": 45, "tokens": 2000000, "calls": 200},
                         "paused_minutes": 0, "activity": "worker: thinking",
                         "pause_asked": False, "held": False, "stopping": False}}


class _PanelBase(unittest.TestCase):

    def setUp(self) -> None:
        from test_panels import _javascript_engine
        self.kind, self.engine = _javascript_engine()
        if self.kind != "chrome":
            self.skipTest("no browser available to render the page")


def _call(n, at, who, tokens_in, tokens_out, seconds=20, **more):
    from datetime import datetime, timedelta, timezone
    end = datetime.fromisoformat(at).replace(tzinfo=timezone.utc)
    return {"n": n, "started": (end - timedelta(seconds=seconds)).isoformat(),
            "finished": end.isoformat(), "seconds": seconds, "who": who,
            "part": more.pop("part", "round 1"), "tokens_in": tokens_in,
            "tokens_out": tokens_out, **more}


#: A run's calls: the builder and the reviewer, one that failed, and - the
#: next morning, after it was continued - one more.
CALLS = [
    _call(1, "2026-10-08T12:00:20", "builder", 41_003, 500, part="contract",
          tokens_in_cached=40_000, tokens_in_cache_written=1_000),
    _call(2, "2026-10-08T12:01:00", "reviewer", 52_000, 1_200, part="contract"),
    _call(3, "2026-10-08T12:02:10", "builder", 0, 0, failed=True, error="the provider is down"),
    _call(4, "2026-10-08T12:06:00", "builder", 63_500, 2_400),
    _call(5, "2026-10-09T09:00:00", "reviewer", 30_000, 800, part="final review"),
]


REPORT = "".join(f"Paragraph {n}: what was found, and where it is.\n" for n in range(80))


#: A branched history - v1, v2, v3 on main; v4 a branch from v1 - two with a
#: commit-like message, two saved before versions had one.
def _version(vid, parent, branch, kind, label, message=None):
    one = {"id": vid, "n": int(vid[1:]), "parent": parent, "branch": branch, "kind": kind,
           "label": label, "at": "2026-10-08T12:0%s:00" % vid[1:], "files": 3, "granted": 0,
           "summary": {"rounds": 1, "cards": 2, "cards_done": 1, "todo": 2, "phase": "rounds"}}
    if message:
        one["message"] = message
    return one


TREE = {"run": "run_2", "head": "v4", "branch": "branch 2", "branches": ["main", "branch 2"],
        "alive": False, "status": "not finished",
        "versions": [
            _version("v1", "", "main", "contract", "The contract approved"),
            _version("v2", "v1", "main", "round", "Round 1: The notes", {
                "title": "Write the notes' first draft and the outline it follows",
                "body": ["notes.md: a first draft of every section", "outline.md: the order"],
                "files": {"added": ["notes.md", "outline.md"], "modified": ["README.md"],
                          "deleted": []}}),
            _version("v3", "v2", "main", "finished", "done"),
            _version("v4", "v1", "branch 2", "round", "Round 1 again", {
                "title": "Start again from the contract, shorter",
                "body": ["notes.md: shorter"],
                "files": {"added": [], "modified": ["notes.md"], "deleted": ["outline.md"]}})]}

V2 = {"id": "v2", "label": "Round 1: The notes", "kind": "round", "branch": "main",
      "parent": "v1", "at": "2026-10-08T12:02:00", "head": False, "goal": "the notes",
      "phase": "rounds", "summary": {"rounds": 1, "cards": 2, "cards_done": 1},
      "files": [{"path": "notes.md", "size": 5}, {"path": "outline.md", "size": 9}],
      "granted": [], "todo": {"next": ["write the summary"]}, "deck": False,
      "contract": {"goal": "THE CONTRACT AT V2", "scope": ["the notes"], "out_of_scope": [],
                   "instructions": [], "deliverables": []},
      "slides": {"status": "made", "count": 1,
                 "page": "<!doctype html><meta charset='utf-8'><title>s</title><section class='slide'>V2 SLIDE</section>"}}


if __name__ == "__main__":
    unittest.main()
