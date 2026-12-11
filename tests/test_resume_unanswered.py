"""A message left unanswered when the app closed, answered once it is back (the user, 2026-11-22: "我刚刚推出的时候你的agent
还没回复完，但是重启他就不回复了"). Made up."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent


class ResumeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.speed = self.app.two_speed

    def test_the_last_words_without_an_answer_answered_once(self) -> None:
        side = self.app.side_conversation()
        self.app.conversations.add_message(side, "assistant", "The harbour residency closes tomorrow.", metadata={})
        self.app.conversations.add_message(side, "user", "Not needed: the referees", metadata={"origin": "user"})
        begun = []
        with mock.patch.object(self.speed, "_begin", side_effect=lambda cid, job: begun.append((cid, job)) or
                               self.speed._turns.__setitem__(job["turn"], {"state": "running"})):
            turns = self.speed.resume_unanswered([side])
            self.assertEqual(len(turns), 1)
            self.assertEqual(begun[0][1]["text"], "Not needed: the referees")
            self.assertEqual(self.speed.resume_unanswered([side]), [], "once")

    def test_an_answered_or_old_one_left_alone(self) -> None:
        side = self.app.side_conversation()
        self.app.conversations.add_message(side, "user", "Hello", metadata={"origin": "user"})
        self.app.conversations.add_message(side, "assistant", "Hi", metadata={})
        with mock.patch.object(self.speed, "_begin", side_effect=lambda *a: self.fail("begun")):
            self.assertEqual(self.speed.resume_unanswered([side]), [])
            later = datetime.now(timezone.utc) + timedelta(hours=self.speed.RESUME_HOURS + 1)
            self.app.conversations.add_message(side, "user", "Old words", metadata={"origin": "user"})
            self.assertEqual(self.speed.resume_unanswered([side], now=later), [], "too long ago")

    def test_a_message_said_since_the_start_or_being_answered_left_alone(self) -> None:
        """2026-11-26: "怎么跳出来2个" - sent just after the start, its quick answer not yet kept: answered once."""
        side = self.app.side_conversation()
        started = datetime.now(timezone.utc).isoformat()
        self.app.conversations.add_message(side, "user", "What is one and one?", metadata={"origin": "user"})
        with mock.patch.object(self.speed, "_begin", side_effect=lambda *a: self.fail("begun")):
            self.assertEqual(self.speed.resume_unanswered([side], before=started), [], "said since the start")
            with self.speed._lock:
                self.speed._turns["turn_now"] = {"state": "running", "conversation_id": side}
            self.assertEqual(self.speed.resume_unanswered([side]), [], "a turn of it under way")
        app = (Path(__file__).resolve().parents[1] / "personalized_agent" / "app.py").read_text(encoding="utf-8")
        self.assertIn("before=came_back)", app)

    def test_the_side_panel_shows_a_turn_it_did_not_start(self) -> None:
        notes = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "notes.js").read_text(
            encoding="utf-8")
        self.assertIn("state.conversation_id !== sideChat.id", notes)
        self.assertIn('line = sideSay("agent", "Looking into it…", "working");', notes)


if __name__ == "__main__":
    unittest.main()
