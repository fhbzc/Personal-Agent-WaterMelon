"""THE AGENT SAYS IT IS SPEAKING WHILE A REPLY COMES OUT (the user, 2026-11-06), the quick one or the full one
(once for the avatar's mouth - the avatar never shown since 2026-11-23)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.core import agent_core


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.spoken = []
        self.app.bus.subscribe("agent.speaking", lambda _t, said: self.spoken.append(said["seconds"]))


class TheAgentSaysSoTests(_Base):
    @mock.patch("personalized_agent.agent.core.agent_core.AgentCore.WRITTEN_AS_IT_COMES", True)  # as it was written: shown whole since 2026-12-16
    def test_as_a_reply_is_written(self) -> None:
        told = []
        self.app.agent._reply_so_far("t1", "Hello", told.append)
        self.assertEqual(told, ["Hello"])
        self.assertEqual(self.spoken, [agent_core.STREAM_SECONDS])

    @mock.patch("personalized_agent.agent.core.agent_core.AgentCore.WRITTEN_AS_IT_COMES", True)  # as it was written: shown whole since 2026-12-16
    def test_not_at_every_word(self) -> None:
        for text in ("H", "He", "Hel", "Hell"):
            self.app.agent._reply_so_far("t1", text, lambda _text: None)
        self.assertEqual(len(self.spoken), 1)

    def test_work_nobody_is_reading_says_nothing(self) -> None:
        self.app.agent._reply_so_far("t1", "Hello", None)
        self.assertEqual(self.spoken, [])

    def test_a_tool_call_written_out_is_no_reply(self) -> None:
        self.app.agent._reply_so_far("t1", '{"tool": "x"}', lambda _text: None)
        self.assertEqual(self.spoken, [])

    def test_a_reply_all_at_once_for_about_as_long_as_it_takes(self) -> None:
        self.app.agent.speaks_whole("Yes.")
        self.app.agent.speaks_whole("word " * 100)
        self.assertEqual(self.spoken, [agent_core.MOST_SPOKEN_SECONDS / 4,
                                       agent_core.MOST_SPOKEN_SECONDS])

    def test_nothing_said_nothing_shown(self) -> None:
        self.app.agent.speaks_whole("  ")
        self.assertEqual(self.spoken, [])

    def test_the_quick_reply(self) -> None:
        answer = SimpleNamespace(text=json.dumps({"reply": "Noted.", "full_agent": "stop"}))
        self.app.two_speed.models = SimpleNamespace(invoke=lambda *_a, **_k: answer)
        self.app.two_speed.send("Hello")
        self.assertEqual(len(self.spoken), 1)

    def test_the_full_reply_written_at_once(self) -> None:
        self.app.agent.handle_message("hello")
        self.assertEqual(len(self.spoken), 1)

    @mock.patch("personalized_agent.agent.core.agent_core.AgentCore.WRITTEN_AS_IT_COMES", True)  # as it was written: shown whole since 2026-12-16
    def test_the_full_reply_as_it_came_is_not_said_twice(self) -> None:
        real = self.app.agent.run_instruction

        def written(asked, context, debug=False):
            self.app.agent._reply_so_far("t1", "Hello", context["on_text"])
            return real(asked, context, debug=debug)
        with mock.patch.object(self.app.agent, "run_instruction", written):
            self.app.agent.handle_message("hello", on_text=lambda _text: None)
        self.assertEqual(self.spoken, [agent_core.STREAM_SECONDS])


if __name__ == "__main__":
    unittest.main()
