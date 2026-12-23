"""THE WORK STAGE, ITEM 2b (the user, 2026-11-22, the redesign's sections 3, 15, 17, 18, 30, 38): the REVIEWER - a
fresh call of the session's own model at each outside step and at the final deliverable, with the project's md,
work.md and the project's context; a fail sent back with its reasons; three fails at one checkpoint and the run is
stopped, a work instruction written, the to-do handed over "not done, for the user"; the secretary's question asked
of the user's click where the mds say nothing. WAITING TASKS - skipped while they wait, woken at once by an arrival
seen in code, a timeout followed up, then asked once, then a weak no. THE DESIGN LOOP - examples and a spec, rounds
capped at four, every version kept, a path for no renderer. THE USER'S EDITS - a deliverable snapshot at hand-over,
the user's edit kept as a before/after pair for the example library, with no call (the feedback router cut, the user,
2026-11-23). Everything here is made up."""

from __future__ import annotations

import json
import os
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent
from test_work_quick import _Quick
from test_work_stage import _Stage, _todo, _items

from personalized_agent.agent.work import runner as rn
from personalized_agent.agent.work.tools import WorkTools
from personalized_agent.agent.work_stage import design, reviewer, waits as wt
from personalized_agent.agent.work_stage import sessions as sessions_mod
from personalized_agent.agent.work_stage.feedback import Snapshots
from personalized_agent.common import modules
from personalized_agent.common.step_notes import StepNotes
from personalized_agent.models import usage_budget
from personalized_agent.models.base import ToolCall

ACTION_MARK = "before it does something OUTSIDE the computer"
FINAL_MARK = "WHAT A FINISHED PIECE OF ITS WORK HANDS TO"
FAIL = {"passed": False, "problems": [{"check": "preference", "say": "The project's md says never to write to the "
                                                                      "harbour master before Friday."}]}
PASS = {"passed": True, "problems": [], "ask_first": {"needed": False}}
ASK_FIRST = {"passed": True, "problems": [], "ask_first": {
    "needed": True, "kind": "send", "what": "Write to the harbour master for the first time, in your name",
    "why": "work.md and the project's md say nothing of writing to new people"}}
SEND = ("society_write", {"to": "pa-HARB-0001", "subject": "The tide table",
                          "text": "Dear harbour master, here is the tide table we spoke of."})


def _reply(text="", calls=None):
    return _Quick._reply(text, calls)


class _SessionModels(_Quick):
    """The session's worker (the quick way), its outside reviewer and its final reviewer - each answering in turn as
    the test says (the last answer kept)."""

    def __init__(self, outside=(PASS,), final=({"passed": True, "checked": ["note.md"], "problems": []},),
                 action=None, times=1, **kwargs):
        super().__init__(**kwargs)
        self.outside_said, self.final_said = list(outside), list(final)
        self.action, self.times = action, times
        self.outside, self.final, self.turns = [], [], []

    @staticmethod
    def _next(answers):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def invoke(self, request, role=""):
        system = request.system or ""
        if ACTION_MARK in system:
            self.outside.append(request)
            return _reply(json.dumps(self._next(self.outside_said)))
        if FINAL_MARK in system:
            self.final.append(request)
            return _reply(json.dumps(self._next(self.final_said)))
        if "You watch a work agent" in system:
            return _reply(json.dumps({"differs": False}))
        if self.action is not None and "on your own" in system:
            last = request.messages[-1]["content"]
            said = last if isinstance(last, str) else json.dumps(last)
            if "BEFORE YOU START THIS WORK" not in said and "WRITE THE README" not in said:
                self.turns.append(request)
                if len(self.turns) <= self.times:
                    return _reply("", [ToolCall(id=f"a{len(self.turns)}", name=self.action[0],
                                                arguments=dict(self.action[1]))])
                return _reply(json.dumps({"done": True, "report": "Drafted the note to the harbour master.",
                                          "commit": {"title": "Draft the note", "body": []}}))
        said = super().invoke(request, role)
        # WHAT IT MADE, HANDED OVER: nothing handed, nothing reviewed (the user, 2026-12-22: "没有交卡片就不审查").
        made = [one for one in (getattr(said, "tool_calls", None) or []) if one.name == "write_file"]
        if made:
            said.tool_calls = list(said.tool_calls) + [ToolCall(id="h1", name="hand_over", arguments={
                "kind": "file", "title": "The email", "path": made[0].arguments["path"],
                "how": "Open it and send it from your mail.", "check": "The date of the survey."})]
        return said


class _Run(unittest.TestCase):
    """A session's run, in this process, as the work stage begins one: the quick way, its project given."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.unit = {"id": "task-sess-harb", "name": "Harbour survey - work session", "kind": "task", "why": ""}
        self.app.project_pictures.notes("proj_harbour").write_md(
            "Never write to the harbour master before Friday.\n", "the user's rule, for the test")
        from personalized_agent.common.step_notes import steps_root
        self.steps = steps_root(self.app.paths.data_dir)
        StepNotes("work", self.steps).write_md("Stop before contacting people you never wrote to.\n",
                                               "the user's rule, for the test")

    def start(self, models, final_checks=False, call_task="work_session"):
        self.app.work.models = models
        self.app.work.final_checks = final_checks
        said = self.app.work.start(self.unit, "WHAT TO DO NOW:\n  1. to-do td-h1: Send the harbour master the "
                                              "tide table", call_task=call_task,
                                   stage={"project": "proj_harbour", "title": "Harbour survey"})
        self.assertNotIn("error", said, said)
        for _ in range(900):
            runs = self.app.work.runs(self.unit["id"])
            if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                return runs[0]
            time.sleep(0.1)
        self.fail("the run did not end")


class NoOutsideReviewerInARunTests(_Run):
    """The user, 2026-11-30: "只有监督，最后deliverable出来的时候审核一下就行" - a work session's run has no reviewer
    before each outside step any more; its reviewer looks once, at its end (TheFinalReviewerInARunTests). Each step that
    sends still waits for the user's own click where it uses a kept account."""

    def test_an_outside_step_goes_without_a_reviewer_call(self) -> None:
        models = _SessionModels(outside=[FAIL], action=SEND, times=1)
        run = self.start(models)
        self.assertEqual(models.outside, [], "no reviewer was asked before the step")
        back = json.dumps([turn.messages for turn in models.turns], ensure_ascii=False)
        self.assertNotIn("SENT BACK BY THE REVIEWER", back)
        self.assertFalse((run["plan"].get("stage_review") or {}).get("stopped"))


