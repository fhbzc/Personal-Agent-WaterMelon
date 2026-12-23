"""A work nature's REAL examples, shown: what the user actually said and
did, pointing at real files and pages.

(The tests of writing natures from stages - a trait seen again as one more
example, an example a real case, the wording kept stable - and of merging
the natures of one trait, over the API too, went with that writing and that
merging, 2026-12-15: "删掉吧，work 运行也别读这个了".)"""

from __future__ import annotations

import html
import json
import re
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _engine():
    from test_panels import _javascript_engine
    return _javascript_engine()


class TheExamplesAreShownWithTheUsersWordsTests(unittest.TestCase):
    """A nature, clicked in How you work, shows each example with the
    user's own words quoted, its short label and every place it touched -
    newest first, the count in the header; its row says how many."""

    def setUp(self) -> None:
        self.kind, self.engine = _engine()
        if self.kind != "chrome":
            self.skipTest("no browser available to render the page")

    def _run(self, nature) -> dict:
        now = datetime.now(timezone.utc)
        tree = {"kinds": [{"kind": "work", "principles": [{
            "id": "pr_1", "statement": "Judges on the real thing",
            "last_active": (now - timedelta(days=1)).isoformat(),
            "stretches": [[(now - timedelta(days=3)).isoformat(),
                           (now - timedelta(days=1)).isoformat()]],
            "patterns": [{"id": "p1", "statement": "Replies to referees",
                          "last_active": (now - timedelta(days=1)).isoformat(),
                          "members": [{"id": "rec_9", "examples": 3,
                                       "title": "Quotes each referee point"}]}]}],
            "unplaced": []}]}
        stub = {"/api/experience/nature": nature}
        steps = (
            "ovState.recentDays=0;renderPrinciples(TREE);"
            "document.querySelector('#ov-principles [data-ov-principle=\"pr_1\"]')"
            "  .dispatchEvent(new MouseEvent('click',{bubbles:true}));"
            "const card=document.getElementById('ov-principle-card');"
            "card.querySelector('details[data-ov-pattern=\"p1\"]').open=true;await wait();"
            "out.row=card.querySelector('details[data-ov-pattern=\"p1\"] li')"
            "  .textContent.replace(/\\s+/g,' ');"
            "card.querySelector('[data-ov-nature=\"rec_9\"]')"
            "  .dispatchEvent(new MouseEvent('click',{bubbles:true}));await wait();"
            "const box=card.querySelector('[data-xp-nature-detail=\"rec_9\"]');"
            "out.text=box.textContent.replace(/\\s+/g,' ');"
            "out.quotes=[...box.querySelectorAll('.xp-nx-said blockquote')]"
            "  .map(q=>q.textContent);"
            "out.rows=[...box.querySelectorAll('.xp-nature-example-row')].map(r=>({"
            "  id:r.dataset.xpExample,"
            "  places:[...r.querySelectorAll('.xp-nx-places code')].map(c=>c.textContent),"
            "  label:(r.querySelector('.xp-nx-label')||{}).textContent||''}));")
        web = ROOT / "personalized_agent" / "api" / "web"
        page = re.sub(r"<script[^>]*src=[^>]*></script>", "",
                      (web / "index.html").read_text(encoding="utf-8"))
        harness = (
            "<style>" + (web / "styles.css").read_text(encoding="utf-8") + "</style>"
            "<script>window.__asked=[];const STUB=" + json.dumps(stub) + ";"
            "const TREE=" + json.dumps(tree) + ";"
            "window.fetch=(u)=>{const p=String(u).split('?')[0];window.__asked.push(String(u));"
            "return Promise.resolve({ok:true,status:200,statusText:'OK',"
            "headers:{get:()=>null},json:()=>Promise.resolve(STUB[p]||{})});};</script>"
            "<script>" + (web / "app.js").read_text(encoding="utf-8") + "</script>"
            "<script>window.addEventListener('load',async()=>{let err='';const out={};"
            "const wait=()=>new Promise(r=>setTimeout(r,60));"
            "try{" + steps + "}catch(e){err=String(e&&e.stack?e.stack:e);}"
            "document.title=JSON.stringify({err,out});});</script>")
        with tempfile.TemporaryDirectory() as work:
            probe = Path(work) / "probe.html"
            probe.write_text(page + harness, encoding="utf-8")
            completed = subprocess.run(
                [self.engine, "--headless=new", "--disable-extensions", "--disable-gpu", "--no-first-run",
                 "--window-size=1400,900",
                 f"--user-data-dir={work}/profile", "--virtual-time-budget=9000",
                 "--dump-dom", probe.as_uri()],
                capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=300)
        match = re.search(r"<title>(.*?)</title>", completed.stdout or "", re.S)
        self.assertIsNotNone(match, "the page never rendered")
        result = json.loads(html.unescape(match.group(1)))
        self.assertEqual(result["err"], "", result["err"])
        return result["out"]

    def test_each_example_shows_the_users_words_and_every_place(self) -> None:
        def case(n, said, places):
            return {"source": "stage", "id": f"stage_{n}", "kind": "evaluation",
                    "title": f"Lesson {n}", "what": f"the reply, round {n}",
                    "label": f"the reply, round {n}", "said": said,
                    "summary": "", "project": "The paper", "task": "Reply",
                    "began": f"2026-09-0{n}T10:00:00+00:00",
                    "ended": f"2026-09-0{n}T11:00:00+00:00", "deliverable": "",
                    "own_example": True,
                    "locations": [{"location": one, "what": ""} for one in places]}
        nature = {"id": "rec_9", "title": "Quotes each referee point",
                  "summary": "each point above its answer", "body": "b",
                  "source": "experience", "created_at": "2026-09-01T10:00:00+00:00",
                  "pattern": {"id": "p1", "statement": "Replies to referees"},
                  "principle": {}, "lessons": [], "history": [],
                  "examples": [
                      case(3, "every point, in full\nabove the answer",
                           ["D:/paper/reply_r2.docx", "D:/paper/table3.xlsx",
                            "https://journal.example/ms/42"]),
                      case(2, "quote them", ["D:/paper/reply_r1.docx"]),
                      case(1, "", ["D:/paper/notes.md", "D:/paper/reply_0.docx"])],
                  "examples_total": 3}
        out = self._run(nature)
        self.assertIn("3 examples", out["row"])
        self.assertIn("Examples (3):", out["text"])
        # Newest first, each with its words quoted and its label.
        self.assertEqual([r["id"] for r in out["rows"]], ["stage_3", "stage_2", "stage_1"])
        self.assertEqual(out["quotes"], ["\u201cevery point, in full\u201d",
                                         "\u201cabove the answer\u201d",
                                         "\u201cquote them\u201d"])
        self.assertIn("For example: the reply, round 3", out["rows"][0]["label"])
        # Every place, not one.
        self.assertEqual(out["rows"][0]["places"],
                         ["D:/paper/reply_r2.docx", "D:/paper/table3.xlsx",
                          "https://journal.example/ms/42"])
        self.assertEqual(out["rows"][2]["places"],
                         ["D:/paper/notes.md", "D:/paper/reply_0.docx"])
        self.assertIn("You said:", out["text"])


if __name__ == "__main__":
    unittest.main()
