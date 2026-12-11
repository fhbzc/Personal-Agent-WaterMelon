"""A work is not woken by its own doing, nor while it waits; what is only true of one moment is not kept in what a thing
needs done; and no notification is "Other" (the user, 2026-11-29: "为什么弹了两次"; "自己的动作不算新消息"; "等待中不被调度
叫醒"; "重启续跑的说明只用一次"; "能不能不要other这个category"). Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import timedelta

import support  # noqa: F401
from support import ROOT

from test_work_stage import _Stage

from personalized_agent.agent.work_stage import stage as stage_module
from personalized_agent.common.notifications import (CATEGORIES, NEEDS_YOU, WORK_DONE, WORK_UPDATE, category_of,
                                                     waiting_lines)


class NotWokenByItselfTests(_Stage):

    def order(self, *todos):
        return {"items": [{"todo": ident, "text": f"the to-do {ident}"} for ident in todos], "urgent": False,
                "rank": 1, "read_also": []}

    def test_a_todo_its_run_just_set_waiting_is_not_carried_on(self) -> None:
        """18:18:04 a run set its to-do waiting for the user; 18:18:06 the same to-do, queued meanwhile, was carried
        on - and reported the same again."""
        sessions = self.stage.sessions
        sessions.open("proj_h", "Harbour", self.order("td-1"))
        self.assertEqual(sessions.open("proj_h", "Harbour", self.order("td-2")), {"queued": 1})
        self.engine.end("run_1", status="waiting on others")
        self.engine.runs["run_1"]["waits"] = [{"todo": "td-2", "for": "the user's token", "until": "2099-01-01"}]
        reports = sessions.look()
        self.assertEqual(len(reports), 1)
        self.assertEqual(self.engine.carried, [], "not carried on for the to-do it set waiting")
        # Queued and not waiting: carried on, as ever.
        sessions.open("proj_h", "Harbour", self.order("td-3"))
        self.assertEqual(sessions.open("proj_h", "Harbour", self.order("td-4")), {"queued": 1})
        self.engine.end("run_1")
        sessions.look()
        self.assertEqual([one["project"] for one in self.engine.carried], ["proj_h", "proj_h"])

    def test_its_own_doing_is_not_what_its_context_gained(self) -> None:
        self.pictures.append("proj_h", "status", "Status: open -> waiting, by its work session",
                             data={"from": "open", "to": "waiting", "by": "its work session"})
        self.pictures.append("proj_h", "wait begun", "Waiting for the token - not worked meanwhile")
        self.pictures.append("proj_h", "status", "Status: waiting -> open, by the user, in the chat",
                             data={"from": "waiting", "to": "open", "by": "the user, in the chat"})
        self.pictures.append("proj_h", "user's word", "The user said the token is there", words="added it")
        words = self.stage._carry_words("proj_h", self.order("td-1"))
        self.assertIn("The user said the token is there", words)
        self.assertIn("by the user, in the chat", words)
        self.assertNotIn("by its work session", words)
        self.assertNotIn("Waiting for the token", words)
        self.assertTrue(stage_module._own_doing({"source": "work"}))
        self.assertFalse(stage_module._own_doing({"source": "status", "data": {"by": "the user, in the Work panel"}}))

    def test_an_order_waiting_for_room_drops_a_todo_that_began_waiting(self) -> None:
        state = self.stage._state()
        state["waiting"]["proj_h"] = {"project": "proj_h", "title": "Harbour", "urgent": True, "rank": 1,
                                      "items": [{"todo": "td-1", "text": "Send the harbour note"}], "read_also": []}
        self.stage._keep(state)
        self.stage.waits.add("proj_h", "Harbour", "run_0", {"todo": "td-1", "for": "the user's token",
                                                             "until": (self.now + timedelta(days=1)).isoformat(),
                                                             "key": "k1"}, text="Send the harbour note")
        self.stage._allocate()
        self.assertEqual(self.engine.begun, [], "its wait wakes it, not the allocator")
        self.assertNotIn("proj_h", self.stage._state()["waiting"])


class TheUsersDecisionToTheThingTests(_Stage):
    """"拒绝或者不拒绝应该都会wake" - and never a work of its own beside the thing's: its wait ended, that same run on."""

    def _waiting_session(self) -> None:
        sessions = self.stage.sessions
        sessions.open("th_h", "Publish the harbour page", {"items": [{"todo": "th_h", "text": "Publish the page"}],
                                                           "urgent": False, "rank": 1, "read_also": []})
        self.engine.end("run_1", status="waiting on others")
        self.engine.runs["run_1"]["waits"] = [{"todo": "th_h", "for": "the user's token",
                                               "until": (self.now + timedelta(days=1)).isoformat()}]
        for report in sessions.look():
            self.stage._report(report)

    def test_a_background_things_answer_only_marks_it_for_the_work_step(self) -> None:
        """The user, 2026-12-08: "所有后台work, 都先交给工作步骤" - its run had been carried on while the work step, woken
        beside it, closed the thing."""
        self._waiting_session()
        woken = []
        self.stage.on_woken = lambda thing, why: woken.append((thing, why))
        [wait] = self.stage.waits.active()
        self.assertTrue(self.stage.decided("run_1", "No - decline it, and write to the chair"))
        self.assertEqual([one["id"] for one in self.stage.waits.active()], [wait["id"]], "its wait ended by its status")
        self.assertEqual(len(woken), 1)
        self.assertTrue(woken[0][1].startswith(stage_module.DECIDED_WOKEN))
        self.stage._allocate()
        self.assertEqual(self.engine.carried, [], "not carried on by code")
        self.assertIn("No - decline it, and write to the chair", self.stage._came_words("th_h"), "kept whole for it")

    def test_the_work_step_is_told_to_carry_its_work_on(self) -> None:
        from personalized_agent.agent.things import work_step
        self.assertIn(stage_module.DECIDED_WOKEN, work_step.SYSTEM)

    def test_its_wait_ended_and_that_same_run_carried_on_with_the_decision(self) -> None:
        self.stage.chat_owned = lambda thing: True          # a thing of the chat: carried on at once
        woken = []
        self.stage.on_woken = lambda thing, why: woken.append(thing)
        sessions = self.stage.sessions
        sessions.open("th_h", "Publish the harbour page", {"items": [{"todo": "th_h", "text": "Publish the page"}],
                                                           "urgent": False, "rank": 1, "read_also": []})
        self.engine.end("run_1", status="waiting on others")
        self.engine.runs["run_1"]["waits"] = [{"todo": "th_h", "for": "the user's token",
                                               "until": (self.now + timedelta(days=1)).isoformat()}]
        for report in sessions.look():
            self.stage._report(report)
        [wait] = self.stage.waits.active()
        self.assertFalse(self.stage.decided("run_other", "THEY DECLINED IT"), "no thing's run")
        self.assertTrue(self.stage.decided("run_1", "THEY DECLINED IT. Think out why first"))
        self.assertEqual(self.stage.waits.active(), [], "it waits for the token no more")
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], "answered")
        self.stage._allocate()
        self.assertEqual([one["run"] for one in self.engine.carried], ["run_1"], "that same run")
        self.assertIn("THEY DECLINED IT. Think out why first", self.engine.carried[0]["words"])
        self.assertEqual(len(self.engine.begun), 1, "no other run begun beside it")
        self.assertEqual(woken, [], "the work step not woken beside it")

    def test_a_round_asked_for_while_one_goes_follows_it(self) -> None:
        rounds = []
        self.stage._begun = True
        self.addCleanup(setattr, self.stage, "_begun", False)
        real = self.stage._round

        def one_round(now):
            rounds.append(now)
            if len(rounds) == 1:
                self.assertIn("skipped", self.stage.run_round())     # asked for meanwhile
            return {}
        self.stage._round = one_round
        from unittest import mock
        started = []

        class Now:                                                    # the next round run here, not in a thread
            def __init__(self, target=None, **_kw):
                self.target = target

            def start(self):
                started.append(1)
                self.target()
        with mock.patch.object(stage_module.threading, "Thread", Now):
            self.stage.run_round()
        self.stage._round = real
        self.assertEqual(len(rounds), 2, "one more round once it ended")
        self.assertEqual(started, [1])


