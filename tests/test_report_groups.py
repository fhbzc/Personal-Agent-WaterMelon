"""A REPORT'S THINGS GROUPED BY THEIR PROJECT (the user, 2026-11-24: "waiting for you 这里好几个同一项目的，能不能在report
的时候把它们group, 我可以expand"):

- every thing of every section carries its project's id and title when it is known - its own, a held thing's from what
  it carries (its work's project), else the one project whose title is in its words as a whole word; two named: none;
- a section's things of one project, two or more, one group in the card's sections (by their places, the most urgent
  group first) and on the page - folded, its title and count; the rest after, as they were;
- the side panel draws a group folded with its count, each thing in it with its own answers, as ever.

Every project and thing here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

import support  # noqa: F401

import test_notify_model as nm
from personalized_agent.agent.notify_model import report as report_module
from personalized_agent.agent.notify_model.service import project_in_payload

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"


def _held(key, title, text=""):
    return {"title": title, "text": text, "why": "", "at": "", "project": "", "source": "held",
            "approval": {"key": f"held:{key}", "yes": "Answer", "no": "Skip it", "detail": text, "answer": True,
                         "choices": []}}


class _Here(nm._Case):
    """The notification model's case, without its own test."""

    test_what_waits_for_an_approval_is_answered_in_the_card = None

    def setUp(self) -> None:
        super().setUp()
        self.project("proj_lumen", "Lumenwick", [])
        self.project("proj_ferro", "Ferro Atlas", [])
        # one joined into another: its things are that one's
        self.pictures.folders.write_picture("proj_lumen_old", {
            "v": 1, "project_id": "proj_lumen_old", "title": "Lumen Notes", "joined_into": "proj_lumen", "todos": []},
            "# Lumen Notes\n")


class TheProjectFoundTests(_Here):

    def test_its_own_then_its_title_then_one_name_in_its_words_and_none_when_two(self) -> None:
        known = self.notify._known_projects()
        found = lambda one: self.notify._projected(one, known)  # noqa: E731
        self.assertEqual(found({"title": "x", "project_id": "proj_ferro"})["project"], "Ferro Atlas", "its own")
        self.assertEqual(found({"title": "x", "project_id": "proj_lumen_old"})["project_id"], "proj_lumen",
                         "one joined into another: that one")
        self.assertEqual(found({"title": "x", "project": "ferro atlas"})["project_id"], "proj_ferro", "its title")
        held = found({"title": "Should I publish the listing as org.lumenwick or org.lumenwik?", "project": ""})
        self.assertEqual((held["project_id"], held["project"]), ("proj_lumen", "Lumenwick"),
                         "a held thing by the one title in its words")
        self.assertEqual(found({"title": "Finalize the drafts", "text": "for the LUMENWICK launch"})["project_id"],
                         "proj_lumen", "in its words, in any case")
        self.assertNotIn("project_id", found({"title": "Compare Lumenwick with Ferro Atlas"}), "two named: none")
        self.assertNotIn("project_id", found({"title": "The Lumenwicks came by"}), "a whole word only")
        self.assertNotIn("project_id", found({"title": "Nothing of either"}))
        self.assertNotIn("project_id", found({"title": "x", "project_id": "proj_gone"}), "an id no project has")

    def test_what_a_held_thing_carries(self) -> None:
        self.assertEqual(project_in_payload(json.dumps({"run": "r1", "work_stage": {"project": "proj_lumen",
                                                                                     "todo": "td-1"}})), "proj_lumen")
        self.assertEqual(project_in_payload({"project": "proj_ferro", "args": {}}), "proj_ferro")
        self.assertEqual(project_in_payload("{}"), "")
        self.assertEqual(project_in_payload("not json"), "")

    def test_the_apps_held_work_question_carries_its_project_and_not_its_source(self) -> None:
        self.app.approvals.hold("work", "work_question", "Which colour for the poster?",
                                {"run": "run_1", "question": "Which colour for the poster?",
                                 "work_stage": {"project": "proj_ferro", "todo": "td-f1", "text": "the poster"}})
        [one] = [one for one in self.app.notify_model.waiting_for_user()
                 if one.get("title") == "Which colour for the poster?"]
        self.assertEqual(one["project_id"], "proj_ferro")
        self.assertEqual(one["project"], "", "\"held\" is where it came from, never its project")
        self.assertEqual(one["source"], "held")