class TheFinalReviewerInARunTests(_Run):

    def test_passed_with_the_mds_given(self) -> None:
        models = _SessionModels()
        run = self.start(models, final_checks=True)
        self.assertEqual(run["status"], rn.DONE, run["log"][-4:])
        self.assertEqual(len(models.final), 1, "the reviewer, in place of the privacy check alone")
        self.assertEqual(models.final[0].task, "work_session_reviewer")
        self.assertIn("Never write to the harbour master before Friday.", models.final[0].messages[0]["content"])

    def test_three_fails_at_the_end_stop_it_for_the_user(self) -> None:
        bad = {"passed": False, "checked": ["email.md"], "problems": [
            {"say": "It names the harbour master's home address.", "severity": "high"}]}
        models = _SessionModels(final=[bad])
        run = self.start(models, final_checks=True)
        self.assertEqual(len(models.final), reviewer.MOST_FAILS)
        self.assertEqual(run["status"], rn.CHECK_FAILED, run["log"][-4:])
        stopped = run["plan"]["stage_review"]["stopped"]
        self.assertEqual((stopped["checkpoint"], stopped["fails"]), (reviewer.FINAL, 3))
        self.assertIn("home address", stopped["reasons"][0])

    def test_small_things_are_fixed_once_and_not_reviewed_again(self) -> None:
        # The user, 2026-12-02: "数字措辞这类小问题让会话顺手改掉，不再审第二遍".
        low = {"passed": True, "checked": ["note.md"], "problems": [
            {"say": "It says 380 changes; there are about 500.", "severity": "low", "file": "note.md"}]}
        models = _SessionModels(final=[low])
        run = self.start(models, final_checks=True)
        self.assertEqual(run["status"], rn.DONE, run["log"][-4:])
        self.assertEqual(len(models.final), 1, "not reviewed again for the small things")
        log = json.dumps(run["log"], ensure_ascii=False)
        self.assertIn("its small things fixed - not reviewed again", log)
        self.assertEqual(run["plan"]["stage_review"]["reviews"], 1)

    def test_the_reviewer_is_told_to_look_at_the_deliverables_only(self) -> None:
        said = " ".join(reviewer.FINAL_SYSTEM.split())
        self.assertIn("HOW IT WAS BUILT IS NOT YOURS TO REVIEW", said)
        self.assertIn("ONLY TO CHECK A PARTICULAR CLAIM OF A DELIVERABLE", said)


class TheDeliverablesReviewedTests(unittest.TestCase):
    """What the session's reviewer is given, and when it looks again (the user, 2026-12-02)."""

    def test_the_deliverables_folder_else_all_but_evidence_and_readme(self) -> None:
        root = Path("work") / "proj"
        made = [str(root / "deliverables" / "note.md"), str(root / "evidence" / "compare.py"), str(root / "README.md")]
        self.assertEqual(rn._deliverables_of(made), [made[0]])
        self.assertEqual(rn._deliverables_of(made[1:] + [str(root / "plan.md")]), [str(root / "plan.md")])

    def test_unchanged_deliverables_print_the_same(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            one = Path(folder) / "note.md"
            one.write_text("Dear harbour master", encoding="utf-8")
            first = rn._prints_of([str(one)], "handed: the note")
            self.assertEqual(first, rn._prints_of([str(one)], "handed: the note"))
            one.write_text("Dear harbour master,", encoding="utf-8")
            self.assertNotEqual(first, rn._prints_of([str(one)], "handed: the note"))


class TheSecretaryAloneTests(unittest.TestCase):
    """The user, 2026-11-30: "只把'秘书式提问'加回来：后台工作和聊天工作第一次用你的名义联系某个人、或者涉及钱、承诺、撤不回的事时，
    先弹卡等你点。其他照旧不审" - "可以的"."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.requests = self.agent.app.action_requests
        self.book, self.calls, self.said = {}, [], []
        self.answer = {"ask_first": {"needed": False}}

    def check(self):
        def call(request):
            self.calls.append(request)
            if isinstance(self.answer, Exception):
                raise self.answer
            return _reply(json.dumps(self.answer))

        def ask(args):
            return self.requests.request(args["kind"], args["what"], args["why"], args["does"], run="run_u1")
        return reviewer.SecretaryCheck(self.book, call, lambda: "THE RULES", lambda: "THE WORK", self.requests, ask,
                                       lambda why: None, lambda: None, run_id="run_u1")

    def test_only_a_society_step_and_only_the_secretarys_question(self) -> None:
        check = self.check()
        self.assertIsNone(check("use_account", {"action": "click", "target": "Send"}), "its click holds it already")
        self.assertIsNone(check("calendar_add", {"title": "Tide walk"}), "their own calendar")
        self.assertEqual(self.calls, [])
        self.assertIsNone(check(*SEND), "a secretary would just do it: it goes")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0].system, reviewer.SECRETARY_SYSTEM)
        given = json.loads(self.calls[0].messages[0]["content"])
        # WRITING TO SOMEONE FOR THE FIRST TIME IS THE AGENT'S OWN JUDGEMENT (the user, 2026-12-16): not asked of the
        # secretary, nor a fact it is given.
        self.assertNotIn("written_to_them_before", given)
        self.assertNotIn("for the FIRST time", reviewer.SECRETARY_SYSTEM)
        self.assertIn("for the first time too - is not one of these", reviewer.SECRETARY_SYSTEM)
        self.assertIsNone(check(*SEND), "the same step again: no second call")
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(reviewer.SecretaryCheck.reviews_content, "the Society's own review of the message stays")

    def test_a_first_message_held_for_the_click_then_goes(self) -> None:
        from personalized_agent.common.action_requests import APPROVED
        self.answer = {"ask_first": {"needed": True, "kind": "send", "what": "Write to the harbour master",
                                     "why": "the first time in your name"}}
        check = self.check()
        held = check(*SEND)
        self.assertIn("A SECRETARY WOULD CHECK THIS WITH THE USER FIRST", held["error"])
        self.assertEqual(self.requests.get(held["held"])["kind"], "send")
        self.requests.answer_by_click(held["held"], True)
        self.assertEqual(self.requests.get(held["held"])["status"], APPROVED)
        self.assertIsNone(check(*SEND), "approved by the click: it goes")

    def test_not_to_be_judged_asked_not_guessed(self) -> None:
        self.answer = RuntimeError("no model")
        held = self.check()(*SEND)
        self.assertIn("held", held)
        self.assertIn("could not be judged", self.requests.get(held["held"])["why"])


class OutsideReviewUnitTests(unittest.TestCase):
    """The checkpoint itself, its calls faked."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.requests = self.agent.app.action_requests
        self.book, self.stopped, self.calls = {}, [], []
        self.answers = [PASS]

    def review(self):
        def call(request):
            self.calls.append(request)
            return _reply(json.dumps(self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]))

        def ask(args):
            return self.requests.request(args["kind"], args["what"], args["why"], args["does"], run="run_u1")
        return reviewer.OutsideReview(self.book, call, lambda: "THE RULES", lambda: "THE WORK", self.requests, ask,
                                      self.stopped.append, lambda: None, run_id="run_u1")

    def test_what_is_an_outside_step(self) -> None:
        self.assertEqual(reviewer.outside_kind("society_write", {}), "send")
        # A MESSAGE IN A GROUP, work's since the chat hands it over (2026-12-05): a send, the secretary's question too.
        self.assertEqual(reviewer.outside_kind("society_group_write", {}), "send")
        self.assertIn("society_group_write", reviewer.SECRETARY_STEPS)
        self.assertEqual(reviewer.outside_kind("use_account", {"action": "chrome_web_store_submit"}), "publish")
        self.assertEqual(reviewer.outside_kind("use_account", {"action": "click", "target": "Send"}), "send")
        self.assertEqual(reviewer.outside_kind("use_account", {"action": "click", "target": "Next"}), "")
        self.assertEqual(reviewer.outside_kind("use_account", {"action": "api_request", "method": "GET"}), "")
        self.assertEqual(reviewer.outside_kind("use_account", {"action": "api_request", "method": "POST"}), "other")
        self.assertEqual(reviewer.outside_kind("use_account", {"action": "login"}), "", "the click holds it already")
        self.assertEqual(reviewer.outside_kind("write_file", {"path": "x"}), "")

    def test_not_an_outside_step_no_call(self) -> None:
        self.assertIsNone(self.review()("read_file", {"path": "a.md"}))
        self.assertEqual(self.calls, [])

    def test_approved_by_the_click_the_same_step_goes_declined_not(self) -> None:
        self.answers = [ASK_FIRST]
        check = self.review()
        held = check(*SEND)
        self.assertIn("A SECRETARY WOULD CHECK", held["error"])
        ident = held["held"]
        self.assertIn("WAITING FOR THE USER'S CLICK", check(*SEND)["error"], "not before the click")
        self.requests.answer_by_click(ident, True)
        self.assertIsNone(check(*SEND), "approved: let through")
        self.assertEqual(len(self.calls), 1, "no other review for the approved step")
        # Another step, declined.
        other = ("society_write", dict(SEND[1], to="pa-FERRY-0002"))
        held = check(*other)
        self.requests.answer_by_click(held["held"], False)
        self.assertIn("declined", check(*other)["error"])

    def test_unreadable_lets_nothing_through(self) -> None:
        self.answers = ["not json at all"]
        check = self.review()
        self.calls.clear()
        said = check(*SEND)
        self.assertIn("SENT BACK", said["error"])
        self.assertIn("could not be read", said["error"])

    def test_the_tools_hold_the_step_and_halt_after_three(self) -> None:
        self.answers = [FAIL]
        check = self.review()
        tools = WorkTools(self.agent.app.runtime)
        ran = []
        tools.handlers["society_write"] = lambda args: ran.append(args) or {"sent": "m1"}
        tools.before_outside = check
        tools.halted = lambda: bool(self.stopped)
        for _ in range(3):
            said = tools.call(*SEND)
        self.assertEqual(ran, [], "never done")
        self.assertIn("STOPPED BY THE REVIEWER", said["error"])
        self.assertEqual(len(self.stopped), 1)
        self.assertIn("stopped", tools.call("read_file", {"path": "x"})["error"], "every tool refuses after")

    def test_the_work_instruction(self) -> None:
        report = {"project": "proj_harbour", "project_title": "Harbour survey", "run": "run_1",
                  "items": [{"todo": "td-h1", "text": "Send the tide table"}], "summary": "Drafted the note.",
                  "deliverable": [{"title": "note.md", "where": "/agent_work/note.md"}], "where": "/agent_work",
                  "left": ["the date"]}
        from datetime import datetime, timezone
        path = reviewer.work_instruction(report, {"checkpoint": "an outside step", "fails": 3,
                                                  "reasons": ["Not before Friday."]},
                                         Path(self.agent.dir) / "instructions", datetime.now(timezone.utc))
        text = path.read_text(encoding="utf-8")
        for words in ("Send the tide table", "Not before Friday.", "/agent_work/note.md", "the date",
                      "sent back an outside step 3 times"):
            self.assertIn(words, text)