class OneWayOnTests(unittest.TestCase):
    """"可以续上这个不是各种都应可以吗"."""

    def setUp(self) -> None:
        from support import TemporaryAgent
        from unittest import mock
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.mock = mock
        self.carried, self.continued = [], []
        mock.patch.object(self.app.work, "run_going", return_value=False).start()
        mock.patch.object(self.app, "_carry_on_work", side_effect=lambda *a: self.carried.append(a)).start()
        mock.patch.object(self.app.experience, "unit", return_value={"id": "u"}).start()
        mock.patch.object(self.app.work, "continue_run", create=True,
                          side_effect=lambda run, unit, **k: self.continued.append(run) or {"run": run}).start()
        self.addCleanup(mock.patch.stopall)

    def test_whatever_it_stopped_as_carried_on_in_place(self) -> None:
        from personalized_agent.agent.work.runner import CONTINUABLE, WAITING, WAITING_OTHERS
        self.assertIn(WAITING, CONTINUABLE)
        self.assertIn(WAITING_OTHERS, CONTINUABLE)
        for n, status in enumerate(("waiting on others", "waiting for you", "done", "interrupted", "failed")):
            with self.mock.patch.object(self.app.work, "run", return_value={"status": status, "unit_id": "u"}):
                said = self.app.continue_work(f"run_{n}", "THEY ANSWERED: yes")
            self.assertEqual(said, "resumed", status)
        self.assertEqual(self.carried, [], "never a work apart")

    def test_a_things_run_to_the_work_stage_and_one_let_go_not_at_all(self) -> None:
        with self.mock.patch.object(self.app.work_stage, "decided", return_value=True) as decided:
            self.assertEqual(self.app.continue_work("run_t", "THEY DECLINED IT"), "its thing")
        decided.assert_called_once_with("run_t", "THEY DECLINED IT")
        self.assertEqual(self.continued, [])
        self.app.work.continue_run.side_effect = lambda run, unit, **k: {"error": "a run that is stopped cannot be "
                                                                                    "continued"}
        with self.mock.patch.object(self.app.work, "run",
                                    return_value={"status": "stopped: the user said it is not needed", "unit_id": "u"}):
            self.assertEqual(self.app.continue_work("run_x", "THEY ANSWERED: yes"), "")
        with self.mock.patch.object(self.app.work, "run", return_value={"status": "gone?", "unit_id": "u"}):
            self.assertEqual(self.app.continue_work("run_y", "THEY ANSWERED: yes"), "carried on")


