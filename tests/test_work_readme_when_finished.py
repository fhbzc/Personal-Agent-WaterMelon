"""A WORK'S README ONLY WHEN IT IS FINISHED (the user, 2026-12-13: "这个要做" - of "README 只在真正做完时写"): a run that
only stopped - waiting for an answer, for others, at a limit - writes none and leaves it due; the run of the same
work that finishes writes it, though that run wrote nothing itself."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent.work import runner
from personalized_agent.agent.work.runner import QUICK, Run


class WrittenWhenFinishedTests(unittest.TestCase):

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="pa-readme-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.files = []
        for name in ("email.md", "list.csv"):
            (self.folder / name).write_text("Dear Ada,", encoding="utf-8")
            self.files.append(str(self.folder / name))

    def _run(self, plan, variant="alone", wrote=1):
        written = []
        run = SimpleNamespace(
            plan=plan, variant=variant, _writes_made=wrote, final={}, used={"calls": 1, "tokens_in": 1,
                                                                             "tokens_out": 1},
            id="run_abcitem", unit={"name": "Email to Ada"}, instruction="Write to Ada.", stop_reason="",
            status="", _hand_over_its_report=lambda: None, _write=lambda *a: None, _note=lambda *a, **k: None,
            _minutes=lambda: 1.0, _judged_work=lambda: False,
            _readme=lambda finished, alone=False: written.append(finished) or "README.md")
        return run, written

    def _end(self, ended, plan, **kwargs):
        run, written = self._run(plan, **kwargs)
        Run._wrap_up_alone(run, ended)
        return written

    def test_only_stopped_none_written_and_it_is_due(self) -> None:
        for ended in ("waiting for answer", "waiting on others", "paused", "stalled", "thorough"):
            plan = {"changed_files": self.files}
            self.assertEqual(self._end(ended, plan), [], ended)
            self.assertTrue(plan["readme_due"], ended)

    def test_finished_written_and_no_more_due(self) -> None:
        plan = {"changed_files": self.files}
        self.assertEqual(self._end("complete", plan), [True])
        self.assertFalse(plan["readme_due"])

    def test_quick_carried_on_writing_nothing_writes_the_one_due(self) -> None:
        plan = {"changed_files": self.files}
        self.assertEqual(self._end("waiting for answer", plan, variant=QUICK), [])
        self.assertTrue(plan["readme_due"])
        self.assertEqual(self._end("complete", plan, variant=QUICK, wrote=0), [True])
        self.assertFalse(plan["readme_due"])

    def test_quick_nothing_due_and_nothing_written_none(self) -> None:
        self.assertEqual(self._end("complete", {"changed_files": self.files}, variant=QUICK, wrote=0), [])

    def test_quick_one_file_none(self) -> None:
        self.assertEqual(self._end("complete", {"changed_files": self.files[:1]}, variant=QUICK), [])

    # (The full way too - its wrap-up's README - went with the thorough way, 2026-12-16: "thorough 可以都删掉".)

    def test_said_so_in_the_runner(self) -> None:
        self.assertIn("THE README ONLY WHEN THE WORK IS FINISHED", Path(runner.__file__).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
