"""IN A BUILD WITH THE DEBUGGER, EACH MODEL CALL'S OWN TOOL CALLS KEPT WITH IT, AND THE WORK'S LOG KEEPING A TOOL'S RESULT
AS LONG AS THE MODEL WAS GIVEN IT (the user, 2026-12-13: "我觉得可以只在debugger里记" - "上限改成和模型能看到的一样多" -
"debugger是存完整版"). A build without it keeps nothing of the calls, and 1200 characters of a result in the log."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent.work import runner
from personalized_agent.models import call_history as ch
from personalized_agent.models.call_history import CallHistory, read
from personalized_agent.models.providers import mcp_bridge


def _response(exchanges):
    usage = SimpleNamespace(input_tokens=12, output_tokens=30)
    return SimpleNamespace(text="Found it.", stop_reason="end_turn", usage=usage, model="claude-opus-5-5",
                           tool_exchanges=exchanges)


class CallsKeptTests(unittest.TestCase):

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="pa-tool-calls-"))
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _keep(self, exchanges, available=True):
        request = SimpleNamespace(task="agent_instruction", messages=[{"role": "user", "content": "Where is it?"}],
                                  system="", tools=[SimpleNamespace(name="search_context")])
        return CallHistory(self.folder, None, available=lambda: available).keep(
            request, role="chat", provider="claude_code", model="m", answered="m", response=_response(exchanges),
            latency_ms=10, cost=None)

    def test_each_tool_the_call_ran_kept_in_order(self) -> None:
        ran = [{"name": "search_context", "arguments": {"query": "allotment rota"}, "result": '{"found": []}',
                "error": False},
               {"name": "read_found", "arguments": {"ids": ["ev_1"]}, "result": "x" * 30000, "error": False}]
        kept = read(self._keep(ran))
        self.assertEqual(kept["tool_calls"], ran)
        self.assertNotIn("tool_calls_cut", kept)

    def test_none_ran_nothing_said(self) -> None:
        self.assertNotIn("tool_calls", read(self._keep([])))

    def test_past_its_most_the_rest_by_name_and_arguments(self) -> None:
        ran = [{"name": "read_found", "arguments": {"ids": [str(n)]}, "result": "y" * 400, "error": False}
               for n in range(3)]
        with mock.patch.object(ch, "MOST_CHARS", 1000):
            kept = read(self._keep(ran))
        self.assertTrue(kept["tool_calls_cut"])
        self.assertEqual(kept["tool_calls"][0]["result"], "y" * 400)
        self.assertEqual(kept["tool_calls"][2], {"name": "read_found", "arguments": {"ids": ["2"]}})

    def test_without_the_debugger_nothing_kept(self) -> None:
        self.assertIsNone(self._keep([{"name": "search_context", "arguments": {}, "result": "{}"}], available=False))


class LogResultTests(unittest.TestCase):

    def test_as_long_as_the_model_was_given_it_with_the_debugger_else_1200(self) -> None:
        with mock.patch("personalized_agent.build_flags.debugger_available", lambda: True):
            self.assertEqual(runner._log_result_most(), mcp_bridge.MOST_RESULT)
        with mock.patch("personalized_agent.build_flags.debugger_available", lambda: False):
            self.assertEqual(runner._log_result_most(), 1200)
        self.assertEqual(runner.LOG_RESULT_MOST, 1200)

    def test_the_work_log_keeps_it_so(self) -> None:
        source = Path(runner.__file__).read_text(encoding="utf-8")
        used = source.split("    def _tool_used(", 1)[1].split("\n    def ", 1)[0]
        self.assertIn('"result": result[:_log_result_most()],', used)
        self.assertNotIn("result[:1200]", used)


if __name__ == "__main__":
    unittest.main()