class TheReportGroupsTests(_Here):

    def _report(self):
        waiting = [_held("a", "Should I finalize the Lumenwick announcement drafts?"),
                   _held("b", "Which colour for the poster?"),
                   _held("c", "Which chat model for comment moderation in Lumenwick?"),
                   _held("d", "A thing of no project"),
                   _held("e", "Publish the listing as org.lumenwick?")]
        waiting[1]["project_id"] = "proj_ferro"          # carried by it (app.py: its work's project)
        self.notify = self._model(waiting_for_user=lambda: list(waiting))
        return self.notify.make_report(tell=False)

    def test_the_issue_the_card_and_the_page(self) -> None:
        issue = self._report()
        waits = issue["sections"]["waits"]
        self.assertEqual([one.get("project_id", "") for one in waits],
                         ["proj_lumen", "proj_ferro", "proj_lumen", "", "proj_lumen"], "kept with the issue")
        [part] = [part for part in self.notify.card_sections(issue) if part["key"] == "waits"]
        self.assertEqual(part["groups"], [{"project": "proj_lumen", "title": "Lumenwick", "count": 3,
                                           "items": [0, 2, 4]}], "Ferro Atlas alone: in none")
        self.assertEqual(len(part["items"]), 5, "every thing in its place")
        self.assertEqual(part["items"][0]["project_id"], "proj_lumen")
        # The most urgent group first: by its first thing.
        groups = report_module.project_groups([{"project_id": "b", "project": "B"}, {"project_id": "a"},
                                               {"project_id": "a"}, {"project_id": "b"}, {}])
        self.assertEqual([(one["project"], one["items"]) for one in groups], [("b", [0, 3]), ("a", [1, 2])])
        # An issue made before its things had their projects: found for the card and the page.
        old = dict(issue, sections={"waits": [{key: value for key, value in one.items() if key != "project_id"}
                                              for one in waits]})
        [part] = self.notify.card_sections(old)
        self.assertEqual(part["groups"][0]["items"], [0, 2, 4])
        self.notify.store.keep_issue(issue)
        page = self.notify.page(issue["id"])
        start = page.index('<section class="part waits"')
        waits_html = page[start:page.index("</section>", start)]
        self.assertIn('<details class="group" data-project="proj_lumen"><summary><span class="group-title">Lumenwick'
                      '</span><span class="n">3</span></summary>', waits_html, "folded: no open")
        self.assertLess(waits_html.index("Lumenwick announcement"), waits_html.index("A thing of no project"),
                        "the group first, the rest after")
        self.assertEqual(waits_html.count("<details"), 1)


class TheSidePanelDrawsTheGroupsTests(unittest.TestCase):

    def test_a_group_folded_with_its_count_and_each_thing_its_answers(self) -> None:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('const SIDE_REPORT_GROUPS_OPEN_KEY = "sideReportGroupsOpen";', notes)
        self.assertIn('if (part && part.classList && part.classList.contains("side-report-group") && part.dataset.group) {',
                      notes, "a group opened is kept open")
        if not shutil.which("node"):
            self.skipTest("no node here")
        cut = lambda start, end: notes[notes.index(start):notes.index(end, notes.index(start))]  # noqa: E731
        script = "\n".join([
            "const kept = {}; globalThis.localStorage = {getItem: (k) => kept[k] || null, setItem: (k, v) => { kept[k] = v; }};",
            # The page's own listeners in the parts cut (a local picture's, 2026-12-21): a page that takes them.
            "globalThis.document = {addEventListener: () => {}};",
            cut("function escapeHtml", "const $ ="),
            cut("const SIDE_FOLDED_KEY", "function sideNoteTitle"),
            cut("function linkify", "/* THE SIDE PANEL, ONE CHAT"),
            cut("const SIDE_REPORT_FOLDED_KEY", 'document.addEventListener("toggle"'),
            cut("function sideReportSectionsHtml", "function sideReportSay"),
            # Chat about this (2026-11-28): each thing's button in place of its box.
            "const sideWords = (s) => s;",
            # The function alone - what is kept of a notification's pop follows it (2026-12-16).
            cut("function sideChatAboutHtml", "/* WHAT THE USER DID WITH A NOTIFICATION")]) + """
const held = (key, title) => ({title, project: "Lumenwick", project_id: "proj_lumen",
  approval: {key: "held:" + key, yes: "Answer", no: "Skip it", answer: true, choices: ["Yes", "No"]}});
const sections = [{key: "waits", title: "Waiting for you", items: [held("a", "Finalize the drafts?"),
  {title: "A thing of no project"}, held("c", "Which chat model?"), held("e", "Which listing name?")],
  groups: [{project: "proj_lumen", title: "Lumenwick", count: 3, items: [0, 2, 3]}]}];
const folded = sideReportSectionsHtml(sections);
localStorage.setItem("sideReportGroupsOpen", JSON.stringify(["waits:proj_lumen"]));
process.stdout.write(JSON.stringify([folded, sideReportSectionsHtml(sections)]));"""
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60, encoding="utf-8")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        folded, opened = json.loads(ran.stdout)
        self.assertIn('<details class="side-report-group" data-group="waits:proj_lumen">', folded, "folded at first")
        self.assertIn('<details class="side-report-group" data-group="waits:proj_lumen" open>', opened,
                      "opened: kept open")
        group = folded[folded.index('class="side-report-group"'):folded.index("</details>",
                                                                              folded.index('class="side-report-group"'))]
        self.assertIn('<span class="side-report-group-title">Lumenwick</span>', group)
        self.assertIn('<span class="side-report-n">3</span>', group, "its count")
        self.assertEqual(group.count('class="side-report-answers"'), 3, "each thing its own answers")
        self.assertEqual(group.count('data-report-key="held:'), 9, "each its own two choices and its skip")
        for key in ("a", "c", "e"):
            # each its own "Chat about this", with its key (2026-11-28: no box of its own)
            self.assertIn(f'&quot;key&quot;:&quot;held:{key}&quot;', group.replace('"', "&quot;"))
        self.assertIn("&quot;title&quot;:&quot;Which chat model?&quot;", group, "says which thing it is about")
        self.assertIn('data-report-n="3"', group, "by its place in the part")
        self.assertNotIn("A thing of no project", group)
        self.assertGreater(folded.index("A thing of no project"), folded.index("Which listing name?"), "the rest after")
        self.assertNotIn('class="side-report-project">Lumenwick<', group, "its project not said again in its group")


if __name__ == "__main__":
    unittest.main()