class _Here(_Stage, unittest.TestCase):
    """The work stage's harness (tests/test_work_stage.py), as a base of this file's own."""


class HandedOverWithTheReviewersLastPointsTests(_Here):
    """2026-12-08: "卡在上限时，交付给你并附上没解决的问题 ... 这个可以的"."""

    def test_at_the_final_check_handed_over_with_its_last_points_beside_it(self) -> None:
        made = Path(self.agent.dir) / "deliverables"
        made.mkdir()
        (made / "jobs.docx").write_bytes(b"x")
        self.stage.sessions.open("proj_h", "Harbour", {"items": [{"todo": "td-1", "text": "List the harbour jobs"}],
                                                      "urgent": False, "rank": 1})
        self.engine.end("run_1", status=rn.CHECK_FAILED, report="Sixteen jobs listed.",
                        handed=[{"kind": "file", "title": "jobs.docx", "path": str(made / "jobs.docx")}])
        handed = []
        self.engine.hand = lambda run, item: handed.append((run, item)) or True
        self.engine.runs["run_1"]["review"] = {"stopped": {
            "checkpoint": reviewer.FINAL, "fails": 3, "reasons": ["[reviewer] an old round's point"],
            "last": [{"say": "[reviewer] The pier link opens another job.", "severity": "high", "file": "jobs.docx"},
                     {"say": "[reviewer] The pay is from a listing, not the posting.", "severity": "medium"}]}}
        self.stage.look()
        self.assertEqual(self.stage.handoff.entries(["not_done"]), [], "not put aside")
        [entry] = self.stage.handoff.entries(["deliverable"])
        points = made / sessions_mod.OPEN_POINTS_FILE
        text = points.read_text(encoding="utf-8")
        self.assertIn("1. (high) [reviewer] The pier link opens another job.", text)
        self.assertIn("In: jobs.docx", text)
        self.assertIn("The pay is from a listing", text)
        self.assertNotIn("an old round's point", text, "its last round only")
        self.assertIn(str(points), [one["where"] for one in entry["deliverable"]])
        self.assertTrue(entry["left"][0].startswith("Still unverified or disputed (2)"))
        self.assertIn("The pier link opens another job.", entry["summary"])
        # "也做 作为一个特殊deliverable": on the run's own list too, each point a thing to check.
        [(run, item)] = handed
        self.assertEqual(run, "run_1")
        self.assertEqual((item["special"], item["path"], item["title"]),
                         ("open points", str(points), sessions_mod.OPEN_POINTS_TITLE))
        self.assertEqual(len(item["check"]), 2)
        self.assertTrue(item["ready"])

    def test_put_on_an_ended_runs_list_and_marked_in_the_panel(self) -> None:
        import json as _json
        self.app.db.execute("INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, "
                            "final, started_at, updated_at) VALUES ('r9', 'u1', 'Jobs', ?, 'check failed', '', ?, "
                            "'[]', '{}', '2026-12-08', '2026-12-08')",
                            (str(self.agent.dir), _json.dumps({"handed": [{"kind": "file", "title": "jobs.docx",
                                                                            "path": "x"}]})))
        self.assertTrue(self.app.work.add_handed("r9", {"kind": "file", "title": "Still unverified or disputed",
                                                        "special": "open points", "path": "y"}))
        items = self.app.work.run("r9")["plan"]["handed"]
        self.assertEqual([one["title"] for one in items], ["jobs.docx", "Still unverified or disputed"])
        self.assertFalse(self.app.work.add_handed("nope", {"kind": "file", "title": "z"}))
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        notes = (root / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('const special = one.special === "open points"', notes)
        routes = (root / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertEqual(routes.count('**({"special": str(one["special"])} if one.get("special") else {})'), 2)
        record = (root / "agent" / "work_stage" / "work_record.py").read_text(encoding="utf-8")
        self.assertIn('found[key]["special"] = str(item["special"])', record)

    def test_an_outside_step_stopped_is_still_not_done(self) -> None:
        report = {"review": {"stopped": {"checkpoint": "an outside step", "fails": 3, "reasons": ["x"]}},
                  "deliverable": [{"title": "a", "where": str(self.agent.dir)}], "left": [], "summary": ""}
        self.assertFalse(sessions_mod.open_points(report, {}))
        nothing = {"review": {"stopped": {"checkpoint": reviewer.FINAL, "fails": 3, "reasons": ["x"]}},
                   "deliverable": [], "left": [], "summary": ""}
        self.assertFalse(sessions_mod.open_points(nothing, {}), "nothing made: not done, as before")

    def test_the_last_round_kept_when_it_stops(self) -> None:
        book = {}
        reviewer.final_stopped(book, 3, [{"say": "a"}], last=[{"say": "b", "severity": "low", "by": "stage"}])
        self.assertEqual(book["stopped"]["last"], [{"say": "b", "severity": "low", "file": ""}])


class NotDoneForTheUserTests(_Here):

    def test_stopped_by_the_reviewer_an_instruction_and_the_queue(self) -> None:
        self.stage.sessions.open("proj_h", "Harbour", {"items": [{"todo": "td-1", "text": "Send the tide table"}],
                                                      "urgent": False, "rank": 1})
        self.engine.end("run_1", status=rn.STOPPED_BY_REVIEW, report="Drafted the note; it was not sent.")
        self.engine.runs["run_1"]["review"] = {"stopped": {"checkpoint": "an outside step", "fails": 3,
                                                           "reasons": ["[preference] Not before Friday."]}}
        self.stage.look()
        entries = self.stage.handoff.entries(["not_done"])
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["status"], "not done, for the user")
        self.assertTrue(Path(entry["instruction"]).is_file())
        self.assertIn("Not before Friday.", Path(entry["instruction"]).read_text(encoding="utf-8"))
        self.assertIn("A work instruction for you", entry["left"][0])
        self.assertEqual(self.stage.handoff.entries(["deliverable"]), [], "not a deliverable")
        self.assertEqual(self.told[0]["id"], entry["id"], "told to the side panel meanwhile")
        log = [one["what"] for one in self.pictures.context("proj_h")["recent"]]
        self.assertTrue(any(one.startswith("Not done, for the user") for one in log), log)
        # ON THE OVERVIEW (item 13): handed back with its work instruction, read only.
        [shown] = self.stage.view()["not_done"]
        self.assertEqual((shown["project"], shown["project_title"], shown["instruction"]),
                         ("proj_h", "Harbour", entry["instruction"]))
        self.assertEqual(shown["stopped"]["reasons"], ["[preference] Not before Friday."])
        self.assertNotIn("A work instruction for you", " ".join(shown["left"]))


class WaitingTests(_Here):

    def setUp(self) -> None:
        super().setUp()
        self.project("proj_harbour", "Harbour survey", [_todo("td-w", "Get the tide readings from the keeper")])
        self.answer(_items(("proj_harbour", "td-w", "session", False, "readings to fetch")))
        self.round()
        self.answer_file = Path(self.agent.dir) / "readings.csv"

    def end_waiting(self, **wait):
        made, why = wt.checked(dict({"label": "a wait", "todo": "td-w", "waits_for": "the keeper's tide readings", "from": "the keeper",
                                     "how": "file", "path": str(self.answer_file)}, **wait), ["td-w"], self.now)
        self.assertEqual(why, "")
        self.engine.end("run_1", status="done", report="Asked the keeper; waiting for the readings.")
        self.engine.runs["run_1"]["waits"] = [made]
        self.stage.look()
        return self.stage.waits.of_todo("td-w")

    def woken(self) -> str:
        """What the session was woken with last - carried on, or begun again (idle past 30 minutes)."""
        said = [one["words"] for one in self.engine.carried] + [one["instruction"] for one in self.engine.begun[1:]]
        self.assertTrue(said, "the session was woken")
        return said[-1]

    def test_skipped_while_waiting_and_woken_by_its_arrival(self) -> None:
        wait = self.end_waiting()
        self.assertIsNotNone(wait)
        log = self.pictures.search("proj_harbour", sources=("wait begun",))
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["data"]["waiting"]["for"], "the keeper's tide readings")
        # ON THE OVERVIEW (item 13): in its project's card, by the project it is of.
        self.assertEqual([(one["project"], one["for"]) for one in self.stage.view()["waits"]],
                         [("proj_harbour", "the keeper's tide readings")])
        # The next round: kept out of the scheduler's call, not worked, not handed over.
        record = self.round()
        self.assertEqual(len(self.model.asked), 1, "no call for a waiting to-do")
        self.assertEqual(self.by_todo(record)["td-w"]["class"], "waiting")
        self.assertIn("waiting for", self.by_todo(record)["td-w"]["outcome"])
        self.assertEqual(self.stage.handoff.entries(["item"]), [])
        self.assertEqual(len(self.engine.begun), 1)
        self.assertEqual(self.engine.carried, [])
        # The file is there: NOT GUESSED IN CODE (the user, 2026-11-26) - the model's checks say when it came.
        self.answer_file.write_text("time,height\n", encoding="utf-8")
        self.stage.look()
        self.assertEqual(self.engine.carried, [], "a file appearing wakes nothing by itself")
        # Its day comes: seen in code - TOLD TO THE WORK STEP TO JUDGE, once (the user, 2026-12-01: "等待调度器就负责
        # 查有没有到了的，有的话直接唤醒工作步骤"); nothing woken by it alone, the wait going on.
        news = []
        self.stage.on_news = lambda thing, why: news.append((thing, why))
        self.stage.waits.update(wait["id"], how="date", until=self.now.isoformat())
        self.stage.look()
        self.stage.look()
        self.assertEqual(len(news), 1, "told once")
        self.assertIn("may have come", news[0][1])
        self.assertEqual(self.engine.carried, [], "nothing woken by it alone")
        self.assertIsNotNone(self.stage.waits.of_todo("td-w"))
        # The work step opens it ("工作步骤结束唤醒会话"): the wait over at once; what came said first to its session
        # when the round carries it on - once.
        self.assertTrue(self.stage.wait_scheduler.opened("td-w", "the work step: its day came"))
        self.assertEqual(self.stage.waits.of_todo("td-w"), None)
        self.assertEqual(len(self.pictures.search("proj_harbour", sources=("wait ended",))), 1)
        carry = self.stage._carry_words("proj_harbour", {"items": []})
        self.assertTrue(carry.startswith("YOUR WAIT IS OVER"), carry[:120])
        self.assertIn("the work step: its day came", carry)
        self.assertNotIn("YOUR WAIT IS OVER", self.stage._carry_words("proj_harbour", {"items": []}), "said once")
        self.assertFalse(self.stage.wait_scheduler.opened("td-w", "again"), "no wait left to end")

    def test_a_new_wait_by_the_work_step_ends_the_one_its_session_set(self) -> None:
        """2026-12-02: the user sent the drafted reply; the work step set the thing waiting for the other side's answer
        - the session's wait ("for you to send it") went on, its follow-up due days later."""
        wait = self.end_waiting()
        self.assertIsNotNone(wait)
        self.assertTrue(self.stage.wait_scheduler.replaced("td-w", "the work step: a new wait - for the keeper's call"))
        self.assertIsNone(self.stage.waits.of_todo("td-w"), "over")
        ended = self.stage.waits.get(wait["id"])
        self.assertEqual(ended["state"], "ended")
        self.assertIn("a new wait", ended["ended_why"])
        self.assertEqual(self.engine.carried, [], "nothing woken")
        self.assertNotIn("YOUR WAIT IS OVER", self.stage._carry_words("proj_harbour", {"items": []}), "nothing told")
        self.assertFalse(self.stage.wait_scheduler.replaced("td-w", "again"), "none left")

    def test_a_new_wait_by_the_work_step_is_kept_in_the_old_ones_place(self) -> None:
        """2026-12-04: a wait in two parts, one came; the work step said "the other alone now" - the old wait ended
        with nothing in its place, its task "stopped" while it still waited."""
        wait = self.end_waiting()
        self.assertTrue(self.stage.wait_scheduler.replaced(
            "td-w", "the work step: a new wait - for the keeper's call",
            new={"for": "the keeper's call about the harbour slot", "from": "the keeper", "label": "keeper's call",
                 "on": "someone else", "until": "2026-12-12T00:00:00+00:00", "check_every_hours": 6}))
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], "ended", "the old one over")
        now = self.stage.waits.of_todo("td-w")
        self.assertIsNotNone(now, "the new one kept in its place")
        self.assertNotEqual(now["id"], wait["id"])
        self.assertEqual((now["label"], now["on"], now["run"], now["project"]),
                         ("keeper's call", "someone else", wait["run"], wait["project"]))
        self.assertEqual(now["until"], "2026-12-12T00:00:00+00:00")
        self.assertEqual(self.engine.carried, [], "nothing woken")

    def test_timed_out_followed_up_then_asked_once_then_a_weak_no(self) -> None:
        self.end_waiting(how="other", path="", until=(self.now + timedelta(hours=1)).isoformat())
        self.now += timedelta(hours=2)
        self.stage.look()
        woken = self.woken()
        self.assertIn("THE WAIT TIMED OUT", woken)
        self.assertIn("as work.md and the project's md say", woken)
        self.assertEqual(self.stage.waits.of_todo("td-w")["state"], wt.FOLLOWED_UP)
        self.engine.end(f"run_{self.engine.n}", report="Reminded the keeper.")
        self.stage.look()
        self.now += timedelta(hours=wt.FOLLOW_UP_HOURS + 1)
        self.stage.look()
        self.assertEqual(len(self.asked), 1, "asked once")
        question, about = self.asked[0]
        self.assertIn("wait longer", question)
        self.assertEqual(about["todo"], "td-w")
        self.now += timedelta(days=1)
        self.stage.look()
        self.assertEqual(len(self.asked), 1, "never again")
        self.now += timedelta(days=wt.ANSWER_DAYS)
        self.stage.look()
        self.assertIsNone(self.stage.waits.of_todo("td-w"))
        ended = self.pictures.search("proj_harbour", sources=("wait ended",))
        self.assertEqual(ended[0]["data"]["how"], "weak no")
        self.assertIn("weak no", self.stage._state()["worked"]["td-w"]["result"])

    def test_the_users_answer_on_the_wait_wakes_it(self) -> None:
        wait = self.end_waiting(how="other", path="", until=(self.now + timedelta(hours=1)).isoformat())
        self.assertTrue(self.stage.answered({"answer": "Wait till Monday", "question": "Wait longer?",
                                             "work_stage": {"project": "proj_harbour", "todo": "td-w",
                                                            "wait": wait["id"]}}))
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ANSWERED)
        self.stage.look()
        self.assertIn("Wait till Monday", self.engine.carried[0]["words"])

    def test_the_tools_arguments(self) -> None:
        self.assertIn("names", wt.checked({"label": "a wait", "todo": "td-w", "waits_for": "x", "how": "person"}, ["td-w"])[1])
        self.assertIn("not one of", wt.checked({"label": "a wait", "todo": "td-z", "waits_for": "x", "how": "date",
                                                "until": "2026-11-30"}, ["td-w"])[1])
        made, why = wt.checked({"label": "a wait", "todo": "td-w", "waits_for": "a date", "how": "date", "until": "2026-11-30"},
                               ["td-w"])
        self.assertEqual(why, "")
        from datetime import datetime
        self.assertEqual(datetime.fromisoformat(made["until"]).astimezone().strftime("%Y-%m-%d %H:%M"),
                         "2026-11-30 18:00", "a day alone: its evening, on this computer's clock")


