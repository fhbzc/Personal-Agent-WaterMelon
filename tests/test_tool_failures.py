"""EVERY TOOL FAILURE OF THE SMALL BATCH AND OF A WORK SESSION'S RUN, WRITTEN DOWN (the user, 2026-11-24: a card said a
"write tool timed out" and nobody could find why). A fake tool that raises, times out, is refused or answers with an
error: each written to the app log - the run, the tool, its arguments' NAMES (never their values), the error's type
and message, how long it took - and kept with the run's record ("tool_failures", capped), carried to its hand-off
report. Everything here is made up."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent.work import tool_failures as tf
from personalized_agent.models.base import ToolSpec

SECRET = "the ferry office's private note"


def _spec(name):
    return ToolSpec(name, name, {"type": "object", "properties": {"path": {"type": "string"}}})


class _Tools:
    """Tools faked: write_file times out, read_file answers an error, find_files raises, list_dir works."""
    guard = None

    def __init__(self):
        self.called = []

    def specs(self, writing=True):
        return [_spec(one) for one in ("write_file", "read_file", "find_files", "list_dir")]

    def know_addresses(self, _text):
        pass

    def call(self, name, arguments):
        self.called.append(name)
        if name == "write_file":
            raise TimeoutError("the write did not finish in 30s")
        if name == "read_file":
            return {"error": "FileNotFoundError: no such file d/missing.md"}
        if name == "find_files":
            raise RuntimeError("the index broke")
        return {"entries": []}


class TheRecordTests(unittest.TestCase):

    def test_each_kind_logged_without_the_arguments_values_and_kept(self) -> None:
        kept = []
        with self.assertLogs(tf.log, level="WARNING") as logged:
            with self.assertRaises(TimeoutError):
                tf.watched(kept, "a work run's worker", "run_1", "write_file",
                           {"path": "d/a.md", "content": SECRET}, lambda: (_ for _ in ()).throw(
                               TimeoutError("timed out after 30s")))
            with self.assertRaises(ValueError):
                tf.watched(kept, "w", "run_1", "edit_file", {"path": "x"},
                           lambda: (_ for _ in ()).throw(ValueError("bad edit")))
            tf.watched(kept, "w", "run_1", "read_file", {"path": "x"},
                       lambda: {"error": "FileNotFoundError: no such file"})
            tf.watched(kept, "w", "run_1", "write_file", {"path": "/etc/x"},
                       lambda: {"error": "security_violation", "message": "outside the folder"})
            tf.watched(kept, "w", "run_1", "run_python", {"code": SECRET},
                       lambda: {"timed_out": True, "stdout": SECRET})
            tf.refused(kept, "w", "run_1", "delete_file", {"path": "x"}, {"error": "no tool delete_file here"})
            self.assertEqual(tf.watched(kept, "w", "run_1", "list_dir", {}, lambda: {"entries": []}),
                             {"entries": []})
        self.assertEqual([one["kind"] for one in kept],
                         ["timeout", "exception", "error", "refused", "timeout", "refused"])
        self.assertEqual(kept[0]["type"], "TimeoutError")
        self.assertEqual(kept[0]["argument_keys"], ["content", "path"])
        self.assertEqual((kept[0]["run"], kept[0]["tool"]), ("run_1", "write_file"))
        self.assertEqual((kept[2]["type"], kept[2]["message"]), ("FileNotFoundError", "no such file"))
        self.assertEqual(kept[3]["type"], "SecurityViolation")
        self.assertIsInstance(kept[0]["seconds"], float)
        text = "\n".join(logged.output)
        self.assertNotIn(SECRET, text, "never the arguments' values")
        self.assertNotIn(SECRET, json.dumps(kept))
        self.assertIn("run_1", text)
        self.assertIn("write_file (arguments: content, path) - timeout TimeoutError: timed out after 30s", text)

    def test_capped_the_latest_kept_counted(self) -> None:
        kept = []
        with self.assertLogs(tf.log, level="WARNING"):
            for n in range(tf.MOST_KEPT + 5):
                tf.refused(kept, "w", "run_1", f"tool{n}", {}, {"error": "no tool here"})
        self.assertEqual(len(kept), tf.MOST_KEPT)
        self.assertEqual(kept[-1]["n"], tf.MOST_KEPT + 5)
        self.assertEqual(kept[-1]["tool"], f"tool{tf.MOST_KEPT + 4}")

    def test_a_tools_own_error_is_not_a_refusal(self) -> None:
        self.assertEqual(tf.error_of({"error": "ConnectionRefusedError: refused"})["kind"], "error")
        self.assertIsNone(tf.error_of({"ok": True}))
        self.assertIsNone(tf.error_of("text"))


class TheSmallBatchTests(unittest.TestCase):

    def test_its_tools_failures_logged_and_kept_with_its_record(self) -> None:
        from personalized_agent.agent.work_stage.small import SmallBatch

        class _Model:
            def __init__(self):
                self.asked = []

            def invoke(self, request, role=None):
                self.asked.append(request)
                go = request.tool_runner
                for name in ("write_file", "read_file", "find_files", "list_dir", "not_offered"):
                    go(name, {"path": "d/a.md", "content": SECRET})
                return SimpleNamespace(tool_calls=[], raw_content=None, stop_reason="end_turn",
                                       usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                                       text=json.dumps({"items": [{"id": "td-a", "result": "needs the user",
                                                                   "why": "the write timed out"}]}))

        tools = _Tools()
        with tempfile.TemporaryDirectory() as there:
            batch = SmallBatch(_Model(), lambda folder, read_also: tools)
            with self.assertLogs("personalized_agent.agent.work.tool_failures", level="WARNING") as logged:
                out = batch.run([{"todo": "td-a", "project": "p1", "project_title": "Harbour",
                                  "text": "Reply to the ferry office"}], {}, "", Path(there) / "2026-11-24 0900", [])
        kept = out["tool_failures"]
        self.assertEqual([(one["tool"], one["kind"]) for one in kept],
                         [("write_file", "timeout"), ("read_file", "error"), ("find_files", "exception"),
                          ("not_offered", "refused")])
        self.assertEqual(kept[0]["run"], "2026-11-24 0900")
        self.assertIn("small batch", kept[0]["where"])
        self.assertEqual(kept[2]["type"], "RuntimeError")
        self.assertNotIn(SECRET, "\n".join(logged.output))
        self.assertEqual(tools.called, ["write_file", "read_file", "find_files", "list_dir"])


class TheRunTests(unittest.TestCase):

    def _run(self):
        from personalized_agent.agent.work.runner import Run
        return SimpleNamespace(
            id="run_abc", plan={}, stop_now=False, stopping=False, activity="",
            _hold=lambda *_: None, _going=lambda **_: True, owner=SimpleNamespace(save=lambda r: None),
            NATIVE_CALLS_PER_ROUND=Run.NATIVE_CALLS_PER_ROUND)

    def test_a_native_calls_failures_kept_in_the_runs_plan(self) -> None:
        from personalized_agent.agent.work.runner import Run
        run = self._run()
        tools = _Tools()
        go = Run._tool_runner(run, tools, [_spec("write_file"), _spec("read_file")], "worker", True, False,
                              rounds_left=1)
        with self.assertLogs("personalized_agent.agent.work.tool_failures", level="WARNING") as logged:
            with self.assertRaises(TimeoutError):
                go("write_file", {"path": "notes.md", "content": SECRET})
            self.assertIn("error", go("read_file", {"path": "missing.md"}))
            self.assertIn("no tool", go("run_python", {"code": SECRET})["error"])
            run.stop_now = True
            self.assertIn("stopped", go("read_file", {"path": "x"})["error"])
        kept = run.plan["tool_failures"]
        self.assertEqual([(one["tool"], one["kind"]) for one in kept],
                         [("write_file", "timeout"), ("read_file", "error"), ("run_python", "refused"),
                          ("read_file", "refused")])
        self.assertEqual({one["run"] for one in kept}, {"run_abc"})
        self.assertIn("worker", kept[0]["where"])
        self.assertNotIn(SECRET, "\n".join(logged.output))

    def test_the_loops_calls_side_by_side_too(self) -> None:
        from personalized_agent.agent.work.runner import _run_calls
        run = self._run()
        calls = [SimpleNamespace(name="read_file", arguments={"path": "a"}),
                 SimpleNamespace(name="list_dir", arguments={"path": "."})]
        with self.assertLogs("personalized_agent.agent.work.tool_failures", level="WARNING"):
            answers = _run_calls(_Tools(), calls, run=run, who="worker")
        self.assertEqual(answers[1], {"entries": []})
        self.assertEqual([one["tool"] for one in run.plan["tool_failures"]], ["read_file"])
        # Without a run: as before, nothing kept.
        self.assertEqual(len(_run_calls(_Tools(), calls)), 2)


class TheHandOffTests(unittest.TestCase):

    def test_carried_from_the_runs_row_to_its_sessions_report(self) -> None:
        from personalized_agent.agent.work_stage.engine import RunEngine
        from personalized_agent.agent.work_stage.sessions import WorkSessions
        failure = {"tool": "write_file", "kind": "timeout", "type": "TimeoutError", "message": "30s",
                   "argument_keys": ["content", "path"], "seconds": 30.0, "run": "run_abc", "n": 1}
        work = SimpleNamespace(run_going=lambda _r: False,
                               run=lambda _r: {"status": "done", "plan": {"tool_failures": [failure]},
                                               "final": {"answer": "made it"}})
        with tempfile.TemporaryDirectory() as there:
            state = RunEngine(work, None, Path(there)).state("run_abc")
            self.assertEqual(state["tool_failures"], [failure])
            sessions = WorkSessions(Path(there), None, SimpleNamespace(append=lambda *a, **k: None),
                                    lambda *_: "", lambda *_: "")
            report = sessions._report({"project": "p1", "title": "Harbour", "run": "run_abc", "items": []}, state)
        self.assertEqual(report["tool_failures"], [failure])

    def test_the_small_batchs_with_each_of_its_reports(self) -> None:
        from support import TemporaryAgent
        from personalized_agent.agent.work_stage.stage import WorkStage
        from personalized_agent.common.step_notes import StepNotes, steps_root
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        now = datetime(2026, 11, 24, 9, 0, tzinfo=timezone.utc)
        stage = WorkStage(app.config, SimpleNamespace(), app.project_pictures,
                          notes=lambda step: StepNotes(step, steps_root(app.paths.data_dir)),
                          folder=Path(app.paths.data_dir) / "work_stage_test", engine=None,
                          deliver=lambda entry: True, ask=lambda *a: "held", level=lambda: "normal",
                          resources=lambda: {"known": False}, clock=lambda: now)
        failure = {"tool": "write_file", "kind": "timeout", "n": 1}
        stage.small = SimpleNamespace(run=lambda *a, **k: {
            "folder": "/x", "tool_failures": [failure],
            "results": [{"todo": "td-a", "project": "p1", "project_title": "Harbour", "text": "Reply",
                         "result": "needs the user", "why": "the write timed out", "deliverable": "", "where": "",
                         "left": "", "urgent": False, "deadline": {}, "references": {}}]})
        state = stage._state()
        state["small"] = [{"todo": "td-a", "project": "p1", "text": "Reply"}]
        stage._keep(state)
        record = stage._small_now()
        self.assertEqual(record["tool_failures"], [failure], "with the round's record")
        entries = stage.handoff.entries(("deliverable",))
        self.assertEqual([one.get("tool_failures") for one in entries], [[failure]], "with its report")


if __name__ == "__main__":
    unittest.main()
