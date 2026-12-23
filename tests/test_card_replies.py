"""A CARD'S OWN QUICK REPLIES (the user, 2026-11-24, of a "Heads up" about a work's question waiting that offered "Got
it / Remind me later / Not needed": "这个快速回复也不对"). A card about a work's question still waiting - linked by the
question's id - carries that question's own answers, each answering it. Words only said are gone (the user,
2026-12-13: "这些的快速回复是不是都没用了"; "把原来通知模型那个要写快速回复的prompt删掉"): neither model writes them, what
one writes is not read, and the panel draws only buttons that do something. Everything here is made up; the models are
fakes."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent.approvals import SCHEMA as HELD_SCHEMA
from personalized_agent.agent.notify_model import NotificationModel
from personalized_agent.agent.work_stage.handoff import HandOff
from personalized_agent.common import card_replies
from personalized_agent.data_manage.storage.database import Database
from personalized_agent.heartbeat.judgment import look as jl

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
CHOICES = ["Apply it yourself", "I will review it first"]


class _Model:
    """Answers by task, in turn; keeps every request."""

    def __init__(self) -> None:
        self.by_task, self.asked = {}, []

    def answer(self, task, said):
        self.by_task.setdefault(task, []).append(said)

    def invoke(self, request, role=None):
        self.asked.append((request, role))
        queue = self.by_task.get(request.task) or []
        said = queue.pop(0) if queue else ""
        return SimpleNamespace(text=said if isinstance(said, str) else json.dumps(said),
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5), stop_reason="end_turn",
                               tool_calls=[], raw_content=None)

    def prompt(self, task):
        return next(request.messages[0]["content"] for request, _role in self.asked if request.task == task)


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-card-replies-"))
        self.db = Database(self.dir / "agent.db")
        with self.db.write() as conn:
            conn.executescript(HELD_SCHEMA)

        def done() -> None:
            self.db.close()
            shutil.rmtree(self.dir, ignore_errors=True)
        self.addCleanup(done)

    def hold(self, ident, choices=CHOICES, run="", status="open", stage=None):
        payload = {"run": run, "question": "Apply the patch to the made-up public repo, or will you look first?",
                   "why": "it changes a public repo", "title": "The made-up replication check"}
        if choices:
            payload["choices"] = list(choices)
        if stage:
            payload["work_stage"] = dict(stage)
        self.db.execute("INSERT INTO approvals_held (id, at, source, kind, title, payload, status) VALUES "
                        "(?, ?, 'work', 'work_question', ?, ?, ?)",
                        (ident, datetime.now(timezone.utc).isoformat(), payload["question"], json.dumps(payload),
                         status))


class NotificationModelCardsTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.model, self.told = _Model(), []
        self.handoff = HandOff(self.dir / "handoff")

        def relay(builtin, title, message, **said):
            self.told.append({"title": title, "message": message, **said})
            return SimpleNamespace(id=f"note_{len(self.told)}")
        self.notify = NotificationModel(
            {}, self.model, lambda step: SimpleNamespace(context=lambda now=None: ""), self.dir / "notify",
            handoff=self.handoff, relay=relay, notifications=SimpleNamespace(db=self.db, get=lambda _id: None))

    def report(self, run="run_a"):
        return self.handoff.add("deliverable", {
            "source": "session", "project": "proj_x", "project_title": "A made-up paper", "todos": ["td-1"],
            "items": [{"todo": "td-1", "text": "Check the replication"}], "status": "needs the user",
            "summary": "The dry run is done; a patch waits.", "run": run, "left": ["look at the patch"],
            "hints": {"urgent": False, "say": "now", "waits_for_user": True}})

    def told_now(self, entry, **more):
        self.model.answer("notify_model", {"decisions": [dict({
            "id": entry["id"], "decision": "now", "target": "", "title": "The patch waits",
            "say": "The replication check made a patch; it waits for you.", "why": "it needs you"}, **more)]})
        record = self.notify.run_batch()
        self.assertEqual(len(self.told), 1, record)
        return self.told[0]["metadata"], record

    def test_the_model_is_not_asked_for_replies_and_any_written_are_not_read(self) -> None:
        meta, record = self.told_now(self.report(), replies=["Looks good", "Not right"])
        self.assertNotIn("quick", meta)
        self.assertNotIn("replies", record["decided"][0])
        self.assertNotIn("about_question", meta)
        prompt = next(request.system for request, _role in self.model.asked if request.task == "notify_model")
        self.assertNotIn('"replies"', prompt)
        self.assertNotIn("QUICK REPLIES", prompt)
        self.assertIn('"question": when the card is about one of the QUESTIONS WAITING', prompt, "the question kept")

    def test_a_card_about_an_open_question_carries_its_answers(self) -> None:
        self.hold("ap_q1")
        meta, _record = self.told_now(self.report(run="run_other"), question="ap_q1", replies=["Got it"])
        self.assertEqual([one["label"] for one in meta["quick"]], CHOICES)
        self.assertEqual(meta["quick"][0]["path"], "/api/approvals/decide")
        self.assertEqual(meta["quick"][0]["body"], {"key": "held:ap_q1", "yes": True, "text": CHOICES[0]})
        self.assertEqual(meta["about_question"], {"held": "ap_q1"})
        prompt = self.model.prompt("notify_model")
        self.assertIn("ap_q1", prompt, "the questions waiting are shown by id")
        self.assertIn(CHOICES[1], prompt)

    def test_linked_by_its_run_without_being_named(self) -> None:
        self.hold("ap_q2", run="run_b")
        meta, _record = self.told_now(self.report(run="run_b"), replies=["Looks good"])
        self.assertEqual(meta["quick"][1]["body"], {"key": "held:ap_q2", "yes": True, "text": CHOICES[1]})

    def test_a_question_with_no_choices_no_buttons(self) -> None:
        self.hold("ap_q3", choices=None)
        meta, _record = self.told_now(self.report(), question="ap_q3", replies=["Got it"])
        self.assertEqual(meta["quick"], [], "the box under it answers")

    def test_an_id_not_listed_or_answered_is_not_linked(self) -> None:
        self.hold("ap_q4", status="approved")
        meta, record = self.told_now(self.report(), question="ap_q4", replies=["Thanks"])
        self.assertEqual(record["decided"][0]["question"], "", "only a question shown to it, by id")
        self.assertNotIn("quick", meta)

    def test_no_replies_written_keeps_the_generic_words(self) -> None:
        meta, record = self.told_now(self.report())
        self.assertNotIn("quick", meta, "the side panel's generic words")
        self.assertNotIn("replies", record["decided"][0])


class HeadsUpCardsTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.models, self.told = SimpleNamespace(small=[], asked=[]), []

        def invoke(request, role=None):
            self.models.asked.append(request)
            said = self.models.small.pop(0) if self.models.small else {}
            return SimpleNamespace(text=json.dumps(said), stop_reason="end_turn", tool_calls=[])
        self.models.invoke = invoke

        def tell(title, message, **said):
            self.told.append({"title": title, "message": message, **said})
            return SimpleNamespace(id=f"n_{uuid.uuid4().hex[:6]}")
        self.judge = jl.Judgment(self.db, self.models, {}, self.dir / "data", tell=tell,
                                 search=lambda _q: {}, fetch=lambda _u: {}, later=lambda job: job())
        self.screen = {"application": "WindowsTerminal.exe", "title": "A made-up terminal",
                       "text": "Should I apply the patch to the made-up public repo?"}

    def heads_up(self, **more):
        self.models.small.append({"heads_up": dict({
            "say": True, "title": "A question waits", "message": "The replication check waits for your answer.",
            "evidence": "apply the patch", "sure": 0.9, "about": "the patch question", "why": "it is stalled"}, **more),
            "recommendation": {"worth": False}, "scam": {"risk": False}})
        self.judge.look(self.screen, datetime.now(timezone.utc))
        self.assertEqual(len(self.told), 1)
        return self.told[0]["metadata"]

    def test_the_look_is_never_given_the_questions_waiting(self) -> None:
        """2026-11-28 ("heads up 只留屏幕内容就行"): shown each minute, the work's questions waiting were taken for
        things to remind of - twelve cards in a day about one; they reach the user through the notification model
        and the approvals."""
        self.hold("ap_h1")
        meta = self.heads_up()
        self.assertNotIn("quick", meta)
        given = json.loads(self.models.asked[0].messages[0]["content"])
        self.assertNotIn("questions_waiting", given)
        self.assertNotIn("questions_waiting", self.models.asked[0].system)

    def test_a_heads_up_is_not_asked_for_replies_and_any_written_are_not_read(self) -> None:
        meta = self.heads_up(replies=["Fixed it", "Not a problem"])
        self.assertNotIn("quick", meta)
        self.assertNotIn("replies", self.models.asked[0].system)
        self.assertNotIn("QUICK REPLIES", self.models.asked[0].system)

    def test_a_heads_up_with_none_keeps_the_generic_words(self) -> None:
        self.assertNotIn("quick", self.heads_up())


class HelpersTests(_Base):
    def test_said_replies(self) -> None:
        self.assertIsNone(card_replies.said_replies(None))
        self.assertEqual(card_replies.said_replies([]), [])
        self.assertEqual(len(card_replies.said_replies(["a", "b", "c", "d", "e"])), 4)

    def test_the_card_it_follows_is_about_the_question(self) -> None:
        self.hold("ap_f1")
        self.db.execute("INSERT INTO notifications (id, created_at, kind, title, message, metadata) VALUES "
                        "(?, ?, 'info', ?, ?, ?)", ("note_q", datetime.now(timezone.utc).isoformat(), "Your agent asks", "Q?",
                         json.dumps({"work_question": {"held": "ap_f1"}})))
        said = card_replies.quick_for(self.db, replies=["Ok"], follows="note_q")
        self.assertEqual(said["about_question"], {"held": "ap_f1"})

    def test_the_question_own_card_uses_the_same_answers(self) -> None:
        self.assertEqual(card_replies.question_quick("h1", ["Send them yourself"]),
                         [{"label": "Send them yourself", "path": "/api/approvals/decide",
                           "body": {"key": "held:h1", "yes": True, "text": "Send them yourself"}}])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ThePanelDrawsThemTests(unittest.TestCase):
    def draw(self, row: dict) -> str:
        notes = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = notes.index("function sideCardQuickHtml(row, kind) {")
        end = notes.index("\n}\n", start) + 3
        script = ("const escapeHtml = (s) => String(s); const SIDE_QUICK = {\"\": [\"Got it\", \"Remind me later\"]};\n"
                  + notes[start:end] + f"\nprocess.stdout.write(sideCardQuickHtml({json.dumps(row)}, ''));")
        return subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                              encoding="utf-8").stdout

    def test_a_reply_with_no_path_is_not_drawn(self) -> None:
        html = self.draw({"id": "n1", "title": "A made-up card", "quick": [{"label": "Fixed it"}]})
        self.assertEqual(html.strip(), "")
        both = self.draw({"id": "n5", "quick": [{"label": "Fixed it"}, {"label": CHOICES[0], "path": "/api/approvals/decide",
                                                                        "body": {"key": "held:h1"}}]})
        self.assertNotIn("Fixed it", both)
        self.assertIn(CHOICES[0], both, "those that do something stay")

    def test_a_reply_with_a_path_posts_it(self) -> None:
        html = self.draw({"id": "n2", "quick": [{"label": CHOICES[0], "path": "/api/approvals/decide",
                                                 "body": {"key": "held:h1", "yes": True, "text": CHOICES[0]}}]})
        self.assertIn('data-quick-path="/api/approvals/decide"', html)
        self.assertNotIn("data-quick-note", html)

    def test_none_and_old(self) -> None:
        self.assertEqual(self.draw({"id": "n3", "quick": []}).strip(), "")
        self.assertEqual(self.draw({"id": "n4"}).strip(), "", "no generic words in their place")
        approval = self.draw({"id": "n6", "approval": {"key": "ap_1"}})
        self.assertIn("Approve", approval)
        self.assertNotIn("Remind me later", approval)


if __name__ == "__main__":
    unittest.main()
