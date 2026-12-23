"""THE WORK STAGE (the user, 2026-11-22: the redesign's build item 2a). The work scheduler's one call - a project whose
md says `agent: hands-off` skipped with no call, the md's class over the model's with the conflict logged, each class
its way; the allocator - urgent first, its count from the computer (fake numbers), the subscription's room kept; the
work sessions - carried on, closed when idle with their state written, begun again from the project's context; the
small to-dos in one fresh call, a result each; every result a report in the hand-off queue; Work sessions switched off
- the scheduler still asked (the user, 2026-11-23: "scheudler 不是不能关掉的"), nothing worked, everything to the queue
with its class and urgency; the day's agenda deleted (2026-11-23); a work session's run under its own task, its turns
in one live process. Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.work_stage import allocator as alloc
from personalized_agent.agent.work_stage import scheduler as sched
from personalized_agent.agent.work_stage import sessions as sess
from personalized_agent.agent.work_stage.handoff import HandOff
from personalized_agent.agent.work_stage.small import SmallBatch
from personalized_agent.agent.work_stage.stage import WorkStage
from personalized_agent.common import modules
from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.models import usage_budget


def _usage():
    return SimpleNamespace(input_tokens=200, output_tokens=20)


class _Model:
    """Says what it is told to, call by call (a callable is given the request); keeps every request."""

    def __init__(self, turns):
        self.turns, self.asked = list(turns), []

    def invoke(self, request, role=None):
        self.asked.append(request)
        said = self.turns.pop(0) if self.turns else ""
        if callable(said):
            said = said(request)
        return SimpleNamespace(tool_calls=[], text=said, raw_content=None, usage=_usage(), stop_reason="end_turn")


class _Engine:
    """The work runner, faked: runs begun and carried on, going until told they ended."""

    def __init__(self):
        self.begun, self.carried, self.stopped, self.paused, self.resumed = [], [], [], [], []
        self.runs = {}
        self.n = 0
        self.root = None

    def begin(self, session, instruction, urgent):
        self.n += 1
        run = f"run_{self.n}"
        self.begun.append({"project": session["project"], "instruction": instruction, "urgent": urgent,
                           "read_also": session.get("read_also"), "run": run})
        self.runs[run] = {"going": True, "status": "running", "tokens_in": 1000}
        return {"run": run, "unit": f"unit_{session['project']}", "folder": f"/agent_work/{session['project']}"}

    def carry_on(self, session, words, urgent):
        self.carried.append({"project": session["project"], "words": words, "run": session["run"]})
        self.runs[session["run"]] = {"going": True, "status": "running", "tokens_in": 1500}
        return {"run": session["run"]}

    def end(self, run, status="done", report="Drafted the harbour note.", handed=None, left=None):
        self.runs[run] = {"going": False, "status": status, "tokens_in": 4000, "report": report,
                          "handed": handed or [{"kind": "file", "title": "harbour-note.md", "path": "/x/harbour-note.md"}],
                          "left": left or [], "folder": "/agent_work/x"}

    def state(self, run):
        return dict(self.runs.get(run) or {"going": False, "status": "gone"})

    def stop(self, run):
        self.stopped.append(run)
        self.runs[run] = dict(self.runs.get(run) or {}, going=False, status="not finished")
        return True

    def pause(self, run):
        self.paused.append(run)
        return True

    def resume(self, run):
        self.resumed.append(run)
        return True


def _todo(ident, text, deadline=None, size="one short note", where="/projects/harbour/notes.md"):
    return {"id": ident, "text": text, "state": "open", "where": where,
            "deadline": deadline or {"kind": "unknown", "date": "", "source": "", "reason": ""},
            "size": size, "difficulty": "easy", "basis": "a page of notes"}


def _items(*rows):
    return json.dumps({"items": [dict(zip(("project", "todo", "class", "urgent", "why"), row)) for row in rows]})


class _Stage(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.pictures = self.app.project_pictures
        self.root = steps_root(self.app.paths.data_dir)
        self.engine = _Engine()
        self.now = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
        self.asked = []
        self.told = []
        self.level = "normal"
        self.computer = {"known": True, "total_gb": 16.0, "used_gb": 8.0, "cpu": 10.0, "cores": 8}
        self.model = _Model([])
        self.stage = self._stage()

    def _stage(self) -> WorkStage:
        stage = WorkStage(self.app.config, self.model, self.pictures,
                          notes=lambda step: StepNotes(step, self.root),
                          folder=Path(self.app.paths.data_dir) / "work_stage_test", engine=self.engine,
                          deliver=lambda entry: self.told.append(entry) or True,
                          ask=lambda question, why, about: self.asked.append((question, about)) or "held_1",
                          level=lambda: self.level, resources=lambda: dict(self.computer),
                          clock=lambda: self.now)
        return stage

    def project(self, ident, title, todos, md="", activity=None):
        picture = {"v": 1, "project_id": ident, "title": title, "updated_at": self.now.isoformat(),
                   "one_line": f"{title}, as the records show it", "status": {"state": "active", "text": "going"},
                   "activity": activity or [], "resources": [], "linked": [], "todos": todos, "changes": [],
                   "questions": [], "folders": [str(self.agent.dir)]}
        self.pictures.folders.write_picture(ident, picture, f"# {title}\n")
        if md:
            self.pictures.notes(ident).write_md(md, "the user's rule, for the test")

    def answer(self, text):
        self.model.turns.append(text)

    def round(self):
        return self.stage.run_round(now=self.now)

    def by_todo(self, record):
        return {one["todo"]: one for one in record["items"]}


class SchedulerTests(_Stage):

    def test_a_hands_off_project_is_skipped_by_code_with_no_call(self) -> None:
        self.project("proj_lighthouse", "Lighthouse logbook", [_todo("td-l1", "Copy the logbook pages")],
                     md="agent: hands-off\n\nThe logbook is mine.\n")
        record = self.round()
        self.assertEqual(self.model.asked, [], "no call at all")
        self.assertFalse(record["called"])
        self.assertEqual([one["project"] for one in record["hands_off"]], ["proj_lighthouse"])
        self.assertEqual(self.engine.begun, [])

    def test_the_hands_off_flag_read_from_the_md_header(self) -> None:
        self.assertTrue(sched.hands_off("agent: hands-off\n# Rules\n"))
        self.assertTrue(sched.hands_off("---\nagent: Hands off\n---\nmore"))
        self.assertFalse(sched.hands_off("# Rules\nagent: hands-off\n"), "only in the header")
        self.assertFalse(sched.hands_off("Never contact the keepers: hands-off with them.\n"))
        self.assertEqual(sched.md_classes("mine: td-1, td-2\nsmall: td-3\n\nnotes"),
                         {"td-1": "mine", "td-2": "mine", "td-3": "small"})

    def test_the_md_beats_the_models_class_and_the_conflict_is_logged(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h1", "Write the tide table summary")],
                     md="mine: td-h1\n")
        self.answer(_items(("proj_harbour", "td-h1", "small", False, "a short summary")))
        with self.assertLogs("personalized_agent.agent.work_stage.scheduler", "INFO") as said:
            record = self.round()
        item = self.by_todo(record)["td-h1"]
        self.assertEqual(item["class"], "mine")
        self.assertEqual(item["by"], "md")
        self.assertEqual(record["conflicts"][0]["model"], "small")
        self.assertEqual(record["conflicts"][0]["rule"], "mine")
        self.assertTrue(any("the md wins" in line for line in said.output))
        self.assertEqual(self.engine.begun, [])
        self.assertEqual(len(self.model.asked), 1, "only the scheduler's call - no small batch")

    def test_the_users_word_on_the_item_beats_the_md(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h1", "Write the tide table summary")],
                     md="mine: td-h1\n")
        self.pictures.append("proj_harbour", "user's word", "The user said the agent may do it", words="你来写吧",
                             ref="td-h1", data={"todo": "td-h1", "class": "session"})
        self.answer(_items(("proj_harbour", "td-h1", "mine", False, "the md")))
        item = self.by_todo(self.round())["td-h1"]
        self.assertEqual((item["class"], item["by"]), ("session", "user's word"))
        prompt = self.model.asked[0].messages[0]["content"]
        self.assertIn("你来写吧", prompt, "the user's words go with the item")

    def test_the_call_is_given_the_facts_and_the_mds(self) -> None:
        StepNotes("work_scheduler", self.root).write_md("Evenings: nothing big.\n", "the user's rule")
        StepNotes("work", self.root).write_md("Stop before contacting people.\n", "the user's rule")
        self.project("proj_harbour", "Harbour survey", [_todo("td-h1", "Write the tide table summary", deadline={
            "kind": "firm", "date": "2026-11-24", "source": "/projects/harbour/brief.md", "reason": ""})],
            md="Use the metric units.\n",
            activity=[{"at": "2026-11-23T08:00:00+00:00", "kind": "file", "where": "/projects/harbour/notes.md",
                       "what": "edited notes.md"}])
        self.answer(_items(("proj_harbour", "td-h1", "skip", False, "not now")))
        self.round()
        request = self.model.asked[0]
        self.assertEqual(request.task, "work_scheduler")
        prompt = request.messages[0]["content"]
        for words in ("Evenings: nothing big.", "Stop before contacting people.", "Use the metric units.",
                      "edited notes.md", "deadline firm 2026-11-24", "td-h1"):
            self.assertIn(words, prompt)

    def test_nothing_changed_the_scheduler_is_not_asked_again(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h1", "Phone the harbour master")])
        self.answer(_items(("proj_harbour", "td-h1", "skip", False, "a phone call")))
        self.round()
        record = self.round()
        self.assertEqual(len(self.model.asked), 1)
        self.assertTrue(record.get("reused"))
        self.assertEqual(self.by_todo(record)["td-h1"]["class"], "skip")

    def test_an_unreadable_answer_is_asked_again_once_then_nothing_is_worked(self) -> None:
        self.project("proj_harbour", "Harbour survey", [_todo("td-h1", "Write the tide table summary")])
        self.answer("I think the first one is small.")
        self.answer("still no JSON")
        record = self.round()
        self.assertEqual(len(self.model.asked), 2)
        self.assertEqual(self.by_todo(record)["td-h1"]["class"], "skip")
        self.assertTrue(record["error"])
        self.assertEqual(self.engine.begun, [])


class TheClassesTests(_Stage):

    def setUp(self) -> None:
        super().setUp()
        firm = {"kind": "firm", "date": "2026-11-24", "source": "/projects/harbour/brief.md", "reason": ""}
        self.project("proj_harbour", "Harbour survey", [
            _todo("td-mine", "Revise the survey's discussion section", deadline=firm),
            _todo("td-small", "Draft a two-line reply to the ferry office"),
            _todo("td-sess", "Clean the tide data and redraw the three charts", size="three charts"),
            _todo("td-skip", "Pay the mooring fee", deadline=firm),
            _todo("td-unsure", "Book the survey boat")])
        self.answer(json.dumps({"items": [
            {"project": "proj_harbour", "todo": "td-sess", "class": "session", "urgent": True, "why": "due soon",
             "instruction": "Clean the data, redraw the charts into deliverables/."},
            {"project": "proj_harbour", "todo": "td-small", "class": "small", "urgent": False, "why": "two lines",
             "instruction": "Draft the reply."},
            {"project": "proj_harbour", "todo": "td-mine", "class": "mine", "urgent": False,
             "why": "edited by the user this morning"},
            {"project": "proj_harbour", "todo": "td-skip", "class": "skip", "urgent": False, "why": "paying"},
            {"project": "proj_harbour", "todo": "td-unsure", "class": "unsure", "urgent": False, "why": "unclear",
             "question": "Shall I book the survey boat for Thursday?"}]}))

    def worked(self) -> None:
        """The project's work session ended with its report: its to-dos worked."""
        self.engine.end("run_1", status="done", report="Drafted the reply; cleaned the data.")
        self.stage.look()

    def test_each_class_its_way(self) -> None:
        record = self.round()
        items = self.by_todo(record)
        self.assertEqual([one["todo"] for one in record["items"]][0], "td-sess", "ranked, the most urgent first")
        # The user's own: nothing done; its deadline to the notification model only.
        self.assertEqual(items["td-mine"]["outcome"], "yours: nothing done")
        queued = {one["todo"]: one for one in self.stage.handoff.entries(["item"])}
        self.assertIn("td-mine", queued)
        self.assertIn("deadline", queued["td-mine"]["why"])
        # Not the agent's, time-bound: to the notification model.
        self.assertIn("td-skip", queued)
        # Unsure: asked once.
        self.assertEqual(self.asked[0][0], "Shall I book the survey boat for Thursday?")
        self.assertEqual(self.asked[0][1]["todo"], "td-unsure")
        # Small: a work session as any (the user, 2026-11-26: "取消合批，小事也每件一个 session") - no batch call.
        self.assertNotIn("work_small_batch", [one.task for one in self.model.asked])
        self.assertEqual(items["td-small"]["outcome"], "for its own work session (a small one)")
        # Session: begun, urgent - the project's, with its small one (v4-light: a thing is its own project).
        self.assertEqual([one["project"] for one in self.engine.begun], ["proj_harbour"])
        self.assertTrue(self.engine.begun[0]["urgent"])
        self.assertIn("Clean the tide data", self.engine.begun[0]["instruction"])
        self.assertIn("Draft a two-line reply", self.engine.begun[0]["instruction"])
        to_do = self.engine.begun[0]["instruction"].split("WHAT TO DO NOW", 1)[1].split("THE PROJECT'S CONTEXT")[0]
        self.assertNotIn("Revise the survey", to_do, "nothing of the user's own to do")
        self.assertEqual(self.engine.begun[0]["read_also"], [str(self.agent.dir)], "the user's folders, to read")

    def test_unsure_is_asked_once_and_unanswered_is_a_weak_no(self) -> None:
        self.round()
        self.answer(json.dumps({"items": [{"project": "proj_harbour", "todo": "td-unsure", "class": "unsure",
                                           "why": "still unclear", "question": "Book it?"}]}))
        record = self.round()
        self.assertEqual(len(self.asked), 1, "never asked again")
        self.assertIn("weak no", self.by_todo(record)["td-unsure"]["outcome"])

    def test_the_answer_is_kept_as_the_users_word_on_the_item(self) -> None:
        self.round()
        self.assertTrue(self.stage.answered({"answer": "Yes, Thursday morning", "question": "Book it?",
                                             "work_stage": {"project": "proj_harbour", "todo": "td-unsure"}}))
        words = sched.item_words(self.pictures.search("proj_harbour", sources=("user's word",)))
        self.assertEqual(words["td-unsure"][0]["words"], "Yes, Thursday morning")

    def test_a_todo_worked_already_is_not_worked_again(self) -> None:
        self.round()
        self.worked()
        self.answer(json.dumps({"items": [{"project": "proj_harbour", "todo": "td-small", "class": "small",
                                           "why": "two lines"}]}))
        record = self.round()
        self.assertIn("worked already", self.by_todo(record)["td-small"]["outcome"])
        self.assertEqual(len(self.engine.begun), 1, "no session for it again")

    def test_nor_once_its_picture_is_written_again_in_the_display_language(self) -> None:
        # The picture written in the display language (the user, 2026-11-23): an English one written again in Chinese
        # words its to-dos anew - the same to-do, by its id, no new work.
        self.round()
        self.worked()
        picture = self.pictures.folders.picture("proj_harbour")
        for todo in picture["todos"]:
            if todo["id"] == "td-small":
                todo["text"] = "给渡轮办公室起草一封两行的回复"
        picture["language"] = "zh"
        self.pictures.folders.write_picture("proj_harbour", picture, "# Harbour survey\n")
        self.answer(json.dumps({"items": [{"project": "proj_harbour", "todo": "td-small", "class": "small",
                                           "why": "two lines"}]}))
        record = self.round()
        self.assertIn("worked already", self.by_todo(record)["td-small"]["outcome"])
        self.assertEqual(len(self.engine.begun), 1, "no session for it again")

    def test_a_todo_worded_anew_in_the_same_language_is_worked_again(self) -> None:
        from personalized_agent.agent.work_stage.stage import _same_todo
        self.assertTrue(_same_todo("Draft the reply", "Draft the reply"))
        self.assertTrue(_same_todo("Draft the reply", "起草回复"))
        self.assertFalse(_same_todo("Draft the reply", "Draft the reply and the invoice"))
        self.assertFalse(_same_todo("起草回复", "起草回复和发票"))


