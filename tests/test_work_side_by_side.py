"""THE CHECKS THAT DO NOT DEPEND ON ONE ANOTHER, SIDE BY SIDE (the
user, 2026-10-28) - only calls that were separate already: no call split,
none merged. The two final checks at once. Each told where its own writing goes; one at a time while
the computer is busy. (A full review's cards at once went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""

from __future__ import annotations

import json
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from test_experience_debugger import _DebuggerBase, _Models
from test_final_checks import _Checked

from personalized_agent.agent.work import parallel
from personalized_agent.agent.work.runner import DONE, Run

#: Both sides must be in their call at once for either to go on.
MEET_SECONDS = 20


class _Meeting:
    """Calls marked by their words, each waiting for the other to begin."""

    def __init__(self, count=2):
        self.met = threading.Barrier(count, timeout=MEET_SECONDS)
        self.broken = False
        self.came = 0

    def meet(self):
        self.came += 1
        try:
            self.met.wait()
        except threading.BrokenBarrierError:
            self.broken = True


class TheAtOnceHelperTests(unittest.TestCase):

    def _stub(self):
        return SimpleNamespace(id="run_x")

    def test_side_by_side_in_order_and_a_failure_raised_once_all_are_back(self) -> None:
        meeting = _Meeting(3)
        done = []

        def one(n):
            def go():
                meeting.meet()
                done.append(n)
                return n
            return go
        with mock.patch.object(parallel, "machine_busy", return_value=False):
            self.assertEqual(Run._at_once(self._stub(), [one(1), one(2), one(3)]), [1, 2, 3])
        self.assertEqual(meeting.came, 3)
        self.assertFalse(meeting.broken, "all three were in their call at once")

        def bad():
            raise RuntimeError("the model went away")
        with mock.patch.object(parallel, "machine_busy", return_value=False):
            with self.assertRaises(RuntimeError):
                Run._at_once(self._stub(), [bad, lambda: done.append("after") or 1])
        self.assertIn("after", done, "the other was let finish")

    def test_one_at_a_time_while_the_computer_is_busy(self) -> None:
        going = {"now": 0, "most": 0}

        def one():
            going["now"] += 1
            going["most"] = max(going["most"], going["now"])
            time.sleep(0.05)
            going["now"] -= 1
            return 1
        with mock.patch.object(parallel, "machine_busy", return_value=True):
            Run._at_once(self._stub(), [one, one, one])
        self.assertEqual(going["most"], 1)


# (A full review's cards each asked at once, then its conclusion, went with the thorough way, 2026-12-16:
# "thorough 可以都删掉".)


class TheFinalChecksSideBySideTests(_DebuggerBase):
    """Both final checks are the Experience debugger's single model's: the user's own work, done the quick way, has
    its privacy check alone. (The builder fixing on its card went with the thorough way, 2026-12-16: "thorough
    可以都删掉".)"""

    def setUp(self) -> None:
        super().setUp()
        self.app.work.final_checks = True

    def test_quality_and_privacy_at_once(self) -> None:
        meeting = _Meeting()

        class _Meet(_Checked):
            def invoke(inner_self, request, role=""):
                if any(mark in (request.system or "") for mark in _Checked.MARKS.values()):
                    meeting.meet()
                    self.assertIn("OTHER CHECKS RUN BESIDE YOU", json.dumps(request.messages))
                return _Checked.invoke(inner_self, request, role)
        models = _Meet(_Models(alone_turns=1))
        self.app.work.models = models
        project = self._project()
        with mock.patch.object(parallel, "machine_busy", return_value=False):
            self._start(project, "single")
            run = self._finished(project, "single")
        self.assertEqual(run["status"], DONE, run["log"][-6:])
        self.assertEqual(meeting.came, 2)
        self.assertFalse(meeting.broken, "the two checks were asked at the same time")
        self.assertTrue(run["plan"]["final_checks"]["privacy"]["passed"])


if __name__ == "__main__":
    unittest.main()
