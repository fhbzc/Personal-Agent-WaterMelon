"""THE LAST MOMENTS BEFORE A CRASH, KEPT (the user, 2026-12-16: "为什么刚刚闪退了" - "可以，你加吧"): a crash inside
Windows' own text input left nothing - faulthandler, on Windows, writes only for an exception with the error bit. So
what the window's side did lately and where each thread is are written every two seconds, and the next start keeps them
with the crash's file. No window is opened here."""

from __future__ import annotations

import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from personalized_agent import __main__ as main_module
from personalized_agent.common import last_moments
from personalized_agent.common.paths import AppPaths, resolve_root


class TheNotes(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="moments-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        last_moments._events.clear()
        self.addCleanup(last_moments._events.clear)
        self.addCleanup(setattr, last_moments, "_path", None)

    def test_noted_with_its_thread_and_the_oldest_let_go(self) -> None:
        for one in range(last_moments.EVENTS_MOST + 5):
            last_moments.note(f"step {one}")
        events = list(last_moments._events)
        self.assertEqual(len(events), last_moments.EVENTS_MOST)
        self.assertIn("step 5", events[0])
        self.assertIn(f"[{threading.current_thread().name}]", events[-1])

    def test_written_whole_with_every_threads_place(self) -> None:
        last_moments.note("the tray's open_from_the_tray clicked")
        last_moments._path = self.folder / last_moments.FILE_NAME
        last_moments.write_now()
        said = (self.folder / last_moments.FILE_NAME).read_text(encoding="utf-8")
        self.assertIn("the tray's open_from_the_tray clicked", said)
        self.assertIn(f"{threading.current_thread().name}: ", said)
        self.assertIn("test_last_moments.py:", said, "where this thread is")
        self.assertFalse((self.folder / (last_moments.FILE_NAME + ".part")).exists())

    def test_the_tray_says_what_was_clicked(self) -> None:
        from personalized_agent.ui.tray import Tray
        put = []
        desktop = mock.Mock()
        desktop.queue.put = put.append

        def open_from_the_tray() -> None:
            pass
        with self.assertLogs("personalized_agent.ui.tray", level="INFO") as said:
            Tray(desktop)._later(open_from_the_tray)()
        self.assertIn("the tray's open_from_the_tray clicked", said.output[0])
        self.assertIn("open_from_the_tray clicked", list(last_moments._events)[-1])
        self.assertEqual(put, [("call", open_from_the_tray)])


class KeptWithTheCrash(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="moments-crash-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(last_moments.stop)
        self.logs = AppPaths(resolve_root(self.root)).logs_dir

    def test_the_last_runs_moments_go_with_its_crash(self) -> None:
        import faulthandler
        self.logs.mkdir(parents=True, exist_ok=True)
        (self.logs / "crash.txt").write_text(f"started {main_module.CRASH_FILE_MARK}\n", encoding="utf-8")
        (self.logs / last_moments.FILE_NAME).write_text("Lately (oldest first):\n  a pop-up moved\n",
                                                         encoding="utf-8")
        with mock.patch("personalized_agent.build_flags.debugger_available", return_value=True), \
                mock.patch("atexit.register"), mock.patch.object(last_moments, "start") as started:
            with self.assertLogs(main_module.log, level="WARNING"):
                main_module._record_crashes(self.root)
        self.addCleanup(lambda: main_module._CRASH_FILE.close())
        self.addCleanup(faulthandler.disable)
        [kept] = list(self.logs.glob("crash-*.txt"))
        said = kept.read_text(encoding="utf-8")
        self.assertIn("its last moments", said)
        self.assertIn("a pop-up moved", said)
        started.assert_called_once_with(self.logs)


if __name__ == "__main__":
    unittest.main()