class AllocatorTests(unittest.TestCase):
    """HOW MANY AT ONCE BY A SHARE OF THE COMPUTER (the user, 2026-11-23: "这个要根据电脑资源算个百分比，而不是固定cap")."""

    def test_the_count_comes_from_a_share_of_the_computer(self) -> None:
        computer = {"known": True, "total_gb": 16.0, "used_gb": 8.0, "cpu": 10.0, "cores": 8}
        # 80% of 16 GB is 12.8: 8 + 1.5 x 3 = 12.5 stays under it, a fourth would not.
        self.assertEqual(alloc.room(computer)["more"], 3)
        self.assertEqual(alloc.room(computer, session_gb=4.0)["more"], 1, "by the session's measured size")
        self.assertEqual(alloc.room(dict(computer, used_gb=11.5))["more"], 0, "11.5 + 1.5 is not under 12.8")
        self.assertEqual(alloc.room(computer, memory_percent=95.0)["more"], 4, "the share the user set")
        self.assertEqual(alloc.room(dict(computer, cpu=85.0))["more"], 0, "the processors at 80% or more")
        self.assertTrue(alloc.room(dict(computer, cpu=85.0))["busy"])
        self.assertEqual(alloc.room(dict(computer, cpu=85.0), cpu_percent=90.0)["more"], 3)
        # No fixed count: a big computer, many.
        self.assertEqual(alloc.room({"known": True, "total_gb": 256.0, "used_gb": 16.0, "cpu": 5.0})["more"], 64)
        self.assertEqual(alloc.room({"known": False})["more"], alloc.FIXED_SESSIONS, "without psutil: one")
        self.assertEqual(alloc.room({"known": False}, going_sessions=1)["more"], 0)
        self.assertEqual((alloc.MEMORY_PERCENT, alloc.CPU_PERCENT), (80.0, 80.0))

    def test_a_sessions_size_is_measured_from_those_going(self) -> None:
        computer = {"known": True, "total_gb": 16.0, "used_gb": 8.0, "cpu": 10.0}
        measured = {"gb": None}
        allocator = alloc.Allocator(lambda: dict(computer), sizes=lambda: [101, 102],
                                    measure=lambda pids: measured["gb"])
        plan = allocator.plan([{"project": "p_one", "urgent": False, "rank": 1}], [])
        self.assertEqual((plan["session_gb"], plan["measured"]), (alloc.SESSION_GB, False), "the default till measured")
        measured["gb"] = 3.0
        plan = allocator.plan([{"project": "p_one", "urgent": False, "rank": 1}], [])
        self.assertEqual((plan["session_gb"], plan["measured"], plan["more"]), (3.0, True, 1))
        measured["gb"] = None
        self.assertEqual(allocator.expected_gb(), 3.0, "the latest measure kept")
        limited = alloc.Allocator(lambda: dict(computer), limits=lambda: (55.0, 80.0))
        self.assertEqual(limited.plan([{"project": "p_one", "urgent": False, "rank": 1}], [])["more"], 0,
                         "8 + 1.5 is not under 55% of 16")

    def test_the_processors_over_the_last_minute(self) -> None:
        clock = {"at": 1000.0}
        times = {"busy": 0.0, "idle": 0.0}

        class _Times(tuple):
            pass

        def cpu_times():
            one = _Times((times["busy"], times["idle"]))
            one.idle = times["idle"]
            return one
        fake = SimpleNamespace(cpu_times=cpu_times, cpu_percent=lambda interval=None: 42.0)
        average = alloc.CpuAverage(window=60.0)
        with mock.patch.object(alloc.time, "monotonic", side_effect=lambda: clock["at"]):
            self.assertEqual(average.read(fake), 42.0, "the first reading: a short sample")
            for _ in range(6):                   # every 10 s: half busy
                clock["at"] += 10
                times["busy"] += 5
                times["idle"] += 5
            self.assertEqual(average.read(fake), 50.0)
            clock["at"] += 10
            times["busy"] += 10                  # the last 10 s all busy: from the last reading a minute old or more
            self.assertEqual(average.read(fake), round(100 * 40 / 70, 1))
            clock["at"] += 60
            times["busy"] += 60                  # a minute all busy: the readings before it let go
            self.assertEqual(average.read(fake), round(100 * 70 / 70, 1))

    def test_urgent_first(self) -> None:
        plan = alloc.Allocator(lambda: {"known": True, "total_gb": 16.0, "used_gb": 9.0, "cpu": 5.0}).plan(
            [{"project": "p_late", "urgent": False, "rank": 1}, {"project": "p_due", "urgent": True, "rank": 3},
             {"project": "p_more", "urgent": False, "rank": 2}], [])
        self.assertEqual(plan["start"], ["p_due", "p_late"])
        self.assertEqual([one["project"] for one in plan["waiting"]], ["p_more"])

    def test_short_a_less_urgent_one_is_closed_for_a_more_urgent_one(self) -> None:
        plan = alloc.Allocator(lambda: {"known": True, "total_gb": 16.0, "used_gb": 12.0, "cpu": 5.0}).plan(
            [{"project": "p_due", "urgent": True, "rank": 1}],
            [{"project": "p_later", "urgent": False, "rank": 4}])
        self.assertEqual(plan["start"], [])
        self.assertEqual(plan["close"], ["p_later"])
        self.assertIn("making room", plan["waiting"][0]["why"])

    def test_the_subscriptions_room(self) -> None:
        holding = alloc.Allocator(lambda: {"known": True, "total_gb": 64.0, "used_gb": 8.0, "cpu": 5.0},
                                  level=lambda: "pause")
        plan = holding.plan([{"project": "p_new_urgent", "urgent": True, "rank": 1}],
                            [{"project": "p_going_urgent", "urgent": True, "rank": 2},
                             {"project": "p_going_later", "urgent": False, "rank": 3}])
        self.assertEqual(plan["start"], [], "at pause nothing new begins - urgent or not")
        self.assertEqual(plan["pause"], ["p_going_later"], "only urgent work already begun goes on")
        self.assertTrue(alloc.Allocator(level=lambda: "save").small_waits())
        self.assertEqual(alloc.Allocator(level=lambda: "normal").small_waits(), "")


