"""THE APPLICATION CLOSING - Quit, or an update taken up (the user,
2026-10-28): every run going is asked to stop cleanly, waited for no longer
than it may. A run of one model keeps no progress point: marked interrupted
at the next start, it goes on from its last turn. (A round's progress point
- in a round, the round and what it did in it; between rounds, after the
last - went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""

from __future__ import annotations

import json
import threading
import time

from test_work_runs import _TwoAgents
from test_work_versions import _RunsBase


class _HeldIn(_TwoAgents):
    """Answers as the quick agent does - and holds the call whose words say
    `where` until let go, saying when it is there."""

    def __init__(self, where, after_tools=0, **kwargs):
        kwargs.setdefault("rounds_to_complete", 99)
        super().__init__(**kwargs)
        self.where, self.after_tools = where, after_tools
        self.there = threading.Event()
        self.go = threading.Event()

    def invoke(self, request, role=""):
        text = json.dumps(request.messages, default=str)
        tools = sum(1 for one in request.messages if one["role"] == "assistant")
        if ("on your own" in (request.system or "") and self.where in text
                and tools >= self.after_tools and not self.go.is_set()):
            self.there.set()
            self.go.wait(30)
        return super().invoke(request, role)


class ClosedCleanlyTests(_RunsBase):

    def _start(self, models):
        self.app.work.models = models
        started = self.app.work.start(self.unit, "write the notes")
        self.assertNotIn("error", started, started)
        self.assertTrue(models.there.wait(30), "the run did not get there")
        return started["run"]

    def test_a_quick_run_keeps_no_point(self) -> None:
        models = _HeldIn("write the notes", after_tools=1)
        run_id = self._start(models)
        try:
            self.assertEqual(self.app.work.close("it was quit"), [])
        finally:
            self.app.work.stop(run_id, now=True)
            models.go.set()
            self._wait(run_id)

    def test_nothing_going_nothing_kept(self) -> None:
        self.assertEqual(self.app.work.close("it was quit"), [])

    def test_the_closing_waits_no_longer_than_it_may(self) -> None:
        from unittest import mock
        from personalized_agent.agent.work import runner as runner_module
        models = _HeldIn("write the notes", after_tools=1)
        run_id = self._start(models)
        slow = threading.Event()
        with mock.patch.object(runner_module.Run, "close_for",
                               lambda run, why: slow.wait(10)):
            began = time.monotonic()
            self.assertEqual(self.app.work.close("it was quit", seconds=0.5), [])
            self.assertLess(time.monotonic() - began, 5)
        slow.set()
        models.go.set()
        self.app.work.stop(run_id, now=True)
        self._wait(run_id)


class TheApplicationClosesItsWorkTests(_RunsBase):

    def _closed(self, updating=None):
        from unittest import mock
        asked = []
        self.app.work.close = lambda why, **_: asked.append(why) or []
        self.app.config.set("api_port", 8943)
        with mock.patch.object(self.app.updater, "updating", return_value=updating):
            self.app.start(with_api=False)
            self.app.stop()
        self.assertIn("WorkRuns", self.app._shutdown_spent)
        return asked

    def test_quit(self) -> None:
        self.assertEqual(self._closed(), ["it was quit"])

    def test_an_update(self) -> None:
        self.assertEqual(self._closed({"to": "0.3.0", "step": "installing"}), ["for an update"])
