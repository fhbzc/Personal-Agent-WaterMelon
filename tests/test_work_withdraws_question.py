"""A WORK TAKES BACK ITS OWN QUESTION (the user, 2026-12-12: "这个还没回答的旧问题，在我给了新需求之后，模型为什么不能直接
deactivate这个" - "我觉得这个比较好"): withdraw_question, its own only, open only; settled apart from any answer of the
user's, its card saying why with no buttons, one not yet told never told, a line in its thing's history, and the run
told nothing back. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.approvals import WITHDRAWN
from personalized_agent.agent.work import chat_work as cw
from personalized_agent.agent.work import runner as work_runner
from personalized_agent.agent.work import tools as work_tools


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.carried = []
        self.app.approvals.carriers["work_question"] = self.carried.append
        self.thing = self.app.things.add("Set up the abcitem lantern parade route", status="open")
        self.runs = {"run_parade": {"id": "run_parade", "unit_id": "work_parade",
                                    "plan": {"work_stage": {"project": self.thing["id"]}}},
                     "run_other": {"id": "run_other", "unit_id": "work_other", "plan": {}}}
        self.app.work.run = lambda ident: self.runs.get(ident)

    def held(self, ident):
        row = self.app.db.query_one("SELECT * FROM approvals_held WHERE id = ?", (ident,))
        return dict(row, payload=json.loads(row["payload"] or "{}")) if row else None

    def cards(self, ident):
        return [self.app.notifications.get(row["id"]) for row in self.app.db.query(
            "SELECT id FROM notifications WHERE dedupe_key = ? ORDER BY created_at", (f"work-question:{ident}",))]

    def ask(self, run="run_parade"):
        return self.app.ask_from_work(run, "Is the parade to start at the north gate?", "the route begins there",
                                      choices=["Yes, the north gate", "No, the harbour"])


class TakenBackTests(_Case):
    def test_its_own_open_question_taken_back_with_why(self) -> None:
        ident = self.ask()
        with mock.patch.object(self.app.work_stage, "_log") as noted:
            out = self.app.withdraw_work_question("run_parade", "work_parade", ident,
                                                  "the user moved the start to the harbour in the chat")
        self.assertEqual(out, {"withdrawn": ident})
        row = self.held(ident)
        self.assertEqual(row["status"], WITHDRAWN)
        self.assertEqual(row["payload"]["withdrawn"]["why"], "the user moved the start to the harbour in the chat")
        self.assertEqual(self.carried, [], "nothing told back to the work - it took it back itself")
        self.assertEqual(self.app.work_questions("run_parade", "work_parade"), [], "no longer open to it")
        [card] = self.cards(ident)
        meta = card["metadata"]
        self.assertEqual(meta["ended"]["status"], "withdrawn")
        self.assertIn("the user moved the start to the harbour", meta["ended"]["said"])
        self.assertEqual(meta.get("quick"), [])
        self.assertTrue(card["read"])
        [(args, kwargs)] = noted.call_args_list
        self.assertEqual(args[0], self.thing["id"])
        self.assertIn("Its work took back what it asked", args[1])
        self.assertIn("why: the user moved the start", args[1])
        self.assertEqual(kwargs["data"], {"run": "run_parade", "question": ident})

    def test_by_another_run_of_the_same_work(self) -> None:
        ident = self.ask()
        out = self.app.withdraw_work_question("run_parade_2", "work_parade", ident, "settled by the new plan")
        self.assertEqual(out, {"withdrawn": ident})

    def test_never_another_works_question(self) -> None:
        ident = self.ask()
        out = self.app.withdraw_work_question("run_other", "work_other", ident, "not mine")
        self.assertIn("error", out)
        self.assertEqual(self.held(ident)["status"], "open")
        self.assertNotIn("ended", self.cards(ident)[0]["metadata"])

    def test_never_one_no_longer_open(self) -> None:
        ident = self.ask()
        self.app.db.execute("UPDATE approvals_held SET status = 'approved' WHERE id = ?", (ident,))
        out = self.app.withdraw_work_question("run_parade", "work_parade", ident, "too late")
        self.assertIn("error", out)
        self.assertEqual(self.held(ident)["status"], "approved", "the user's answer stays theirs")

    def test_its_settled_words_and_the_work_cards_state(self) -> None:
        ident = self.ask()
        self.app.withdraw_work_question("run_parade", "work_parade", ident, "moot")
        self.assertIn("Its work took it back", self.app.approvals._settled("held", ident))
        self.assertEqual(cw.QUESTION_ENDED[WITHDRAWN], "withdrawn")


class NotYetToldTests(_Case):
    def test_a_card_waiting_for_a_quiet_moment_is_never_told(self) -> None:
        service = self.app.notify_model
        from personalized_agent.agent.notify_model.service import QUIET_WAIT
        service.store.change(QUIET_WAIT, [], lambda rows: rows.extend([
            {"id": "w1", "said": {"metadata": {"work_question": {"held": "ap_abcitem"}}}},
            {"id": "w2", "said": {"metadata": {"work_question": {"held": "ap_newitem"}}}}]))
        self.assertEqual(service.drop_waiting("ap_abcitem"), 1)
        self.assertEqual([one["id"] for one in service.store.read(QUIET_WAIT, [])], ["w2"])


class TheToolTests(unittest.TestCase):
    def tools(self, hook=None):
        tools = work_tools.WorkTools.__new__(work_tools.WorkTools)
        tools.withdraw_question = hook
        return tools

    def test_it_asks_the_application_with_id_and_why(self) -> None:
        asked = []
        tools = self.tools(lambda ident, why: asked.append((ident, why)) or {"withdrawn": ident})
        out = tools.withdraw_question_now({"id": "ap_abcitem", "why": "  the new  request settles it "})
        self.assertEqual(out["withdrawn"], "ap_abcitem")
        self.assertEqual(asked, [("ap_abcitem", "the new request settles it")])

    def test_without_why_or_where_none_can_be_taken_back(self) -> None:
        self.assertIn("error", self.tools(lambda *_: {"withdrawn": "x"}).withdraw_question_now({"id": "ap_abcitem"}))
        self.assertIn("error", self.tools().withdraw_question_now({"id": "ap_abcitem", "why": "moot"}))
        refused = self.tools(lambda *_: {"error": "not one of this work's own questions"})
        self.assertIn("not one of this work's own", refused.withdraw_question_now({"id": "ap_x", "why": "moot"})["error"])

    def test_offered_and_said_in_what_it_still_has_open(self) -> None:
        import inspect
        self.assertIn('ToolSpec("withdraw_question", WITHDRAW_QUESTION, WITHDRAW_QUESTION_SCHEMA)',
                      inspect.getsource(work_tools.WorkTools._all_specs))
        self.assertIn("Never one whose answer you still need", work_tools.WITHDRAW_QUESTION)
        self.assertIn("withdraw_question its id", work_runner.ASKED_OPEN)


class WiredTests(_Case):
    def test_the_work_reaches_it(self) -> None:
        self.assertEqual(self.app.work.withdraw_work_question, self.app.withdraw_work_question)


if __name__ == "__main__":
    unittest.main()