class SessionTests(_Stage):

    def order(self, *todos, urgent=False):
        return {"items": [{"todo": ident, "text": f"the to-do {ident}"} for ident in todos], "urgent": urgent,
                "rank": 1, "read_also": []}

    def sessions(self):
        return self.stage.sessions

    def test_a_session_is_carried_on_while_fresh(self) -> None:
        said = self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        self.assertIn("began", said)
        self.engine.end("run_1")
        reports = self.sessions().look()
        self.assertEqual(reports[0]["status"], "done")
        self.now += timedelta(minutes=10)
        said = self.sessions().open("proj_h", "Harbour", self.order("td-2"))
        self.assertEqual(said, {"carried_on": "run_1"}, "the same session, its run carried on")
        self.assertEqual(len(self.engine.begun), 1)
        self.assertIn("td-2", self.engine.carried[0]["words"])

    def test_a_run_cut_off_by_a_restart_is_carried_on_not_reported_nor_begun_again(self) -> None:
        """The user, 2026-11-25: "重启后接着做" - "是的"."""
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        self.engine.runs["run_1"] = {"going": False, "status": "interrupted", "tokens_in": 2000}
        self.assertEqual(self.sessions().look(), [], "nothing reported")
        self.assertEqual([(one["run"], one["words"]) for one in self.engine.carried], [("run_1", sess.RESUME_WORDS)])
        session = self.sessions().get("proj_h")
        self.assertEqual((session["state"], session["resumed"]), (sess.WORKING, 1))
        self.assertEqual(len(self.engine.begun), 1, "never begun again from nothing")
        # No room for it now: it waits, asked again at the next look.
        self.engine.runs["run_1"] = {"going": False, "status": "interrupted"}
        self.engine.carry_on = lambda session, words, urgent: {"error": "no room for it now (waiting) - asked again later"}
        self.assertEqual(self.sessions().look(), [])
        self.assertEqual(self.sessions().get("proj_h")["state"], sess.WORKING)
        # Cut off again and again: reported as it stands at last.
        self.sessions().get("proj_h")
        session = self.sessions().get("proj_h")
        session["resumed"] = sess.RESUME_MOST
        self.sessions()._save(session)
        self.assertEqual([one["status"] for one in self.sessions().look()], ["interrupted"])

    def test_its_restarts_counted_again_for_each_new_stretch(self) -> None:
        """The user, 2026-12-12: "按照第一条改" - three restarts over the day, then a new request: its fourth restart, the
        new stretch's first, carried on too."""
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        session = self.sessions().get("proj_h")
        session["resumed"] = sess.RESUME_MOST
        self.sessions()._save(session)
        self.engine.end("run_1")
        self.sessions().look()
        self.sessions().open("proj_h", "Harbour", self.order("td-2"))
        self.assertEqual(self.sessions().get("proj_h")["resumed"], 0, "a new stretch")
        self.engine.runs["run_1"] = {"going": False, "status": "interrupted", "tokens_in": 2000}
        self.assertEqual(self.sessions().look(), [], "carried on, not reported")
        self.assertEqual(self.engine.carried[-1]["words"], sess.RESUME_WORDS)
        self.assertEqual(self.sessions().get("proj_h")["resumed"], 1)

    def test_a_session_working_keeps_new_todos_for_when_its_run_ends(self) -> None:
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        self.assertEqual(self.sessions().open("proj_h", "Harbour", self.order("td-2")), {"queued": 1})
        self.engine.end("run_1")
        self.sessions().look()
        self.assertEqual([one["project"] for one in self.engine.carried], ["proj_h"])

    def test_one_run_a_thing_never_closed_for_idleness_nor_begun_again(self) -> None:
        """The user, 2026-11-29: "我觉得你现在把项目经理那个逻辑整个删掉吧"; "每个都用一本不行吗"."""
        self.pictures.append("proj_h", "picture update", "The tide table was drafted last week")
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        opening = self.engine.begun[0]["instruction"]
        self.assertIn("The tide table was drafted last week", opening, "a thing's first run, from its context")
        self.engine.end("run_1", report="Charts redrawn; the legend still needs the user's choice.")
        self.sessions().look()
        self.now += timedelta(days=3)
        self.sessions().look()
        self.assertEqual(self.sessions().get("proj_h")["state"], sess.IDLE, "never closed for idleness")
        self.assertEqual(self.sessions().open("proj_h", "Harbour", self.order("td-1")), {"carried_on": "run_1"})
        self.assertEqual(len(self.engine.begun), 1, "the same run, days later")
        # Set aside for a more urgent thing: stopped where it stands, carried on later - never begun again.
        self.assertTrue(self.sessions().close("proj_h", "made way for a more urgent session"))
        self.assertEqual(self.engine.stopped, ["run_1"])
        self.assertEqual(self.sessions().get("proj_h")["state"], sess.IDLE)
        self.assertEqual(self.sessions().open("proj_h", "Harbour", self.order("td-1")), {"carried_on": "run_1"})
        # One kept "closed" by the manager there was before: carried on too.
        old = self.sessions().get("proj_h")
        old.update(state=sess.CLOSED)
        self.sessions()._save(old)
        self.engine.end("run_1")
        self.assertEqual(self.sessions().open("proj_h", "Harbour", self.order("td-1")), {"carried_on": "run_1"})
        # A run that cannot be carried on: a new one, and why.
        self.engine.end("run_1")
        self.sessions().look()
        self.engine.carry_on = lambda session, words, urgent: {"error": "a run that is stopped cannot be continued"}
        said = self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        self.assertIn("began", said)
        log = [one["what"] for one in self.pictures.context("proj_h")["recent"]]
        self.assertTrue(any("its run could not be carried on" in one for one in log), log)

    def test_the_projects_md_and_work_md_go_with_a_session_begun(self) -> None:
        self.pictures.notes("proj_h").write_md("Charts in grey only.\n", "the user's rule")
        StepNotes("work", self.root).write_md("Stop before contacting people.\n", "the user's rule")
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        opening = self.engine.begun[0]["instruction"]
        self.assertIn("Charts in grey only.", opening)
        self.assertIn("Stop before contacting people.", opening)
        self.assertIn("never to write", opening)

    def test_every_change_goes_into_the_projects_context(self) -> None:
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        self.engine.end("run_1")
        self.sessions().look()
        sources = [(one["source"], one["what"][:30]) for one in self.pictures.context("proj_h")["recent"]]
        self.assertTrue(any(source == "work" and what.startswith("A work session began") for source, what in sources))
        self.assertTrue(any(source == "work" and what.startswith("The work session's run") for source, what in sources))

    def test_no_room_is_no_news_of_the_project(self) -> None:
        # The user, 2026-12-13: the scheduler asks again about once a minute, and each "could not begin: no room" had
        # filled the project's context - not written now, and those kept before are passed over.
        self.engine.begin = lambda session, instruction, urgent: {"error": "no room for it now (busy) - asked again "
                                                                           "later", "no_room": True}
        self.assertIn("error", self.sessions().open("proj_h", "Harbour", self.order("td-1")))
        self.assertFalse(any("could not begin" in one["what"] for one in self.pictures.context("proj_h")["recent"]))
        self.engine.begin = lambda session, instruction, urgent: {"error": "the folder could not be made"}
        self.sessions().open("proj_h", "Harbour", self.order("td-1"))
        self.assertTrue(any("could not begin: the folder" in one["what"]
                            for one in self.pictures.context("proj_h")["recent"]), "another failure: still told")
        for _ in range(3):
            self.pictures.append("proj_h", "work", "A work session could not begin: no room for it now (busy)")
        self.pictures.append("proj_h", "work", "The harbour note was drafted")
        context = self.stage._context_text("proj_h")
        self.assertIn("The harbour note was drafted", context)
        self.assertNotIn("no room", context)


