"""THE MODEL'S OWN TOOLS, RECORDED (the user, 2026-11-28: a draft was read from a folder no record said how it was found -
"这个能加上吗 ... 可以的，这个记录下来"): each Read, Glob, Grep the client ran - what it was given, the start of what came
back - in the agent's record beside its own tools'."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models.base import ModelRequest
from personalized_agent.models.providers.claude_code_provider import _Stream


def _assistant(*blocks):
    return json.dumps({"type": "assistant", "message": {"id": "m1", "content": list(blocks),
                                                        "usage": {"input_tokens": 1, "output_tokens": 1}}})


class TheClientsOwnCallsTests(unittest.TestCase):

    def test_each_is_kept_with_what_it_was_given_and_what_came_back(self) -> None:
        stream = _Stream(ModelRequest(messages=[]), None, 60)
        stream.line(_assistant({"type": "tool_use", "id": "t1", "name": "Glob", "input": {"pattern": "**/*Marlow*"}},
                               {"type": "tool_use", "id": "t2", "name": "mcp__agent__read_file", "input": {"path": "x"}}))
        stream.line(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "C:\\work\\Draft (e8e8)\\letter.docx"}]}}))
        calls = stream.client_calls()
        self.assertEqual([one["name"] for one in calls], ["Glob"], "the agent's own tools are recorded by the agent")
        self.assertEqual(calls[0]["input"], {"pattern": "**/*Marlow*"})
        self.assertIn("letter.docx", calls[0]["result"])

    def test_the_chat_records_them_beside_its_own(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        core = agent.app.agent
        response = SimpleNamespace(usage=SimpleNamespace(details={"client_calls": [
            {"name": "Read", "input": {"file_path": "C:/w/letter.docx"}, "result": "Dear Committee"},
            {"name": "Grep", "input": {"pattern": "x"}, "result": "(refused) not allowed"}]}))
        core._record_client_calls("task_1", response)
        rows = agent.app.db.query("SELECT event_type, action, result FROM raw_edits WHERE task_id = 'task_1' "
                                  "ORDER BY timestamp")
        self.assertEqual([row["event_type"] for row in rows], ["agent.tool.client.Read", "agent.tool.client.Grep"])
        self.assertIn("letter.docx", rows[0]["action"])
        self.assertIn("Dear Committee", rows[0]["result"])


if __name__ == "__main__":
    unittest.main()