class ArrivalNeverGuessedInCodeTests(unittest.TestCase):
    """2026-11-26: "除了agentssociety, 其它的代码触发判断是不是都不准" - "agent society是不是trigger也不用了". Code sees only
    the day; a person's word, a letter, a file are the model's to judge (the work step, the Society loop, the waiting
    check)."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.db = self.agent.app.db
        self.waits = wt.Waits(Path(self.agent.dir) / "waits")

    def test_only_the_day(self) -> None:
        wait = self.waits.add("p", "Harbour", "run_1", {"todo": "t", "for": "a time", "how": "person",
                                                         "names": ["Corvin Abelard"], "words": [],
                                                         "until": "2026-12-01"})
        now = "2099-01-01T10:00:00+00:00"
        self.db.execute("INSERT INTO states (id, title, detail, source, about, starts_at, status, created_at, "
                        "updated_at) VALUES ('st_1', 'Email from Corvin Abelard: Thursday works', '', 'agent', "
                        "'user', ?, 'active', ?, ?)", (now, now, now))
        self.assertEqual(self.waits.arrival(wait, self.db), "", "their name in a record is not it coming")
        society = self.waits.add("p", "Harbour", "run_1", {"todo": "t2", "for": "the readings", "how": "society",
                                                            "names": ["pa-KEEP-0003"], "until": "2026-12-01"})
        self.db.execute("INSERT INTO society_messages (id, direction, status, peer_id, peer_name, subject, text, "
                        "created_at, updated_at) VALUES ('sm_1', 'in', 'received', 'pa-KEEP-0003', 'Keeper', "
                        "'Readings', 'attached', ?, ?)", (now, now))
        self.assertEqual(self.waits.arrival(society, self.db), "")
        day = self.waits.add("p", "Harbour", "run_1", {"todo": "t3", "for": "Monday", "how": "date",
                                                        "until": "2026-12-01T18:00:00+00:00"})
        from datetime import datetime, timezone
        self.assertEqual(self.waits.arrival(day, self.db, datetime(2026, 11, 30, tzinfo=timezone.utc)), "")
        self.assertIn("the day came", self.waits.arrival(day, self.db, datetime(2026, 12, 2, tzinfo=timezone.utc)))
        from personalized_agent.society import checker
        self.assertFalse(hasattr(checker.SocietyChecker, "_wake_waits"), "no letter wakes a wait by name and word")

    def test_how_often_it_is_looked_for(self) -> None:
        made, why = wt.checked({"label": "a wait", "todo": "t", "waits_for": "a build", "how": "other", "check_every_hours": 0.2}, [])
        self.assertEqual((why, made["check_every_hours"]), ("", 0.2))
        self.assertEqual(wt.check_hours(None), wt.CHECK_EVERY_HOURS)
        self.assertEqual(wt.check_hours(500), wt.CHECK_MOST_HOURS)
        self.assertEqual(wt.check_hours(0.001), wt.CHECK_LEAST_HOURS)


class AWaitOnItsThingTests(_Here):
    """One list of waits (the user, 2026-11-26): a wait a session set is kept on its thing; the thing woken by the
    model's check wakes the session; the thing closed ends the wait; carried on from the chat, the wait is over; a wait
    that came is never brought back by itself."""

    def setUp(self) -> None:
        super().setUp()
        self.things = {"th_tide": {"id": "th_tide", "status": "open", "waiting": {}}}
        self.stage.thing_of = lambda ident: self.things.get(ident)
        self.stage.thing_waits = lambda ident, waiting: self.things[ident].update(status="waiting", waiting=waiting)
        self.project("th_tide", "Tide readings", [_todo("th_tide", "Get the tide readings from the keeper")])
        self.answer(_items(("th_tide", "th_tide", "session", False, "readings to fetch")))
        self.round()

    def waiting(self):
        made, why = wt.checked({"label": "a wait", "todo": "th_tide", "waits_for": "the keeper's tide readings", "from": "the keeper",
                                "how": "person", "names": ["the keeper"], "check_every_hours": 3}, ["th_tide"],
                               self.now)
        self.assertEqual(why, "")
        self.engine.end("run_1", status=rn.WAITING_OTHERS, report="Asked the keeper; waiting.")
        self.engine.runs["run_1"]["waits"] = [made]
        self.stage.look()
        return self.stage.waits.of_todo("th_tide")

    def test_kept_on_its_thing_and_woken_by_it(self) -> None:
        wait = self.waiting()
        thing = self.things["th_tide"]
        self.assertEqual(thing["status"], "waiting")
        self.assertEqual((thing["waiting"]["for"], thing["waiting"]["check_every_hours"], thing["waiting"]["wait"]),
                         ("the keeper's tide readings", 3, wait["id"]))
        self.stage.look()
        self.assertEqual(self.engine.carried, [], "nothing came")
        # The model saw it come (the work step, the Society loop, the waiting check): its thing woken.
        thing.update(status="open", woken_at="2999-01-01T00:00:00+00:00", woken_why="The keeper sent the readings.")
        self.stage.look()
        self.assertIn("The keeper sent the readings.", self.woken())
        self.assertIsNone(self.stage.waits.of_todo("th_tide"))

    def test_a_wait_in_parts_one_come_the_rest_waits_on_till_its_session_says(self) -> None:
        """The user, 2026-12-01: "每次等到一个就trigger一下，让模型看看" - "说不定模型觉得等到一个就够了，这种模型是可以把等待状态
        消除的"."""
        made, why = wt.checked({"todo": "th_tide", "label": "Keeper's readings", "waits_for": "the keeper's tide readings",
                                "from": "the keeper", "how": "person", "names": ["the keeper"], "on": "someone else",
                                "also": [{"label": "Pick the boat", "on": "you", "waits_for": "the user picks the boat"}]},
                               ["th_tide"], self.now)
        self.assertEqual(why, "")
        self.engine.end("run_1", status=rn.WAITING_OTHERS, report="Asked the keeper; waiting.")
        self.engine.runs["run_1"]["waits"] = [made]
        self.stage.look()
        wait = self.stage.waits.of_todo("th_tide")
        thing = self.things["th_tide"]
        self.assertEqual((thing["status"], thing["waiting"]["on"]), ("waiting", "you"), "a part is the user's")
        # A part may have come, but the work step keeps it waiting (the user, 2026-12-01: "他要是确实觉得应该继续等就不用
        # 触发工作"): marked, still waiting - nothing woken, the wait going on.
        thing.update(woken_at="2999-01-01T00:00:00+00:00", woken_why="The user picked the red boat.")
        self.stage.look()
        self.assertEqual(self.engine.carried, [], "kept waiting: nothing woken")
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.WAITING, "the wait goes on")
        # Its session says the user's part came (waiting_done): the keeper's still awaited, on someone else now.
        said, why = wt.done_checked({"todo": "th_tide", "came": ["Pick the boat"], "why": "the red boat"}, ["th_tide"])
        self.assertEqual(why, "")
        said["at"] = "2999-01-02T00:00:00+00:00"
        self.assertEqual(self.stage.wait_scheduler.done_now(said, "th_tide"), 1)
        left = self.stage.waits.get(wait["id"])
        self.assertEqual(left["state"], wt.WAITING)
        self.assertEqual([one["label"] for one in wt.parts_of(left)], ["Keeper's readings"])
        self.assertEqual(thing["waiting"]["on"], "someone else")
        # And it may end the whole wait - what came being enough.
        over, why = wt.done_checked({"todo": "th_tide", "all": True, "why": "the boat is enough"}, ["th_tide"])
        over["at"] = "2999-01-03T00:00:00+00:00"
        # (said in a later run's report)
        self.assertEqual(self.stage.wait_scheduler.take_done({"project": "th_tide", "waits_done": [over]}), 1)
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ENDED)
        self.assertIn("say which parts came", wt.done_checked({"todo": "th_tide", "why": "x"}, [])[1])

    def test_a_wait_in_parts_opened_by_the_work_step_is_over_its_session_sets_the_rest_again(self) -> None:
        """The user, 2026-12-01: "会话结束之后看看需不需要继续等待，需要的话再去等待调度器注册" - the work step opened it:
        the whole wait over, its session woken told every part, to set waiting again for what is still to come."""
        made, why = wt.checked({"todo": "th_tide", "label": "Keeper's readings", "waits_for": "the keeper's tide readings",
                                "from": "the keeper", "how": "person", "names": ["the keeper"], "on": "someone else",
                                "also": [{"label": "Pick the boat", "on": "you", "waits_for": "the user picks the boat"}]},
                               ["th_tide"], self.now)
        self.engine.end("run_1", status=rn.WAITING_OTHERS, report="Asked the keeper; waiting.")
        self.engine.runs["run_1"]["waits"] = [made]
        self.stage.look()
        wait = self.stage.waits.of_todo("th_tide")
        thing = self.things["th_tide"]
        thing.update(status="open", woken_at="2999-01-01T00:00:00+00:00", woken_why="The user picked the red boat.")
        self.stage.look()
        said = "\n".join(one["words"] for one in self.engine.carried)
        self.assertIn("The user picked the red boat.", said)
        self.assertIn("Pick the boat; Keeper's readings", said, "every part, the user's first")
        self.assertIn("set_waiting again", said)
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ARRIVED)
        carried = len(self.engine.carried)
        self.stage.look()
        self.assertEqual(len(self.engine.carried), carried, "never told twice")

    def test_asking_the_user_keeps_it_waiting_a_follow_up_said_as_one(self) -> None:
        """The user, 2026-12-01: "可以的" - the waiting check's question ended the wait before they answered; its
        follow-up was told "what you waited for has come"."""
        wait = self.waiting()
        thing = self.things["th_tide"]
        thing.update(status="open", **{"class": "unsure"}, question="Wait longer for the keeper?")
        self.stage.look()
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.WAITING, "asking them: still waiting")
        self.assertEqual(self.engine.carried, [])
        thing.update(**{"class": "session"}, why="waited long: draft a short follow-up to the keeper")
        self.stage.look()
        said = self.woken()
        self.assertIn("YOUR WAIT IS OVER", said)
        self.assertIn("waited long: draft a short follow-up to the keeper", said)
        self.assertNotIn("HAS COME", said)

    def test_its_thing_closed_ends_it(self) -> None:
        wait = self.waiting()
        self.things["th_tide"]["status"] = "closed"
        self.stage.look()
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ENDED)
        self.assertEqual(self.engine.carried, [])

    def test_carried_on_from_the_chat_its_wait_is_over(self) -> None:
        """2026-12-05 ("先做B"): the chat brought back what the session waited on (a deploy, done on the
        screen) and carried it on straight - its thing never opened, its wait stood. Now over as it is carried on, said
        first, for the session to set again if it still waits."""
        wait = self.waiting()
        said = self.stage.from_chat("th_tide", "Tide readings",
                                    "THE USER ASKED IN THE CHAT:\nThe keeper read the readings out on the phone.")
        self.assertNotIn("error", said)
        ended = self.stage.waits.get(wait["id"])
        self.assertEqual(ended["state"], wt.ARRIVED)
        self.assertIn("said of it in the chat", ended["arrived"])
        self.assertIsNone(self.stage.waits.of_todo("th_tide"))
        woken = self.woken()
        self.assertIn("YOUR WAIT IS OVER", woken)
        self.assertIn("set_waiting again before you end", woken)
        self.assertIn("read the readings out on the phone", woken)

    def test_a_wait_that_came_is_never_brought_back_by_itself(self) -> None:
        """2026-12-05 ("删掉"): its session ended waiting on others with no new wait - every time the wait that last came
        was brought back, it had come (a person's reply among them) and the session waited on something else."""
        wait = self.waiting()
        thing = self.things["th_tide"]
        thing.update(status="open", woken_at="2999-01-01T00:00:00+00:00", woken_why="The keeper sent the readings.")
        self.stage.look()
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ARRIVED)
        run = f"run_{self.engine.n}"
        self.engine.end(run, status=rn.WAITING_OTHERS, report="Readings in; the chart now waits on the user's screen step.")
        self.stage.look()
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ARRIVED, "came, and stays so")
        self.assertIsNone(self.stage.waits.of_todo("th_tide"), "nothing brought back in its place")

    def test_one_set_before_v4_light_finds_the_thing_its_to_do_became(self) -> None:
        """A wait of an old to-do (td-...) was on no thing: never looked for, never ended (2026-11-26). Its thing found
        by the to-do it was brought in from - closed, the wait ends."""
        app = TemporaryAgent()
        self.addCleanup(app.cleanup)
        thing = app.app.things.add("Check the drafted feedback", status="open")
        app.app.db.execute("UPDATE things SET source = ? WHERE id = ?",
                           ("imported from project p-old, to-do td-old1", thing["id"]))
        self.assertEqual(app.app.work_stage.thing_of("td-old1")["id"], thing["id"])
        self.assertIsNone(app.app.work_stage.thing_of("td-none"))
        self.things["th_tide"] = {"id": "th_tide", "status": "closed", "waiting": {}}
        self.stage.thing_of = lambda ident: self.things["th_tide"] if ident == "td-old1" else None
        wait = self.stage.waits.add("p-old", "Old project", "run_0", {"todo": "td-old1", "for": "a file",
                                                                    "how": "file", "until": "2030-01-01"})
        self.stage.look()
        self.assertEqual(self.stage.waits.get(wait["id"])["state"], wt.ENDED)

    def woken(self) -> str:
        said = [one["words"] for one in self.engine.carried] + [one["instruction"] for one in self.engine.begun[1:]]
        self.assertTrue(said, "the session was woken")
        return said[-1]