class NothingSaidTwiceTests(unittest.TestCase):
    """The user, 2026-12-13: a thing is both its project and its one to-do - the opening's THE PROJECT line has its
    title and id, so its to-do says only its deadline and what to do; where and size only when they say something."""

    ITEM = {"todo": "th_abcitem", "text": "The harbour note for the port office", "where": "th_abcitem", "size": "",
            "deadline": {"kind": "estimate", "date": "2026-12-01", "source": "", "reason": ""}, "by": "model",
            "instruction": "Draft the harbour note from the tide readings."}

    def test_the_one_to_do_that_is_the_project(self) -> None:
        text = WorkStage._items_text({"items": [dict(self.ITEM)]}, "th_abcitem")
        self.assertEqual(text, "deadline estimate 2026-12-01\nto do: Draft the harbour note from the tide readings.")

    def test_else_each_to_do_with_its_title_and_only_what_says_something(self) -> None:
        other = dict(self.ITEM, todo="th_newitem", text="The pier survey", where="/projects/pier", size="two pages",
                     instruction="")
        text = WorkStage._items_text({"items": [dict(self.ITEM), other]}, "th_abcitem")
        self.assertIn("1. to-do th_abcitem: The harbour note for the port office (deadline estimate 2026-12-01)", text)
        self.assertIn("2. to-do th_newitem: The pier survey (where: /projects/pier; deadline estimate 2026-12-01; "
                      "size: two pages)", text)
        self.assertNotIn("size: unknown", text)
        carried = WorkStage._items_text({"items": [dict(self.ITEM)]})
        self.assertIn("to-do th_abcitem: The harbour note for the port office", carried, "carried on: its title kept")

    def test_a_things_project_line_says_its_title_once(self) -> None:
        source = (Path(__file__).resolve().parents[1] / "personalized_agent" / "agent" / "things"
                  / "work_step.py").read_text(encoding="utf-8")
        self.assertNotIn('"one_line": thing["title"]', source)


