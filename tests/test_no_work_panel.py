"""NO WORK PANEL (the user, 2026-11-06): work is followed and opened from To do and Work assigned,
and what was made is always there to open. Made-up work."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from support import ROOT, TemporaryAgent

from personalized_agent.agent.work.runner import Run

WEB = ROOT / "personalized_agent" / "api" / "web"


class ThePageTests(unittest.TestCase):
    def test_no_way_to_it_is_left(self) -> None:
        page = (WEB / "index.html").read_text(encoding="utf-8")
        script = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertNotIn('data-tab="experience"', page)
        for words in (">See it in Work<", "Follow it in Work", "See the latest try in Work",
                      'startsWith("work=")', "see it in Work"):
            self.assertNotIn(words, script, words)


class WhatThereIsToOpenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.drafts = self.agent.app.drafts

    def _made(self, run, readable=lambda _run, path: Path(path)):
        store = SimpleNamespace(workspace=lambda _unit: {})
        app = SimpleNamespace(work=SimpleNamespace(readable_by=readable), experience=SimpleNamespace(store=store))
        return type(self.drafts)._made_by(SimpleNamespace(app=app), run, "u1")

    def test_what_it_handed_over_first(self) -> None:
        said = self._made({"id": "r1", "folder": "/f", "plan": {"handed": [
            {"kind": "email", "title": "Reply to the club"}]}})
        self.assertEqual(said["items"][0]["kind"], "email")

    def test_else_the_deliverable(self) -> None:
        said = self._made({"id": "r1", "folder": "/f", "plan": {"deck": {"deliverables": [
            {"location": "/f/report.docx"}]}}})
        self.assertEqual(said["result"], "/f/report.docx")

    def test_else_its_folder(self) -> None:
        self.assertEqual(self._made({"id": "r1", "folder": "/f", "plan": {}})["result"], "/f")

    def test_only_a_folder_gone_leaves_nothing(self) -> None:
        said = self._made({"id": "r1", "folder": "/f", "plan": {}}, lambda _run, _path: None)
        self.assertEqual(said, {"result": ""})


class TheReportIsTheAnswerTests(unittest.TestCase):
    def _ended(self, **plan):
        run = SimpleNamespace(plan={"last_report": "The tide table is correct.", **plan},
                              unit={"name": "Check the tide table"})
        Run._hand_over_its_report(run)
        return run.plan.get("handed")

    def test_with_nothing_else_to_open(self) -> None:
        item = self._ended()[0]
        self.assertEqual((item["kind"], item["title"], item["text"]),
                         ("answer", "Check the tide table", "The tide table is correct."))

    def test_not_over_what_was_handed_over(self) -> None:
        self.assertEqual(self._ended(handed=[{"kind": "email"}]), [{"kind": "email"}])

    def test_not_where_it_made_files(self) -> None:
        self.assertIsNone(self._ended(changed_files=[__file__]))

    def test_a_report_of_nothing_is_nothing(self) -> None:
        self.assertIsNone(self._ended(last_report=""))


COMMAND = {"id": "act_1", "kind": "action", "title": "Run a command outside the sandbox",
           "what": "tide --update", "why": "It needs the new tables"}
MODEL = {"id": "model_1", "kind": "model", "title": "The model: usage limit reached", "what": ""}


class WorkStatusAsksTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.pending = [COMMAND]
        self.states = [{"run": "r1", "unit": "u1", "debug": False, "state": "waiting_for_you"}]
        self.app.work.live = lambda _run, _since, calls=0: {"pending": list(self.pending)}
        self.app.work.run_states = lambda: list(self.states)
        self.going = [{"state": "ongoing", "run": "r1", "unit": "u1"}]

    def test_a_command_waits_for_the_report(self) -> None:
        """2026-11-12: "作为approve的一环" - with the rest of what is to be approved, not at once; its deadline was the
        old daily agenda's and went with it (2026-11-23)."""
        self.app.tell_work_waiting()
        self.assertEqual(self.app.notifications.recent(), [])

    def test_the_model_in_trouble_told_once_and_it_pops(self) -> None:
        self.pending = [MODEL]
        self.app.tell_work_waiting()
        self.app.tell_work_waiting()
        said = self.app.notifications.recent()
        self.assertEqual(len(said), 1)
        self.assertEqual(said[0]["kind"], "approval")
        self.assertIn("usage limit reached", said[0]["message"])
        self.assertEqual(self.app.notifications.waiting_count(), 0, "not kept in the list")

    def test_a_new_trouble_is_told_too(self) -> None:
        self.pending = [MODEL]
        self.app.tell_work_waiting()
        self.pending = [dict(MODEL, id="model_2", title="The model: signed out")]
        self.app.tell_work_waiting()
        self.assertEqual(len(self.app.notifications.recent()), 2)

    def test_a_debuggers_run_and_one_going_on_tell_nothing(self) -> None:
        self.states = [{"run": "r1", "debug": True, "state": "waiting_for_you"},
                       {"run": "r2", "debug": False, "state": "going"}]
        self.app.tell_work_waiting()
        self.assertEqual(self.app.notifications.recent(), [])


class DraftsKeptTests(unittest.TestCase):
    def test_listed_in_work_assigned_and_not_while_being_written(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        drafts = agent.app.drafts
        kept = drafts.create(text="Fictional errand: a page", source="add")
        other = drafts.create(text="Fictional errand: a note", source="add")
        agent.app.db.execute("UPDATE work_drafts SET status = 'ready', options = ? WHERE id = ?",
                             (json.dumps({"saved": True}), kept["id"]))
        agent.app.db.execute("UPDATE work_drafts SET status = 'ready' WHERE id = ?", (other["id"],))
        listed = drafts.assigned()
        self.assertEqual([one["id"] for one in listed], [kept["id"]])
        self.assertEqual(listed[0]["work"]["versions"][0]["state"], "drafting")


if __name__ == "__main__":
    unittest.main()
