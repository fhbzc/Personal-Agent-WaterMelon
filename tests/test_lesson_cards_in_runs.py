"""LESSON CARDS ARE NO LONGER A RUN'S (the learning started again,
2026-10-21 - learning/): a run of the user's work keeps no card. (The
reviewer's questions - asked in an answer of its own, answered by itself,
logged with the run - and the debugger's ways B and C that asked them went
with the thorough way, 2026-12-16: "thorough 可以都删掉".) No model is
called; the work is made up."""

from __future__ import annotations

import unittest

from support import TemporaryAgent
from test_work_runs import _TwoAgents

from personalized_agent.heartbeat.experience.lesson_cards import LessonCards


class TheUsersOwnWorkKeepsNoCardTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.unit = {"id": "task-notes1", "name": "Write notes", "kind": "task", "why": ""}
        self.cards = LessonCards(self.app.db)

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _run(self, models):
        import time
        self.app.work.models = models
        started = self.app.work.start(self.unit, "write the notes")
        self.assertNotIn("error", started, started)
        for _ in range(600):
            runs = self.app.work.runs(self.unit["id"])
            if runs and not runs[0]["alive"] and runs[0]["status"] != "running":
                break
            time.sleep(0.1)
        run = self.app.work.runs(self.unit["id"])[0]
        self.assertEqual(run["status"], "done", run["log"][-6:])
        return run

    def test_two_runs_still_no_card(self) -> None:
        self._run(_TwoAgents())
        self._run(_TwoAgents())
        self.assertEqual(self.cards.cards(), [])


if __name__ == "__main__":
    unittest.main()