class SmallAndReportsTests(_Stage):

    def test_small_items_in_one_fresh_call_a_result_each(self) -> None:
        model = _Model([json.dumps({"items": [
            {"id": "td-a", "result": "draft ready", "why": "drafted", "deliverable": "a reply", "where": "d/a.md"},
            {"id": "td-b", "result": "done", "why": "looked up", "deliverable": "", "where": ""}]})])
        batch = SmallBatch(model)
        items = [{"todo": "td-a", "project": "p1", "project_title": "Harbour", "text": "Reply to the ferry office"},
                 {"todo": "td-b", "project": "p2", "project_title": "Orchard", "text": "Find the fair's date"},
                 {"todo": "td-c", "project": "p2", "project_title": "Orchard", "text": "Tidy the label list"}]
        out = batch.run(items, {}, "", Path(self.agent.dir) / "small", [])
        self.assertEqual(len(model.asked), 1, "one call for all")
        self.assertIsNone(model.asked[0].live)
        results = {one["todo"]: one["result"] for one in out["results"]}
        self.assertEqual(results, {"td-a": "draft ready", "td-b": "done", "td-c": "needs the user"},
                         "an item it did not speak of is never taken as done")

    def test_reports_are_queued_and_brought_to_the_side_panel_until_the_notification_model(self) -> None:
        self.stage.sessions.open("proj_h", "Harbour", {"items": [{"todo": "td-1", "text": "Redraw the charts"}],
                                                      "urgent": True, "rank": 1})
        self.engine.end("run_1", status="not finished", left=["the legend's colours"])
        self.stage.look()
        pending = self.stage.handoff.pending(["deliverable"])
        self.assertEqual(len(pending), 1)
        report = pending[0]
        self.assertEqual((report["status"], report["run"], report["left"]), ("not finished", "run_1",
                                                                            ["the legend's colours"]))
        self.assertEqual(report["hints"]["say"], "now")
        self.assertTrue(report["told"], "told to the side panel meanwhile")
        self.assertEqual(self.told[0]["id"], report["id"])
        self.assertEqual(self.stage.handoff.take([report["id"]]), 1, "the notification model's read API")
        self.assertEqual(self.stage.handoff.pending(["deliverable"]), [])

    def test_an_item_is_handed_once(self) -> None:
        queue = HandOff(Path(self.agent.dir) / "queue")
        self.assertIsNotNone(queue.add("item", {"todo": "td-1"}, key="td-1|why"))
        self.assertIsNone(queue.add("item", {"todo": "td-1"}, key="td-1|why"))
        self.assertEqual(len(queue.entries()), 1)

    def test_the_overview_is_given_each_projects_deliverables_and_what_was_handed_back(self) -> None:
        """Item 13 (the user, 2026-11-22: the Overview has "project pictures + deliverables + the 'not done' queue"):
        each work project's newest deliverable reports - five of each at most - what was made and where, what is
        left; the work the reviewer stopped, with its work instruction; read only, as the queue holds them."""
        for n in range(7):
            self.stage.handoff.add("deliverable", {"source": "session", "project": "proj_h", "project_title": "Harbour",
                                                   "status": "done", "done": True, "summary": f"chart {n}",
                                                   "deliverable": [{"title": f"Chart {n}", "kind": "file",
                                                                    "where": f"deliverables/chart{n}.png"}],
                                                   "where": "deliverables", "left": [], "hints": {}})
        self.stage.handoff.add("deliverable", {"source": "small", "project": "proj_o", "project_title": "Orchard",
                                               "status": "draft ready", "items": [{"todo": "td-o", "text": "Reply"}],
                                               "deliverable": [], "where": "d/o.md", "left": ["send it"]})
        self.stage.handoff.add("not_done", {"project": "proj_h", "project_title": "Harbour",
                                            "status": "not done, for the user", "instruction": "C:/w/instructions/a.md",
                                            "items": [{"todo": "td-1", "text": "Send the tide table"}],
                                            "left": ["A work instruction for you: C:/w/instructions/a.md",
                                                     "the keeper's answer"],
                                            "stopped": {"checkpoint": "an outside step", "fails": 3,
                                                        "reasons": ["[preference] Not before Friday."]}})
        self.stage.handoff.add("item", {"project": "proj_h", "todo": "td-9", "text": "Pay the fee"})
        view = self.stage.view()
        harbour = [one for one in view["deliverables"] if one["project"] == "proj_h"]
        self.assertEqual([one["summary"] for one in harbour], ["chart 6", "chart 5", "chart 4", "chart 3", "chart 2"],
                         "the newest first, five at most")
        self.assertEqual(harbour[0]["deliverable"], [{"title": "Chart 6", "kind": "file",
                                                      "where": "deliverables/chart6.png"}])
        [orchard] = [one for one in view["deliverables"] if one["project"] == "proj_o"]
        self.assertEqual((orchard["status"], orchard["where"], orchard["left"], orchard["items"][0]["text"]),
                         ("draft ready", "d/o.md", ["send it"], "Reply"))
        [handed] = view["not_done"]
        self.assertEqual((handed["project"], handed["instruction"]), ("proj_h", "C:/w/instructions/a.md"))
        self.assertEqual(handed["left"], ["the keeper's answer"], "the instruction's own line shown on its own")
        self.assertEqual(handed["stopped"]["reasons"], ["[preference] Not before Friday."])
        self.assertFalse(any(one["project"] == "proj_h" and one.get("todo") for one in view["deliverables"]),
                         "an item handed over is not a deliverable")
        self.assertTrue(all("project" in one for one in view["queue"]))


