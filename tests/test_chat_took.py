"""AN ANSWER'S "TOOK": TILL ITS FIRST WORDS WERE SHOWN (the user, 2026-11-26: "这个took 9.1秒是算输出结束的时间吗，这个算输出开始的
时间就行了"). Made up."""

from __future__ import annotations

import time
import unittest
from unittest import mock
from pathlib import Path

import support  # noqa: F401
from support import TemporaryAgent

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"


class TookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.core = self.agent.app.agent

    @mock.patch("personalized_agent.agent.core.agent_core.AgentCore.WRITTEN_AS_IT_COMES", True)  # as it was written: shown whole since 2026-12-16
    def test_the_first_words_shown_are_its_moment(self) -> None:
        shown = []
        before = time.monotonic()
        self.core._reply_so_far("task_tides", "", shown.append)
        self.assertNotIn("task_tides", self.core.first_words_at, "nothing shown yet")
        self.core._reply_so_far("task_tides", "The tide", shown.append)
        first = self.core.first_words_at["task_tides"]
        self.assertGreaterEqual(first, before)
        self.core._reply_so_far("task_tides", "The tide turns at noon.", shown.append)
        self.assertEqual(self.core.first_words_at["task_tides"], first, "its first, not its last")
        self.core._reply_so_far("task_other", '{"tool": "x"}', shown.append)
        self.assertNotIn("task_other", self.core.first_words_at, "a tool call written out is no reply")
        source = (ROOT / "agent" / "core" / "agent_core.py").read_text(encoding="utf-8")
        self.assertIn('first = self.first_words_at.pop(str(result.get("task_id") or ""), None)', source)

    def test_shown_whole_nothing_as_it_is_written(self) -> None:
        """The user, 2026-12-16: "滚动出字幕好像省不了多少时间，要不一次性全出了吧" - nothing of it till it is whole, so its
        "Took" is till then (no first words kept)."""
        self.assertFalse(type(self.core).WRITTEN_AS_IT_COMES)
        shown = []
        self.core._reply_so_far("task_tides", "The tide turns at noon.", shown.append)
        self.assertEqual(shown, [])
        self.assertNotIn("task_tides", self.core.first_words_at)


class AQuestionAboutTheScreenLooksTests(unittest.TestCase):
    def test_both_voices_are_told_to_look(self) -> None:
        """2026-11-26: "如果用户的问题和当前屏幕是有关的，都要看屏幕" - never from the window's title or an earlier picture."""
        from personalized_agent.agent import two_speed
        for note in (two_speed.QUICK_SCREEN_NOTE, two_speed.FULL_SCREEN_NOTE):
            self.assertIn("Whenever their question has to do with what is on their screen now", note)
            self.assertIn("the window's title or an earlier picture", note)
            self.assertIn("nothing to do with their screen: no", note)
        self.assertIn('{"look": true}', two_speed.QUICK_SCREEN_NOTE)
        self.assertIn("look_at_screen", two_speed.FULL_SCREEN_NOTE)


if __name__ == "__main__":
    unittest.main()
