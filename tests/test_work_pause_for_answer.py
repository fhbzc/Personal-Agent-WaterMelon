"""PAUSED FOR THE USER'S ANSWER (the user, 2026-11-24: "可以" - a work session that had asked them a question went on
re-checking for a file only they could bring, turn after turn). A run with a question of its own open makes no more model
calls as soon as a turn only looks again - or it says it can do nothing until answered; the user's answer carries it on
from where it stopped, told once; "Skip it" carries it on told it is not needed. And no run spins: STALLS_TO_STOP turns in
a row that only look again stop it, noted in its log. A run that moves is never paused. Everything here is made up."""

from __future__ import annotations

import json
import time
import unittest

from support import TemporaryAgent
from test_work_runs import _TwoAgents

from personalized_agent.agent.work import runner
from personalized_agent.agent.work.runner import DONE, STALLED, STALLS_TO_STOP, WAITING_ANSWER, _moved_by

QUESTION = "In the harbour office chat, click tide-table.pdf once so it downloads. Then press Downloaded."


class _Session(_TwoAgents):
    """The quick agent, by a script of turns - each a list of tool calls and what it says at the turn's end. A turn
    begins when the last message is words (the brief, GO ON, the run carried on); its tools' results end it."""

    def __init__(self, turns, resumed=None):
        super().__init__()
        self.turns, self.resumed = list(turns), resumed
        self.calls, self.briefs, self.turn = [], [], None

    def invoke(self, request, role=""):
        from personalized_agent.models.base import ToolCall
        if "on your own" not in (request.system or ""):
            return super().invoke(request, role)
        self.calls.append(request)
        last = request.messages[-1]["content"]
        if isinstance(last, str):                        # a turn begins
            self.briefs.append(last if len(request.messages) > 1 else request.messages[0]["content"])
            first = request.messages[0]["content"]
            if self.resumed is not None and ("THEY ANSWERED" in first or "THEY SKIPPED" in first) and len(
                    request.messages) == 1:
                self.turn = self.resumed
            else:
                self.turn = self.turns.pop(0) if self.turns else ([("list_dir", {"path": "."})], {"done": False})
            tools, said = self.turn
            if tools:
                return self._reply("", [ToolCall(id=f"t{len(self.calls)}_{n}", name=name, arguments=args)
                                        for n, (name, args) in enumerate(tools)])
            return self._reply(json.dumps(dict({"report": "looked", "commit": {"title": "Look", "body": []}}, **said)))
        _tools, said = self.turn
        return self._reply(json.dumps(dict({"report": "a turn", "next": "go on",
                                            "commit": {"title": "A turn", "body": []}}, **said)))


ASK = ("ask_user", {"question": QUESTION, "why": "the review needs the file", "kind": "info",
                    "choices": ["Downloaded", "Later"]})
LOOK = ("list_dir", {"path": "."})
WRITE = ("write_file", {"path": "notes.md", "content": "Tide notes, a made-up draft."})
DONE_TURN = ([("write_file", {"path": "review.md", "content": "The review, made up."})], {"done": True,
                                                                                         "report": "reviewed"})