class SwitchAndRoomTests(_Stage):

    def test_switched_off_the_scheduler_still_classes_nothing_is_worked_all_handed_with_class_and_urgency(self) -> None:
        """THE SCHEDULER CANNOT BE TURNED OFF (the user, 2026-11-23: "scheduler 不是可以继续工作吗，scheudler 不是不能关掉的"):
        with Work sessions off its one call is still made (its unchanged-input reuse as ever); nothing is worked - no
        session, no small batch, nobody asked - and every to-do goes to the notification model with its class and
        urgency on it."""
        self.project("proj_harbour", "Harbour survey", [_todo("td-1", "Write the summary"),
                                                       _todo("td-2", "Draft the reply"),
                                                       _todo("td-3", "Book the survey boat"),
                                                       _todo("td-4", "Clean the tide data")])
        self.app.config.set(modules.BY_KEY["work_sessions"]["setting"], False)
        self.answer(json.dumps({"items": [
            {"project": "proj_harbour", "todo": "td-4", "class": "session", "urgent": True, "why": "due tomorrow",
             "instruction": "clean it"},
            {"project": "proj_harbour", "todo": "td-1", "class": "mine", "urgent": False, "why": "they write it"},
            {"project": "proj_harbour", "todo": "td-2", "class": "small", "urgent": False, "why": "two lines",
             "instruction": "draft it"},
            {"project": "proj_harbour", "todo": "td-3", "class": "unsure", "urgent": False, "why": "unclear",
             "question": "Book it?"}]}))
        record = self.round()
        self.assertEqual([one.task for one in self.model.asked], ["work_scheduler"], "its call made - and only it")
        self.assertEqual(record["switch"], "off")
        self.assertTrue(record["called"])
        self.assertEqual(self.engine.begun, [], "no session")
        self.assertEqual(self.asked, [], "nobody asked")
        handed = {one["todo"]: one for one in self.stage.handoff.pending(["item"])}
        self.assertEqual(sorted(handed), ["td-1", "td-2", "td-3", "td-4"])
        self.assertEqual({key: one["class"] for key, one in handed.items()},
                         {"td-1": "mine", "td-2": "small", "td-3": "unsure", "td-4": "session"})
        self.assertTrue(handed["td-4"]["urgent"] and handed["td-4"]["hints"]["urgent"])
        self.assertFalse(handed["td-1"]["urgent"])
        self.assertIn("switched off", handed["td-1"]["why"])
        # What the notification model is shown of one: the scheduler's class and its urgency.
        from personalized_agent.agent.notify_model.service import NotificationModel
        shown = NotificationModel._from_handoff(SimpleNamespace(), handed["td-4"])
        self.assertIn("Work session", shown["status"])
        self.assertIn("urgent", shown["status"])
        # Again, nothing changed: the answer reused, nothing new asked, each handed once.
        self.round()
        self.assertEqual(len(self.model.asked), 1, "the unchanged-input reuse, as ever")
        self.assertEqual(len(self.stage.handoff.entries(["item"])), 4, "each once")

    def test_a_small_one_is_its_own_session_as_the_room_allows(self) -> None:
        """2026-11-26: "取消合批，小事也每件一个 session" - each small one its own work session, begun as any is."""
        self.project("proj_harbour", "Harbour survey", [_todo("td-s", "Draft a two-line reply")])
        self.project("proj_orchard", "Orchard", [_todo("td-o", "Find the fair's date")])
        self.answer(_items(("proj_harbour", "td-s", "small", False, "two lines"),
                           ("proj_orchard", "td-o", "small", False, "a look-up")))
        self.round()
        self.assertEqual([one.task for one in self.model.asked], ["work_scheduler"], "no batch call")
        self.assertEqual(sorted(one["project"] for one in self.engine.begun), ["proj_harbour", "proj_orchard"],
                         "one session each")

    def test_at_pause_nothing_new_begins_and_only_urgent_work_begun_goes_on(self) -> None:
        self.stage.sessions.open("p_urgent", "Urgent", {"items": [{"todo": "a"}], "urgent": True, "rank": 1})
        self.stage.sessions.open("p_later", "Later", {"items": [{"todo": "b"}], "urgent": False, "rank": 2})
        self.project("proj_new", "New", [_todo("td-n", "Redraw a chart")])
        self.answer(_items(("proj_new", "td-n", "session", True, "due today")))
        self.computer["cores"] = 16                  # room for one more beside the two going
        self.level = "pause"
        self.round()
        self.assertEqual([one["project"] for one in self.engine.begun], ["p_urgent", "p_later"], "nothing new")
        self.assertEqual(self.engine.paused, ["run_2"], "the one not urgent paused")
        self.level = "normal"
        self.stage.look()
        self.assertEqual(self.engine.resumed, ["run_2"])
        self.assertEqual([one["project"] for one in self.engine.begun][-1], "proj_new")

    def test_the_tiers_and_the_modules(self) -> None:
        self.assertEqual(usage_budget.tier_of("work_scheduler"), "important")
        self.assertEqual(usage_budget.tier_of("work_session_urgent"), "important")
        self.assertEqual(usage_budget.tier_of("work_session"), "background")
        self.assertEqual(usage_budget.tier_of("work_small_batch"), "background")
        self.assertEqual(modules.module_of("work_scheduler"), "work_scheduler")
        for task in ("work_session", "work_session_urgent", "work_small_batch"):
            self.assertEqual(modules.module_of(task), "work_sessions")
        self.assertIn("work_scheduler", modules.ALWAYS_ON_KEYS, "cannot be switched off")
        self.assertIn("work_sessions", modules.BY_KEY, "can be")
        self.assertEqual(modules.STARTED_BY_SOURCE["work_session"], "work_sessions")


class TheApplicationTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_wired_after_the_pictures_round_and_shown(self) -> None:
        from personalized_agent.agent.work_stage.engine import RunEngine
        from personalized_agent.api.routes import build_routes
        self.assertIsInstance(self.app.work_stage.engine, RunEngine)
        # v4-light (2026-11-25): no picture rounds - the work step classifies, after each look at the screen.
        self.assertEqual(self.app.work_stage.classifier, self.app.work_step.classify)
        said = build_routes(self.app)[("GET", "/api/work_stage")](SimpleNamespace())
        self.assertTrue(said["on"])
        self.assertIn("sessions", said)

    def test_the_schedulers_question_answered_goes_to_the_work_stage(self) -> None:
        with mock.patch.object(self.app.work_stage, "answered", return_value=True) as answered:
            self.app._work_question_answered({"run": "", "answer": "yes", "work_stage": {"project": "p", "todo": "t"}})
        answered.assert_called_once()

    def test_the_days_agenda_is_deleted(self) -> None:
        """The user, 2026-11-23: "好的" - the old daily agenda's code deleted; its switches kept, hidden; its tables no
        longer made; the heartbeat's round runs without it."""
        import importlib.util
        self.assertIsNone(importlib.util.find_spec("personalized_agent.heartbeat.agenda"))
        for name in ("agenda", "agenda_executor", "agenda_feedback", "agenda_reminders", "agenda_cleaner", "helping",
                     "waiting", "checks"):
            self.assertFalse(hasattr(self.app, name), name)
        self.assertFalse(hasattr(self.app.heartbeat, "agenda_allowed"))
        self.assertTrue(modules.enabled(self.app.config, "agenda"), "its switch kept as it was")
        self.assertNotIn("agenda", [one["key"] for one in modules.described(self.app.config, {})["modules"]])
        tables = {row["name"] for row in self.app.db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertFalse({one for one in tables if one.startswith("agenda_")}, "no longer made")
        self.assertIsNotNone(self.app.linking)
        self.assertIsNotNone(self.app.briefing)


class TheEngineTests(unittest.TestCase):
    """The sessions' engine: the existing work runner, the quick way, in the project's own folder."""

    def setUp(self) -> None:
        import tempfile
        self.dir = Path(tempfile.mkdtemp(prefix="work-engine-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        self.made, self.started, self.unwaited, self.read = [], [], [], []
        units = {}

        def create(name):
            ident = f"work_{len(self.made) + 1}"
            self.made.append(name)
            units[ident] = {"id": ident, "name": name}
            return {"unit_id": ident}
        store = SimpleNamespace(create_work_project=create, mark_delegated=lambda ident, source, output="": units[
            ident].update(source=source, output=output))
        self.experience = SimpleNamespace(store=store, unit=lambda ident: units.get(ident))
        self.answer = {"run": "run_9", "folder": "/agent_work/x"}
        self.work = SimpleNamespace(
            start=lambda unit, instruction, **kw: self.started.append((unit["id"], instruction, kw)) or dict(self.answer),
            unwait=lambda ident: self.unwaited.append(ident) or True,
            let_read=lambda ident, paths: self.read.append((ident, list(paths))) or list(paths))
        from personalized_agent.agent.work_stage.engine import RunEngine
        self.engine = RunEngine(self.work, self.experience, self.dir, units_file=self.dir / "units.json")

    def test_begun_the_quick_way_in_its_own_folder_with_its_task_and_live_key(self) -> None:
        said = self.engine.begin({"project": "proj_h", "title": "Harbour", "read_also": [str(self.dir)]}, "Do it", True)
        self.assertEqual(said["run"], "run_9")
        unit, instruction, kw = self.started[0]
        # The quick way, the only one: no way is passed (the thorough way went, 2026-12-16: "thorough 可以都删掉").
        self.assertNotIn("way", kw)
        self.assertEqual((kw["call_task"], kw["live_key"], kw["started_by"]),
                         ("work_session_urgent", "work:proj_h", "work_sessions"))
        # in the sandbox unless handed over in the chat (engine.py `unconfined_for`; the user, 2026-12-08)
        self.assertFalse(kw.get("unconfined"), "a thing not the chat's: in the sandbox")
        self.assertEqual(self.read, [(unit, [str(self.dir)])], "the user's folders: read only")
        folder = self.experience.unit(unit)["output"]
        for one in ("deliverables", "evidence"):
            self.assertTrue((Path(folder) / one).is_dir())

    def test_no_room_is_taken_out_of_the_queue_and_no_second_piece_of_work_made(self) -> None:
        self.answer = {"waiting": True, "why": "the computer is busy"}
        said = self.engine.begin({"project": "proj_h", "title": "Harbour"}, "Do it", False)
        self.assertIn("no room", said["error"])
        self.assertTrue(said.get("no_room"), "marked, so no line of it goes into the project's context")
        self.assertEqual(self.unwaited, ["work_1"])
        self.engine.begin({"project": "proj_h", "title": "Harbour"}, "Do it", False)
        self.assertEqual(len(self.made), 1, "its piece of work kept for it")
        self.assertEqual(self.started[0][2]["call_task"], "work_session")


class TheRunnersPartTests(unittest.TestCase):

    def test_a_sessions_run_calls_under_its_own_task(self) -> None:
        from personalized_agent.agent.work import runner
        from personalized_agent.models.base import ModelRequest
        seen = []
        run = SimpleNamespace(plan={"call_task": "work_session_urgent"}, unit={}, _model_shut="", stop_now=False,
                              _model_ask=None, _unreadable=lambda: None,
                              _call_once=lambda who, request: seen.append(request.task) or "answer")
        runner.Run._call(run, "worker", ModelRequest(messages=[], task="work_run"))
        runner.Run._call(run, "quality", ModelRequest(messages=[], task="work_run"))
        self.assertEqual(seen, ["work_session_urgent", "work_quality_check"])

    def test_its_turns_in_one_live_process_each_only_what_is_new(self) -> None:
        from personalized_agent.agent.work.live_turns import LiveTurns
        live = LiveTurns("work:proj_h")
        messages = [{"role": "user", "content": "THE TASK: redraw the charts"}]
        first = live.request(messages, "system")
        self.assertEqual(first["key"], "work:proj_h:0")
        self.assertEqual((first["opening"], first["message"]), ("", "THE TASK: redraw the charts"))
        first["on_given"](True)
        messages.append({"role": "assistant", "content": "Turn 1 done"})
        live.answered(messages[-1])
        messages.append({"role": "user", "content": "Go on."})
        second = live.request(messages, "system")
        self.assertEqual((second["since"], second["message"]), ("", "Go on."), "only the new message")
        self.assertIn("Turn 1 done", second["opening"], "a process begun again is given all of it")
        second["on_given"](False)
        messages.append({"role": "assistant", "content": "(stopped)"})      # said without it: told next time
        messages.append({"role": "user", "content": "Go on again."})
        third = live.request(messages, "system")
        self.assertIn("(stopped)", third["since"])
        # A NEW START - a new round, a handover note, the next run of the work: THE SAME SESSION goes on (the user,
        # 2026-11-30: "每个work就是一个claude cli session"), the new start said into it.
        messages[:] = [{"role": "user", "content": "THE TASK, handed over: the note"}]
        fourth = live.request(messages, "system")
        self.assertEqual(fourth["key"], "work:proj_h:0", "the same session")
        self.assertEqual(fourth["message"], "THE TASK, handed over: the note")

    def test_one_session_a_work_resumed_by_its_kept_record(self) -> None:
        """The user, 2026-11-30: one session a work - a run in a process of its own, or after a restart, resumes it."""
        from unittest import mock
        from personalized_agent.agent.work.live_turns import LiveStore, LiveTurns
        fixture = TemporaryAgent()
        self.addCleanup(fixture.cleanup)
        db = fixture.app.db
        store = LiveStore(db)
        live = LiveTurns("work:proj_h", store=store)
        with mock.patch.object(LiveTurns, "_end_process") as ended:
            first = live.request([{"role": "user", "content": "Round 1"}], "system")
            self.assertNotIn("resume", first, "nothing kept yet")
            first["on_session"]({"provider": "claude_code", "id": "sess-1", "at": 1.0})
            live.request([{"role": "user", "content": "Round 2"}], "system")
            ended.assert_not_called()
        # The next run - another process, or after a restart: its record, to resume by.
        again = LiveTurns("work:proj_h", store=LiveStore(db)).request(
            [{"role": "user", "content": "THE USER SAID IN THIS WORK'S PANEL: go on"}], "system")
        self.assertEqual(again["resume"]["id"], "sess-1")
        again["on_session"](None)                      # ended for good
        self.assertIsNone(store.get("work:proj_h"))
        runner_source = (support.ROOT / "personalized_agent" / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        self.assertNotIn("self._live.close(", runner_source, "the session outlives the run")


if __name__ == "__main__":
    unittest.main()