class DesignLoopTests(unittest.TestCase):

    def setUp(self) -> None:
        import tempfile
        self.dir = Path(tempfile.mkdtemp(prefix="design-loop-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        self.deck = self.dir / "deliverables" / "talk.pptx"
        self.deck.parent.mkdir(parents=True)
        self.deck.write_bytes(b"a deck")
        self.book, self.drawn = {}, []

        def fake_draw(where, folder, url=False):
            folder.mkdir(parents=True, exist_ok=True)
            page = folder / "page-001.jpg"
            page.write_bytes(b"not really a picture")
            self.drawn.append(where)
            return {"pages": [str(page)], "by": "powerpoint", "of": 1}
        self.loop = design.DesignLoop(self.dir, self.book, readable=lambda path: Path(path),
                                      own=lambda path: self.dir.resolve() in Path(path).resolve().parents,
                                      check_url=lambda url: None, save=lambda: None, draw_with=fake_draw)

    def begin(self):
        return self.loop({"action": "begin", "path": str(self.deck), "kind": "slides",
                          "occasion": {"audience": "the harbour board", "formality": "formal", "length": "10 min"},
                          "examples": [{"where": "/talks/board-2025.pptx", "whose": "the user's own",
                                        "why": "the same board", "borrows": "structure, density"},
                                       {"where": "https://example.org/deck", "whose": "online",
                                        "why": "clear charts", "borrows": "layout"}],
                          "spec": "Ten slides, one claim each, grey charts."})

    def test_examples_and_a_spec_first(self) -> None:
        self.assertIn("examples", self.loop({"action": "begin", "spec": "x", "examples": []})["error"])
        said = self.begin()
        spec = Path(said["spec"])
        self.assertEqual(spec.parent, self.dir / design.DESIGN_DIR, "in the session's own folder")
        self.assertIn("grey charts", spec.read_text(encoding="utf-8"))
        self.assertIn("the harbour board", spec.read_text(encoding="utf-8"))

    def test_rounds_capped_and_every_version_kept(self) -> None:
        self.begin()
        self.assertTrue(self.loop({"action": "render", "path": str(self.deck)})["rendered"])
        self.assertEqual(self.loop({"action": "save", "path": str(self.deck)})["saved"], "v0")
        self.assertIn("fixes", self.loop({"action": "save", "path": str(self.deck)})["error"])
        for n in range(1, design.MOST_ROUNDS + 1):
            self.deck.write_bytes(f"a deck, round {n}".encode())
            said = self.loop({"action": "save", "path": str(self.deck), "fixes": [f"fix {n}"]})
            self.assertEqual(said["saved"], f"v{n}")
        self.assertIn("spent", self.loop({"action": "save", "path": str(self.deck), "fixes": ["more"]})["error"])
        versions = sorted((self.dir / design.DESIGN_DIR / "versions").iterdir())
        self.assertEqual(len(versions), design.MOST_ROUNDS + 1)
        self.assertEqual((versions[-1] / "talk.pptx").read_bytes(), b"a deck, round 4")
        said = design.summary(self.book)
        self.assertEqual(said["rounds"], design.MOST_ROUNDS)

    def test_with_no_renderer_the_loop_goes_on_unseen(self) -> None:
        nothing = {"pdf": False, "powerpoint": False, "word": False, "libreoffice": "", "browser": False}
        with mock.patch.object(design, "renderers", return_value=nothing):
            said = design.draw(str(self.deck), self.dir / "r")
            self.assertEqual(said["by"], "")
            self.assertIn("no PowerPoint", said["why"])
            loop = design.DesignLoop(self.dir, {}, readable=lambda path: Path(path), own=lambda path: True,
                                     check_url=lambda url: None, save=lambda: None)
            out = loop({"action": "render", "path": str(self.deck)})
        self.assertFalse(out["rendered"])
        self.assertIn("without rendering", out["said"])
        self.assertTrue(loop.book["unseen"])

    def test_only_what_is_installed_draws(self) -> None:
        self.assertEqual(design.can_draw("a.pptx", {"powerpoint": False, "libreoffice": "/x/soffice"}),
                         "libreoffice")
        self.assertEqual(design.can_draw("a.html", {"browser": False}), "")
        self.assertEqual(design.can_draw("a.pdf", {"pdf": True}), "pdf")
        self.assertEqual(set(design.renderers()), {"pdf", "powerpoint", "word", "libreoffice", "browser"})


class UserEditsKeptAsPairsTests(_Here):
    """THE FEEDBACK ROUTER CUT (the user, 2026-11-23: "cut the feedback router"): the snapshot at hand-over and the
    minute's cheap compare kept; an edit kept as a before/after pair (and its diff) in the project's examples/ - no
    call, no md, history doc or work.md written, nothing redone, nothing told."""

    def setUp(self) -> None:
        super().setUp()
        self.project("proj_h", "Harbour survey", [_todo("td-1", "Write the note to the board")])
        self.note = Path(self.agent.dir) / "agent_work" / "note.md"
        self.note.parent.mkdir(parents=True, exist_ok=True)
        self.note.write_text("Dear board,\nThe tides were high.\nBest\n", encoding="utf-8")
        self.stage._report({"source": "session", "project": "proj_h", "project_title": "Harbour survey",
                            "run": "run_x", "todos": ["td-1"], "items": [{"todo": "td-1", "text": "the note"}],
                            "status": "done", "done": True, "deliverable": [{"title": "note.md", "kind": "file",
                                                                             "where": str(self.note)}],
                            "where": str(self.note.parent), "left": [], "summary": "Wrote the note.",
                            "hints": {}, "review": {}, "waits": [], "design": {}})

    def edit(self, text):
        self.note.write_text(text, encoding="utf-8")
        later = time.time() + 30
        os.utime(self.note, (later, later))

    def pairs(self):
        folder = self.pictures.folder("proj_h") / "examples"
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def test_snapshot_at_hand_over_and_nothing_kept_till_the_user_edits(self) -> None:
        self.assertEqual(len(self.stage.snapshots.all()), 1)
        self.stage.look()
        self.assertEqual(self.model.asked, [], "unchanged: no call")
        self.assertEqual(self.pairs(), [])

    def test_an_edit_kept_as_a_pair_with_no_call_and_nothing_written_or_told(self) -> None:
        state = self.stage._state()
        state["worked"]["td-1"] = {"at": self.now.isoformat(), "result": "done", "text": "x"}
        self.stage._keep(state)
        md_before = self.pictures.notes("proj_h").md()
        log_before = len(self.pictures.context("proj_h")["recent"])
        self.edit("Dear board,\nThe tides were high.\nWith best regards,\nIrena Vasquez-Holm\n")
        self.assertEqual(self.stage.look()["edits"], 1)
        self.assertEqual(self.model.asked, [], "no call: the feedback router is cut")
        [pair] = self.pairs()
        self.assertIn("Best", (pair / "before.md").read_text(encoding="utf-8"))
        self.assertIn("Irena", (pair / "after.md").read_text(encoding="utf-8"))
        self.assertIn("+With best regards,", (pair / "diff.txt").read_text(encoding="utf-8"))
        about = json.loads((pair / "pair.json").read_text(encoding="utf-8"))
        self.assertEqual((about["project"], about["todos"]), ("proj_h", ["td-1"]))
        # Nothing else: no md, no history doc, no work.md, no change-log word, no redo, nothing told.
        self.assertEqual(self.pictures.notes("proj_h").md(), md_before)
        self.assertEqual(self.pictures.notes("proj_h").entries(), [])
        self.assertEqual(StepNotes("work", self.root).md(), "")
        self.assertEqual(StepNotes("work", self.root).entries(), [])
        self.assertEqual(len(self.pictures.context("proj_h")["recent"]), log_before)
        self.assertIn("td-1", self.stage._state()["worked"], "not redone")
        self.assertFalse(hasattr(self.stage, "feedback_from_chat"), "the chat's words are chat_writes'")
        # An edit is kept once; edited again, a second pair.
        self.stage.look()
        self.assertEqual(len(self.pairs()), 1)
        self.now += timedelta(minutes=5)          # the pair's folder is named by the stage's clock, to the second
        self.edit("The tides were high.\n")
        self.stage.look()
        self.assertEqual(len(self.pairs()), 2)
        self.assertEqual(self.model.asked, [])

    def test_a_redo_said_in_the_chat_works_the_todo_again_at_the_next_round(self) -> None:
        """The chat's words on a piece of work are agent/chat_writes.py's: a redo is the user's word on the to-do,
        class "session" - said after the work was done, the scheduler's next round gives it a session again."""
        from types import SimpleNamespace
        from personalized_agent.agent import chat_writes as cw
        state = self.stage._state()
        state["worked"]["td-1"] = {"at": "2026-11-01T00:00:00+00:00", "result": "done",
                                   "text": "Write the note to the board"}
        self.stage._keep(state)
        said = "Write the note to the board again, shorter."
        answer = json.dumps({"notes": [{"level": "item", "project": "proj_h", "todo": "td-1", "redo": True,
                                        "words": said, "kind": "redo"}]})
        chat_models = SimpleNamespace(invoke=lambda request, role="": SimpleNamespace(
            text=answer, stop_reason="end_turn", tool_calls=[], usage=None))
        writes = cw.ChatWrites(chat_models, self.app.config, Path(self.agent.dir) / "chat_writes_test",
                               lambda step: StepNotes(step, self.root), pictures=self.pictures)
        writes.begin()
        done = writes.after({"conversation_id": "c1", "turn": "t1", "message_id": "m1", "user_ids": ["m0"],
                             "said": said, "answer": "I will.", "tools": []})
        self.assertEqual(len(done["notes"]), 1, done)
        self.answer(_items(("proj_h", "td-1", "small", False, "a short note")))
        item = self.by_todo(self.round())["td-1"]
        self.assertEqual((item["class"], item["by"]), ("session", "user's word"))
        self.assertNotIn("worked already", item.get("outcome") or "")


class SnapshotsTests(unittest.TestCase):

    def test_cheap_compare_size_and_time_first(self) -> None:
        import tempfile
        root = Path(tempfile.mkdtemp(prefix="snapshots-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        one = root / "a.md"
        one.write_text("first\n", encoding="utf-8")
        snaps = Snapshots(root / "snaps")
        self.assertEqual(snaps.take([one], {"project": "p"}), 1)
        self.assertEqual(snaps.edits(), [])
        later = time.time() + 30
        os.utime(one, (later, later))
        self.assertEqual(snaps.edits(), [], "touched, the same words: no edit")
        one.write_text("second\n", encoding="utf-8")
        os.utime(one, (later + 30, later + 30))
        self.assertEqual(snaps.edits(["p"]), [], "its session working: left for later")
        found = snaps.edits()
        self.assertEqual(len(found), 1)
        self.assertIn("+second", found[0]["diff"])
        self.assertEqual(snaps.edits(), [], "told once")


class ModulesAndTiersTests(unittest.TestCase):

    def test_each_new_call_in_work_sessions_with_its_sessions_tier(self) -> None:
        for task in (reviewer.TASK, reviewer.TASK_URGENT):
            self.assertEqual(modules.module_of(task), "work_sessions")
        self.assertEqual(usage_budget.tier_of(reviewer.TASK_URGENT), "important")
        self.assertEqual(usage_budget.tier_of(reviewer.TASK), "background")
        # The feedback router's call is cut (the user, 2026-11-23): no task of it, in no module.
        from personalized_agent.agent.work_stage import feedback
        self.assertFalse(hasattr(feedback, "TASK"))
        self.assertNotIn("work_feedback_router", modules.TASK_MODULE)
        self.assertEqual(reviewer.task_for("work_session_urgent"), reviewer.TASK_URGENT)
        self.assertEqual(reviewer.task_for("work_session"), reviewer.TASK)


if __name__ == "__main__":
    unittest.main()