class _Case(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.app.work.final_checks = False
        # A piece of work kept in Experience, as a work session's is - so it can be carried on.
        made = self.app.experience.store.create_work_project("Harbour survey - work session")
        self.unit = self.app.experience.unit(made["unit_id"])

    def start(self, model):
        self.app.work.models = model
        started = self.app.work.start(self.unit, "review the tide table")
        self.assertNotIn("error", started, started)
        return started["run"]

    def ended(self, run_id, sessions=1):
        for _ in range(600):
            row = self.app.work.run(run_id) or {}
            if not self.app.work.run_going(run_id) and row.get("status") not in ("running", None) \
                    and len((row.get("plan") or {}).get("sessions") or []) >= sessions:
                return row
            time.sleep(0.05)
        self.fail("the run did not end")

    def question(self):
        rows = self.app.db.query("SELECT id, status FROM approvals_held WHERE kind = 'work_question'")
        self.assertEqual(len(rows), 1, rows)
        return dict(rows[0])


class PausedForTheAnswerTests(_Case):
    def test_it_pauses_after_a_turn_that_only_looked_again_and_calls_no_more(self) -> None:
        model = _Session([([ASK], {}), ([LOOK], {})])
        run_id = self.start(model)
        row = self.ended(run_id)
        self.assertEqual(row["status"], WAITING_ANSWER, row["log"][-4:])
        self.assertEqual(len(model.calls), 4, "two turns - the question, then one look - and no more")
        self.assertIn("paused for the user's answer", [one.get("what") for one in row["log"]])
        self.assertEqual(row["plan"]["waiting_on"], [self.question()["id"]])
        time.sleep(0.6)
        self.assertEqual(len(model.calls), 4, "paused: nothing more asked of the model")

    def test_answered_it_goes_on_where_it_stopped_told_once(self) -> None:
        model = _Session([([ASK], {}), ([LOOK], {})], resumed=DONE_TURN)
        run_id = self.start(model)
        self.ended(run_id)
        asked = self.question()
        self.assertTrue(self.app.approvals.decide(f"held:{asked['id']}", True, "Downloaded")["done"])
        row = self.ended(run_id, sessions=2)
        self.assertEqual(row["status"], DONE, row["log"][-4:])
        self.assertEqual([one["id"] for one in self.app.work.runs(self.unit["id"])], [run_id], "the same run, not a new one")
        told = [brief for brief in model.briefs if "THEY ANSWERED: Downloaded" in brief]
        self.assertEqual(len(told), 1, "told the answer once")
        self.assertIn(QUESTION, told[0])
        self.assertTrue((self.app.work.folder_of(self.unit) / "review.md").exists(), "gone on in its own folder")

    def test_skipped_it_goes_on_told_it_is_not_needed(self) -> None:
        model = _Session([([ASK], {}), ([LOOK], {})], resumed=DONE_TURN)
        run_id = self.start(model)
        self.ended(run_id)
        asked = self.question()
        self.assertTrue(self.app.approvals.decide(f"held:{asked['id']}", False)["done"])
        row = self.ended(run_id, sessions=2)
        self.assertEqual(row["status"], DONE, row["log"][-4:])
        told = [brief for brief in model.briefs if "THEY SKIPPED IT - NOT NEEDED" in brief]
        self.assertEqual(len(told), 1)
        self.assertEqual(self.question()["status"], "declined")

    def test_it_says_it_can_do_nothing_until_answered(self) -> None:
        model = _Session([([ASK, WRITE], {"until_answered": True})])
        run_id = self.start(model)
        row = self.ended(run_id)
        self.assertEqual(row["status"], WAITING_ANSWER)
        self.assertEqual(len(model.calls), 2, "one turn")
        self.assertIn("nothing more until answered", row["final"]["reason"])

    def test_a_run_that_moves_is_not_paused(self) -> None:
        model = _Session([([ASK], {}), ([WRITE], {}), ([("write_file", {"path": "more.md", "content": "x"})], {}),
                          DONE_TURN])
        row = self.ended(self.start(model))
        self.assertEqual(row["status"], DONE, row["log"][-4:])
        self.assertNotIn("paused for the user's answer", [one.get("what") for one in row["log"]])


class NoSpinningTests(_Case):
    def test_a_run_that_only_looks_again_stops_after_the_cap(self) -> None:
        model = _Session([([WRITE], {})])               # moves once, then only looks again (no question at all)
        row = self.ended(self.start(model))
        self.assertEqual(row["status"], STALLED, row["log"][-4:])
        self.assertEqual(len(model.calls), 2 * (1 + STALLS_TO_STOP), "the cap: STALLS_TO_STOP turns that did nothing")
        self.assertIn("stopped: no progress", [one.get("what") for one in row["log"]])
        self.assertIn("only looked again", row["final"]["reason"])
        self.assertEqual([one["progress"] for one in row["plan"]["rounds"]],
                         ["went on"] + ["looked again only"] * STALLS_TO_STOP)


class WhatIsProgressTests(unittest.TestCase):
    def test_tools(self) -> None:
        self.assertTrue(_moved_by("write_file", {"result": {"written": "a.md"}}))
        self.assertTrue(_moved_by("hand_over", {"result": {"handed": 1}}))
        self.assertFalse(_moved_by("write_file", {"result": {"error": "refused"}}))
        self.assertFalse(_moved_by("write_file", {"why": "refused before it ran"}))
        for name in ("list_dir", "read_file", "find_user_files", "web_search", "wait_for", "set_waiting"):
            self.assertFalse(_moved_by(name, {"result": {"found": []}}), name)
        self.assertTrue(_moved_by("ask_user", {"result": {"asked": True, "id": "ap_1"}}), "a question new to the user")
        self.assertFalse(_moved_by("ask_user", {"result": {"asked": True, "id": "ap_1", "same_as": "ap_1"}}))
        self.assertFalse(_moved_by("ask_user", {"result": {"asked": False, "answered": "Downloaded"}}))

    def test_the_rule_in_both_ways(self) -> None:
        from pathlib import Path
        source = (Path(runner.__file__)).read_text(encoding="utf-8")
        # (The thorough way's - its last round with no progress - went with it, 2026-12-16: "thorough 可以都删掉".)
        self.assertIn('return self._paused_for_answer(waiting, "it said it can do nothing more until answered"',
                      source)
        self.assertIn(WAITING_ANSWER, runner.CONTINUABLE)
        self.assertNotIn(WAITING_ANSWER, runner.GOES_BACK)
        self.assertIn('"until_answered"', runner.ALONE_SYSTEM)


class WhatIsStillWaitedForTests(unittest.TestCase):
    """2026-12-10: "决定要不要停时，改看公告板" - a run carried on ended "waiting" for what had come two days before: it read its
    own list of the waits it ever set, not the waits' record."""

    def setUp(self) -> None:
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from personalized_agent.agent.work_stage import waits
        self.waits = waits
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.kept = waits.Waits(Path(folder.name))
        self.run = runner.Run.__new__(runner.Run)
        self.run.id, self.run.plan, self.run.instruction = "run_tide", {}, ""
        self.run.owner = SimpleNamespace(save=lambda run: None, work_stage=SimpleNamespace(
            wait_scheduler=SimpleNamespace(waits=self.kept)))
        self.run._note = self.run._event = lambda *a, **k: None

    def set(self, what, at, taken=True):
        wait = {"todo": "th_tide", "for": what, "label": what, "set_at": at, "until": "2030-01-02T18:00:00+00:00"}
        self.run.plan.setdefault("stage_waits", []).append(wait)
        return self.kept.add("th_tide", "Tide", "run_tide", dict(wait, key=f"run_tide|{at}|th_tide")) if taken else wait

    def test_what_came_is_waited_for_no_more(self) -> None:
        old = self.set("the dock check", "2026-12-07T21:48:06+00:00")
        self.assertTrue(self.run._all_waiting())
        self.kept.update(old["id"], self.waits.ARRIVED)
        self.assertEqual((self.run._waits_left(), self.run._all_waiting()), ([], False))
        self.assertEqual(len(self.run.plan["stage_waits"]), 1, "its own list stays, for its report")
        # another one set since: that one, and said so
        self.set("the harbour office's answer", "2026-12-09T22:00:00+00:00")
        self.assertEqual(self.run._paused_for_wait("nothing more"), "waiting on others")
        self.assertIn("the harbour office's answer", self.run.stop_reason)
        self.assertNotIn("dock", self.run.stop_reason)

    def test_one_the_record_has_not_taken_yet_counts(self) -> None:
        old = self.set("the dock check", "2026-12-07T21:48:06+00:00")
        self.kept.update(old["id"], self.waits.ENDED)
        self.set("the new table", "2026-12-09T22:00:00+00:00", taken=False)
        self.assertEqual([one["for"] for one in self.run._waits_left()], ["the new table"])

    def test_one_the_work_step_put_in_its_place_counts(self) -> None:
        self.set("the two stores", "2026-12-07T21:48:06+00:00")
        self.kept.add("th_tide", "Tide", "run_tide", {"todo": "th_tide", "for": "one store alone", "key": "another"})
        self.assertEqual([one["for"] for one in self.run._waits_left()], ["one store alone"])


class EndedWaitingOnOthersTests(_Case):
    """2026-11-26: "对这种waiting的task, 应该是个loop, 每次看，而不是这轮一直卡着" - "如果是认为要等待那就应该挂起等待loop呀".
    A run whose to-dos all wait ends WAITING ON OTHERS with the turn that set the wait; one with a to-do still to work
    goes on with it, and ends so at its first turn that does not move - never "stalled", never a turn spent looking
    again. The wait's own look in code wakes it when what it waits for comes."""

    def test_it_ends_waiting_not_stalled(self) -> None:
        from unittest import mock
        wait = {"todo": "th_made_up", "for": "the harbour office's tide table", "from": "the harbour office",
                "until": "2030-01-02T18:00:00+00:00", "how": "person"}

        def open_questions(run):                        # the wait set as its first turn ends (a session's set_waiting)
            run.plan.setdefault("stage_waits", [dict(wait)])
            return []
        with mock.patch.object(runner.Run, "_open_questions", open_questions):
            model = _Session([([WRITE], {})])
            row = self.ended(self.start(model))
        self.assertEqual(row["status"], runner.WAITING_OTHERS, row["log"][-4:])
        self.assertEqual(len(model.calls), 2, "its only to-do waits: suspended with the turn that set the wait")
        self.assertIn("ended waiting on others", [one.get("what") for one in row["log"]])
        self.assertIn("the harbour office's tide table", row["final"]["reason"])
        self.assertIn(runner.WAITING_OTHERS, runner.CONTINUABLE)

    def test_with_a_to_do_still_to_work_it_goes_on_then_ends_at_its_first_still_turn(self) -> None:
        from unittest import mock
        wait = {"todo": "th_tide", "for": "the harbour office's tide table", "from": "the harbour office"}

        def open_questions(run):
            run.plan.setdefault("stage_waits", [dict(wait)])
            return []
        with mock.patch.object(runner.Run, "_open_questions", open_questions), \
                mock.patch.object(runner.Run, "_session_todos", lambda run: ["th_tide", "th_kelp"]):
            model = _Session([([WRITE], {}), ([("write_file", {"path": "kelp.md", "content": "x"})], {})])
            row = self.ended(self.start(model))
        self.assertEqual(row["status"], runner.WAITING_OTHERS, row["log"][-4:])
        self.assertEqual([one["progress"] for one in row["plan"]["rounds"]], ["went on", "went on", "looked again only"],
                         "two turns that moved, then one that did not - and no more")
        self.assertIn("nothing more to do but wait", row["final"]["reason"])


if __name__ == "__main__":
    unittest.main()
