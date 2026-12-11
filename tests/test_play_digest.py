"""PLAY READS THE DAYS ITSELF (v4-light, the user, 2026-11-25): each day's states read into its summary and threads (the
world's design and places, in the shape of important_tasks) and its milestones (the keepsakes, in the shape of
moments_between) - each day once, again when its states grew. Everything here is made up."""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from support import TemporaryAgent


class _Model:
    def __init__(self):
        self.asked = []

    def invoke(self, request, role=None):
        self.asked.append((request.task, role))
        if request.task == "play_day_summary":
            text = json.dumps({"summary": "A day on the orchard survey.", "threads": [
                {"id": "new", "name": "The orchard survey", "what": "fitting the soil model", "minutes": 180,
                 "kind": "work"}]})
        else:
            thread = request.messages[0]["content"].split("[", 1)[1].split("]", 1)[0]
            text = json.dumps({"milestones": [{"title": "The soil model fits", "what": "the first fit came out",
                                               "at": "2026-11-23T15:00:00", "thread": thread, "kind": "made"}]})
        return SimpleNamespace(tool_calls=[], text=text, raw_content=None, usage=None, stop_reason="end_turn")


class ThePlayDigestTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def test_a_day_read_into_threads_and_milestones_once(self) -> None:
        day = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        start = datetime.fromisoformat(day).astimezone()
        for n in range(3):
            at = (start + timedelta(hours=10 + n)).isoformat()
            written = self.app.heartbeat._write_states("task_1", [{
                "title": f"They are fitting the soil model, part {n}.", "detail": "The orchard survey.",
                "minutes": 60, "starts_at": at, "ends_at": at, "kind": "work"}])
            # Written as of now: dated back to that day, as the heartbeat writes a day's states.
            self.app.db.execute("UPDATE states SET starts_at = ? WHERE id = ?", (at, written[0]["id"]))
        digest = self.app.play_digest
        digest.models = model = _Model()
        since = start.isoformat()
        until = (start + timedelta(hours=23)).isoformat()
        tasks = digest.tasks(since, until)
        self.assertEqual([one["title"] for one in tasks], ["The orchard survey"])
        self.assertEqual(tasks[0]["day_minutes"], {day: 180.0})
        self.assertEqual(tasks[0]["story"][0]["step"], "The soil model fits")
        moments = digest.moments(since, until)
        self.assertEqual(len(moments), 1)
        self.assertEqual(moments[0]["described"]["title"], "The soil model fits")
        self.assertIn("A day on the orchard survey.", digest.history(since, until))
        self.assertEqual([task for task, _role in model.asked], ["play_day_summary", "play_milestones"],
                         "each day read once")
        self.assertTrue(all(role == "primary" for _task, role in model.asked), "on the large model")
        self.assertIs(self.app.play_world.tasks.__self__ if hasattr(self.app.play_world.tasks, "__self__") else None,
                      None)


if __name__ == "__main__":
    unittest.main()