class TheInstructionTests(unittest.TestCase):
    def test_what_is_true_only_now_is_not_kept_in_a_things_instruction(self) -> None:
        from personalized_agent.agent.things.work_step import SYSTEM
        self.assertIn("Never put in it what is true only now", SYSTEM)
        self.assertIn("the app restarted", SYSTEM)


class NoOtherTests(unittest.TestCase):
    """What fell in "Other" was the work's: 78 of a week - 27 questions, ~42 results and follow-ups."""

    def test_each_kind_of_the_works_by_what_it_asks(self) -> None:
        self.assertNotIn("Other", CATEGORIES)
        cases = [({"work_question": {"held": "h1"}}, NEEDS_YOU), ({"action_request": {"id": "areq_1"}}, NEEDS_YOU),
                 ({"question_id": "q1"}, NEEDS_YOU),
                 ({"notify_model": {"notice": "nt_1"}, "work_kind": "needs_you"}, NEEDS_YOU),
                 ({"notify_model": {"notice": "nt_2"}, "work_kind": "done"}, WORK_DONE),
                 ({"notify_model": {"notice": "nt_3"}, "work_kind": "update"}, WORK_UPDATE),
                 ({"delivered": {"run": "run_1", "items": []}}, WORK_DONE),
                 ({"action_request": {"id": "areq_2"}, "work_kind": "done"}, WORK_DONE),
                 ({}, WORK_UPDATE)]
        for metadata, expected in cases:
            self.assertEqual(category_of({"kind": "info", "metadata": metadata}), expected, metadata)
        self.assertEqual(category_of({"kind": "proactive", "metadata": {}}), "Reminders")
        self.assertEqual(waiting_lines({NEEDS_YOU: 1, WORK_DONE: 1, WORK_UPDATE: 1, "Reminders": 1}, lambda t: t),
                         [("notifications", "4 notifications")])

    def test_the_notification_model_says_what_a_card_asks(self) -> None:
        decide = (ROOT / "personalized_agent" / "agent" / "notify_model" / "decide.py").read_text(encoding="utf-8")
        self.assertIn('"kind": "needs_you|done|update"', decide)
        outlet = (ROOT / "personalized_agent" / "agent" / "notify_model" / "outlet.py").read_text(encoding="utf-8")
        self.assertIn('"chat_work", "work_kind"', outlet)
        words = json.loads((ROOT / "personalized_agent" / "api" / "web" / "lang" / "zh.json").read_text(encoding="utf-8"))
        for one in (NEEDS_YOU, WORK_DONE, WORK_UPDATE):
            self.assertIn(one, words)


if __name__ == "__main__":
    unittest.main()
