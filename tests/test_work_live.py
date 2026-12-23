"""The live session of a work run: what the agent does, as it does it -
paused at a safe point and resumed exactly there, stopped while paused,
settled as interrupted when the application closes, and asking for
permission inline - and the panel that shows it."""

from __future__ import annotations

import json
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from support import TemporaryAgent
from test_work_packages import _FakeInstaller, _WantsPackages
from test_work_runs import _TwoAgents


class _Request:
    def __init__(self, body):
        self.body = body

    def get(self, key, default=None):
        return self.body.get(key, default)

    def require(self, key):
        from personalized_agent.api.errors import ApiError
        if self.body.get(key) in (None, ""):
            raise ApiError(f"missing parameter: {key}")
        return self.body[key]

    def int_param(self, key, default):
        return int(self.body.get(key, default))


class _Gated(_TwoAgents):
    """The quick agent, with the first model call of its first turn held at
    a gate: the test pauses the run there, then lets the call answer - a
    write_file - so the run reaches the safe point before that tool. (The thorough way's first round, gated
    before, went with it, 2026-12-16: "thorough 可以都删掉".)"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.reached = threading.Event()
        self.go = threading.Event()
        self.gated_at = -1
        #: Each call's messages as they were when it was made - the list
        #: itself goes on growing - and which of them were the agent's own.
        self.seen = []
        self.mine = []

    def invoke(self, request, role=""):
        self.seen.append(json.loads(json.dumps(request.messages, default=str)))
        last = request.messages[-1]["content"]
        if "on your own" in (request.system or "") and not (
                isinstance(last, str) and ("WRITE THE README" in last or "BEFORE YOU START THIS WORK" in last)):
            self.mine.append(len(self.seen) - 1)
            if self.gated_at < 0 and isinstance(last, str):
                self.gated_at = len(self.seen) - 1
                self.reached.set()
                self.go.wait(30)
        return super().invoke(request, role)


def _until(condition, seconds=60.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


class _LiveBase(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        experience = self.app.experience
        made = experience.store.create_work_project("Write notes")
        self.unit = experience.unit(made["unit_id"])
        from personalized_agent.api.routes import build_routes
        self.routes = build_routes(self.app)
        self.held = []

    def tearDown(self) -> None:
        for run in list(self.app.work._running.values()):
            if run in self.held:
                continue          # "the application closed" on it: left held
            run.stop_now = True
            run.release(True)
        _until(lambda: not any(r.alive() for r in self.app.work._running.values()
                               if r not in self.held), 60)
        self.agent.cleanup()

    def _start(self, models, packages=None):
        self.app.work.models = models
        said = self.app.work.start(self.unit, "write the notes", packages=packages)
        self.assertNotIn("error", said, said)
        return said, self.app.work._running[said["run"]]

    def _row(self, run_id):
        return next(one for one in self.app.work.runs(self.unit["id"]) if one["id"] == run_id)

    def _finished(self, run_id, seconds=60):
        self.assertTrue(_until(lambda: not self._row(run_id)["alive"], seconds),
                        self._row(run_id)["status"])
        return self._row(run_id)

    def _paused_at_the_tool(self, models):
        """Started, paused while the round's first model call is in flight,
        and held at the safe point before the tool that call asked for."""
        said, run = self._start(models)
        self.assertTrue(models.reached.wait(30), "the round never began")
        self.assertEqual(self.routes[("POST", "/api/work/pause")](
            _Request({"run": said["run"]})), {"paused": True})
        models.go.set()
        self.assertTrue(_until(lambda: run._held_since > 0), "never held")
        return said, run

    def _get(self, path, body):
        return self.routes[("GET", path)](_Request(body))

    def _post(self, path, body):
        return self.routes[("POST", path)](_Request(body))


class PauseAndResumeTests(_LiveBase):

    def test_pause_holds_at_the_next_safe_point_and_resume_goes_on_there(self) -> None:
        models = _Gated()
        said, run = self._paused_at_the_tool(models)
        folder = Path(said["folder"])
        calls = len(models.asked)
        time.sleep(1.5)
        # Held: no model call, and the tool the answer asked for not run.
        self.assertEqual(len(models.asked), calls)
        self.assertFalse((folder / "notes.md").exists())
        row = self._row(said["run"])
        self.assertEqual(row["status"], "paused")
        self.assertTrue(row["paused"])
        live = self._get("/api/work/live", {"run": said["run"]})
        self.assertEqual(live["state"], "paused")
        self.assertTrue(live["progress"]["held"])
        self.assertIn("before write_file", live["progress"]["activity"])
        self.assertTrue(any(e["kind"] == "pause" and e["who"] == "you" for e in live["events"]))
        # PAUSED TIME IS NOT THE RUN'S: an hour gone, all of it held, and a
        # 30-minute limit is not reached.
        run.began -= 3600
        run._held_since -= 3599
        run.limits = dict(run.limits, minutes=30)
        self.assertTrue(run._going(work=True))
        self.assertLess(run._minutes(), 5)
        self.assertEqual(self._post("/api/work/resume", {"run": said["run"]}),
                         {"paused": False})
        row = self._finished(said["run"])
        self.assertEqual(row["status"], "done", row["log"][-6:])
        self.assertEqual((folder / "notes.md").read_text(), "hello")
        # The same round, the same conversation: the call after the pause
        # carries the tool's result on from the held exchange, and no new
        # round was begun for it.
        gated = models.seen[models.gated_at]
        after = models.seen[next(one for one in models.mine if one > models.gated_at)]
        self.assertEqual(after[:len(gated)], gated)
        self.assertEqual(after[1]["role"], "assistant")
        self.assertIsInstance(after[-1]["content"], list)
        self.assertEqual(after[-1]["content"][0]["type"], "tool_result")
        self.assertIn("written", after[-1]["content"][0]["content"])
        self.assertEqual(models.turns, 1)
        session = row["plan"]["sessions"][-1]
        self.assertGreaterEqual(session["paused_minutes"], 59)
        self.assertLess(session["minutes"], 5)
        # (The report saying how long it was paused was the thorough way's report, gone with it, 2026-12-16:
        # "thorough 可以都删掉".)

    def test_settings_changed_while_it_runs_take_effect_at_once(self) -> None:
        # The user, 2026-10-27: Ask/Auto, the sandbox, the limits and the
        # sound change while it runs - no pause, no Resume; the session says
        # so, and the spec beside it follows.
        from personalized_agent.agent.work import packages as packages_module
        models = _Gated()
        said, run = self._paused_at_the_tool(models)
        # AUTO BY DEFAULT for all work (the user, 2026-10-27).
        self.assertEqual(run.packages_mode,
                         "auto" if packages_module.auto_allowed() else "ask")
        self.assertFalse(run.unconfined)
        answer = self._post("/api/work/settings", {
            "run": said["run"], "packages": "ask", "unconfined": True,
            "limits": {"minutes": 90, "calls": 0}, "sound": True})
        self.assertEqual(answer, {"changed": True})
        self.assertEqual((run.packages_mode, run.unconfined, run.sound), ("ask", True, True))
        self.assertTrue(run.plan["packages"]["chosen"], "a choice, kept for the next session")
        self.assertEqual(run.limits["minutes"], 90)
        self.assertIsNotNone(run.tools.outside, "run_outside offered from its next step")
        live = self._get("/api/work/live", {"run": said["run"]})
        spec = live["progress"]["spec"]
        self.assertEqual((spec["packages"], spec["sandbox"], spec["sound"]), ("ask", False, True))
        changed = [e for e in live["events"] if e["kind"] == "settings"]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["who"], "you")
        self.assertIn("in effect now", changed[0]["text"])
        self.assertIn("WITHOUT the sandbox", changed[0]["text"])
        # Back into the sandbox, the same way.
        self._post("/api/work/settings", {"run": said["run"], "unconfined": False})
        self.assertIsNone(run.tools.outside)
        self.assertFalse(run.plan["unconfined"])
        # THE SPEC as the session started: its first line.
        started = [e for e in live["events"] if e["kind"] == "spec"]
        self.assertEqual(len(started), 1)
        self.assertEqual(live["events"][0]["kind"], "spec")
        self.assertTrue(started[0]["text"].startswith("Started with: the quick way; limits:"),
                        started[0]["text"])
        self.assertEqual(self._post("/api/work/resume", {"run": said["run"]}), {"paused": False})
        row = self._finished(said["run"])
        self.assertEqual(row["plan"]["packages"]["mode"], "ask")
        self.assertEqual(row["plan"]["sessions"][-1]["sound"], True, "kept in its record")

    def test_a_run_not_going_has_no_settings_to_change(self) -> None:
        from personalized_agent.api.routes import ApiError
        with self.assertRaises(ApiError):
            self._post("/api/work/settings", {"run": "run_none", "sound": True})

    def test_the_child_is_told_the_settings_at_once(self) -> None:
        from personalized_agent.agent.work import child
        told = []
        run = child.ChildRun.__new__(child.ChildRun)
        run._tell = lambda what, **said: told.append((what, said)) or True
        run.change_settings({"packages": "auto"})
        run.resume("", settings={"packages": "auto"})
        # Each waited for, till the child says it is done (test_quick_resume).
        self.assertEqual(told, [("settings", {"wait": True, "settings": {"packages": "auto"}}),
                                ("resume", {"wait": True, "why": "",
                                            "settings": {"packages": "auto"}})])
        seen = mock.Mock()
        child._obey(seen, {"do": "settings", "settings": {"unconfined": True}})
        seen.change_settings.assert_called_once_with({"unconfined": True})
        seen = mock.Mock()
        child._obey(seen, {"do": "resume", "why": "", "settings": {"packages": "auto"}})
        seen.resume.assert_called_once_with(why="", settings={"packages": "auto"})

    def test_stop_while_paused_ends_the_run(self) -> None:
        from personalized_agent.agent.work.runner import NOT_FINISHED
        models = _Gated()
        said, _run = self._paused_at_the_tool(models)
        self.assertEqual(self._post("/api/work/stop", {"run": said["run"]}),
                         {"stopping": True})
        row = self._finished(said["run"])
        self.assertEqual(row["status"], NOT_FINISHED)
        self.assertEqual(row["final"]["reason"], "stopped")
        # The tool it was held before was never run.
        self.assertFalse((Path(said["folder"]) / "notes.md").exists())
        live = self._get("/api/work/live", {"run": said["run"]})
        self.assertEqual(live["state"], "ended")
        self.assertTrue(any(e["kind"] == "stop" for e in live["events"]))

    def test_stop_now_while_paused_ends_it_at_once(self) -> None:
        models = _Gated()
        said, _run = self._paused_at_the_tool(models)
        calls = len(models.asked)
        self.app.work.stop(said["run"], now=True)
        self._finished(said["run"], seconds=20)
        self.assertEqual(len(models.asked), calls, "stopped now: no model call after")

    def test_a_run_not_going_cannot_be_paused(self) -> None:
        from personalized_agent.api.errors import ApiError
        with self.assertRaises(ApiError) as caught:
            self._post("/api/work/pause", {"run": "run_nope"})
        self.assertEqual(caught.exception.status, 409)


class TheLiveEndpointTests(_LiveBase):

    def test_events_since_a_number_and_where_the_run_stands(self) -> None:
        self.app.work.models = _TwoAgents()
        said = self.app.work.start(self.unit, "write the notes")
        row = self._finished(said["run"])
        self.assertEqual(row["status"], "done")
        live = self._get("/api/work/live", {"run": said["run"], "since": 0})
        # (The contract in force went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
        self.assertEqual(set(live), {"run", "events", "last", "state", "status", "pending",
                                     "requests", "progress", "resumes_from", "calls", "todos"})
        events = live["events"]
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        for one in events:
            self.assertTrue({"seq", "at", "who", "kind", "text"} <= set(one), one)
        kinds = {(e["who"], e["kind"]) for e in events}
        for expected in (("run", "start"), ("worker", "turn"), ("worker", "tool"),
                         ("run", "milestone"), ("run", "version"), ("run", "end")):
            self.assertIn(expected, kinds)
        tool = next(e for e in events if e["kind"] == "tool")
        self.assertIn("write_file(notes.md)", tool["text"])
        self.assertEqual(tool["detail"]["result"], "written")
        stages = [e["detail"]["stage"] for e in events if e["kind"] == "milestone"
                  and (e.get("detail") or {}).get("stage")]
        # Its turns. (One file made: no README - test_work_readme_when_finished.)
        self.assertEqual(stages, ["alone", "turn 1"])
        progress = live["progress"]
        self.assertEqual(progress["rounds_done"], 1)
        self.assertGreater(progress["used"]["calls"], 0)
        self.assertEqual(progress["limits"], {"minutes": 0, "tokens_in": 0,
                                              "tokens_out": 0, "calls": 0})
        self.assertFalse(progress["sound"])
        # Its model calls, every one, for the chart.
        self.assertEqual(len(live["calls"]), progress["used"]["calls"])
        self.assertEqual(live["state"], "ended")
        # Only what came after.
        later = self._get("/api/work/live", {"run": said["run"], "since": events[-3]["seq"]})
        self.assertEqual([e["seq"] for e in later["events"]],
                         [e["seq"] for e in events[-2:]])
        self.assertEqual(later["last"], events[-1]["seq"])
        # Kept in the run's folder, outside its versions, and read back the
        # same by an application started again.
        logs = next((Path(said["folder"]) / "run_logs").glob(f"*_{said['run']}"))
        kept = logs / "events.jsonl"
        self.assertTrue(kept.is_file())
        from personalized_agent.agent.work.runner import WorkRuns
        again = WorkRuns(self.app.db, self.app.policy, self.app.models, None)
        reread = again.live(said["run"], 0)
        self.assertEqual([e["seq"] for e in reread["events"]], [e["seq"] for e in events])
        self.assertEqual(reread["state"], "ended")
        manifest = self.app.work.version(said["run"], self.app.work.versions(
            said["run"])["head"])
        self.assertFalse(any(".session" in one["path"] or one["path"].startswith("run_logs")
                             for one in manifest["files"]))
        from personalized_agent.api.errors import ApiError
        with self.assertRaises(ApiError):
            self._get("/api/work/live", {"run": "run_nope"})

    def test_the_agent_cannot_write_the_session(self) -> None:
        from personalized_agent.agent.work.tools import WorkTools
        from personalized_agent.runtime.sandbox import SandboxRuntime
        folder = self.app.work.folder_for("Locked", "task-live01")
        tools = WorkTools(SandboxRuntime(self.app.work.policy_for(folder),
                                         platform=self.app.platform))
        session = folder / "runs" / "run_1" / ".session"
        session.mkdir(parents=True)
        (session / "events.jsonl").write_text("{}\n")
        tools.locked = [session]
        said = tools.call("write_file", {"path": "runs/run_1/.session/events.jsonl",
                                         "content": "x"})
        self.assertIn("live session", said["error"])
        self.assertEqual((session / "events.jsonl").read_text(), "{}\n")
        # Where a run keeps it now: the project's run logs.
        logs = folder / "run_logs" / "2026-10-09_14-32-05_run_2"
        logs.mkdir(parents=True)
        (logs / "events.jsonl").write_text("{}\n")
        tools.locked = [folder / "run_logs"]
        said = tools.call("write_file", {"path": f"run_logs/{logs.name}/events.jsonl",
                                         "content": "x"})
        self.assertIn("the project's run logs", said["error"])
        self.assertEqual((logs / "events.jsonl").read_text(), "{}\n")


class AskingInTheSessionTests(_LiveBase):

    def test_a_request_is_pending_and_in_the_events_and_approve_goes_on(self) -> None:
        self.app.work.installer_for = lambda policy: _FakeInstaller()
        said, _run = self._start(_WantsPackages(), packages="ask")
        self.assertTrue(_until(lambda: self._get("/api/work/live", {"run": said["run"]})
                               ["state"] == "waiting_for_you"))
        live = self._get("/api/work/live", {"run": said["run"]})
        self.assertEqual(len(live["pending"]), 1)
        ask = live["pending"][0]
        self.assertEqual(ask["kind"], "packages")
        self.assertEqual(ask["items"], ["six", "numpy>=1.26"])
        self.assertEqual(ask["why"], "to read the data files")
        asked = [e for e in live["events"] if e["kind"] == "permission"]
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0]["detail"]["request"], ask["id"])
        self.assertEqual(live["requests"][ask["id"]]["status"], "pending")
        self.assertIn("waiting for you", live["progress"]["activity"])
        self._post("/api/work/approve", {"run": said["run"], "request": ask["id"],
                                         "allow": True})
        row = self._finished(said["run"])
        self.assertEqual(row["status"], "done")
        live = self._get("/api/work/live", {"run": said["run"]})
        self.assertEqual(live["pending"], [])
        self.assertEqual(live["requests"][ask["id"]]["status"], "installed")
        answers = [e for e in live["events"] if e["kind"] == "answer"]
        self.assertEqual([(e["who"], e["detail"]["status"]) for e in answers],
                         [("you", "approved")])
        self.assertTrue(any(e["kind"] == "install" and "six 1.17.0" in e["text"]
                            for e in live["events"]))


class TheApplicationClosedTests(_LiveBase):

    def test_a_runs_child_settles_no_other_run(self) -> None:
        """2026-11-11: a second run's child, starting, marked interrupted the run going in the first
        - the plan carried a live run on, three times, and told the user it could not."""
        import os
        from unittest import mock
        from personalized_agent.agent.work.runner import CHILD_ENV, INTERRUPTED, WorkRuns
        self.app.db.execute(
            "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, instruction, plan, log, "
            "final, started_at, ended_at, updated_at) VALUES ('run_going', 'u', 'u', '.', 'running', "
            "'', '{}', '[]', '{}', 'x', '', 'x')")

        def build():
            return WorkRuns(self.app.db, self.app.policy, _TwoAgents(),
                            self.app.experience, platform=self.app.platform)

        def status():
            return self.app.db.query("SELECT status FROM work_runs WHERE id = 'run_going'")[0]["status"]
        with mock.patch.dict(os.environ, {CHILD_ENV: "1"}):
            build()
        self.assertEqual(status(), "running", "a child left it going")
        with mock.patch.dict(os.environ):
            os.environ.pop(CHILD_ENV, None)
            build()
        self.assertEqual(status(), INTERRUPTED, "the application started again settles it")

    def test_a_paused_run_is_interrupted_and_continues_in_place(self) -> None:
        from personalized_agent.agent.work.runner import INTERRUPTED, WorkRuns
        models = _Gated()
        said, run = self._paused_at_the_tool(models)
        # The application closes: the run held where it was - never let go
        # here - and its memory gone. Started again, it is interrupted.
        self.held.append(run)
        self.assertEqual(self.app.db.query("SELECT status FROM work_runs WHERE id = ?",
                                           (said["run"],))[0]["status"], "paused")
        again = WorkRuns(self.app.db, self.app.policy, _TwoAgents(),
                         self.app.experience, platform=self.app.platform)
        # Not the final checks' test (test_final_checks), as support.py's.
        again.final_checks = False
        row = again.runs(self.unit["id"])[0]
        self.assertEqual(row["status"], INTERRUPTED)
        self.assertTrue(row["continuable"])
        # Paused in its first turn: no version yet - a quick run keeps one at each turn's end. (The contract's
        # version went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
        self.assertIsNone(row["milestone"])
        live = again.live(said["run"], 0)
        self.assertEqual(live["state"], "interrupted")
        self.assertIsNone(live["resumes_from"], "nothing goes back (the user, 2026-11-30)")
        self.assertTrue(any(e["kind"] == "pause" for e in live["events"]))
        # Something written after the milestone: kept - it goes on in place.
        late = Path(said["folder"]) / "after-the-milestone.txt"
        late.write_text("made after v1")
        logs = next((Path(said["folder"]) / "run_logs").glob(f"*_{said['run']}"))
        transcript = (logs / "transcript-001.txt").read_text(encoding="utf-8")
        continued = again.continue_run(said["run"], self.unit,
                                       {"calls": 0, "minutes": 0, "tokens": 0})
        self.assertNotIn("error", continued, continued)
        self.assertNotIn("rolled_back", continued)
        self.assertTrue(late.exists(), "nothing undone")
        self.assertTrue((logs / "transcript-001.txt").read_text(encoding="utf-8")
                        .startswith(transcript))
        self.assertTrue((logs.parent / "README.txt").is_file())
        self.assertTrue(_until(lambda: not again.runs(self.unit["id"])[0]["alive"]))
        row = again.runs(self.unit["id"])[0]
        self.assertEqual(row["status"], "done", row["log"][-6:])
        # Its session goes on, numbered after what came before.
        seqs = [e["seq"] for e in again.live(said["run"], 0)["events"]]
        self.assertEqual(seqs, sorted(set(seqs)))
        self.assertGreater(seqs[-1], live["last"])


class NoRecordOfStagesIsReadTests(_LiveBase):
    """THE LEARNING STARTED AGAIN (2026-10-21, learning/): a run no longer
    reads the record of stages its project was learned into - not at its
    start, nor as learning goes on beside it - and neither agent searches
    or opens past stages. Nor what the learning read (the user, 2026-11-24:
    "reviewer和builder都不需要其它learning的lesson"): no finder, and neither
    agent has open_case or open_reason."""

    def test_none_read_none_searched_and_no_stage_tools(self) -> None:
        from personalized_agent.agent.work import runner as runner_module
        models = _Gated()
        said, run = self._start(models)
        self.assertTrue(models.reached.wait(30), "the round never began")
        try:
            # (The record of stages the thorough way's run read - its live unit, its writer, its lessons and its
            # project's tasks learned meanwhile - went with it, 2026-12-16: "thorough 可以都删掉".)
            self.assertIsNone(run.finder, "what the learning read is given to no run (2026-11-24)")
            # (The reviewer's tools went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
            builder = {one.name for one in run.tools.specs()}
            for name in ("search_stages", "open_stage"):
                self.assertNotIn(name, builder)
            # The user's records, the work agent's to search; their files
            # searched directly - no local index, no search_files (the user,
            # 2026-11-22: "remove it") - and the agent told where things are.
            # (search_records went into search_context, the one search of the record - 2026-11-28, f0e90e6)
            self.assertIn("search_context", builder)
            self.assertNotIn("search_records", builder)
            self.assertNotIn("search_files", builder)
            self.assertTrue({"find_in_files", "find_files"} <= builder)
            system = run._system()
            self.assertIn(runner_module.WHERE_THINGS_ARE, system)
            self.assertNotIn("{where_things_are}", system)
            # What was learned: neither's (2026-11-24).
            self.assertFalse({"open_case", "open_reason"} & builder)
        finally:
            models.go.set()


if __name__ == "__main__":
    unittest.main()

