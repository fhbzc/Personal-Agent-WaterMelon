"""THE USER'S CODING SESSIONS, LISTED, READ AND SPOKEN INTO (agent/coding_sessions.py; the user, 2026-12-06). Fictional
records in a folder of the test's own; nothing is run - the background turn's process and the running programs are
stood in for."""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from support import ROOT
from personalized_agent.agent import coding_sessions as cs
from personalized_agent.common import coding_sent
from personalized_agent.common.agent_sessions import SESSION_MARK

CLAUDE_ID = "5b1c2d3e-0000-4000-8000-00000000abcd"
CODEX_ID = "7f00aa11-0000-4000-8000-0000000000ef"


class _Config:
    def __init__(self, private=()):
        self.private = list(private)

    def get(self, key, default=None):
        return default

    def lines(self, _key):
        return self.private


def _write(path: Path, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


class CodingSessionsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.work, ignore_errors=True))
        self.harbour = self.work / "harbour"
        self.harbour.mkdir()
        self.claude, self.codex = self.work / "claude", self.work / "codex"
        at = "2026-12-01T10:00:0{}Z"
        _write(self.claude / "C--harbour" / f"{CLAUDE_ID}.jsonl", [
            {"type": "user", "entrypoint": "cli", "cwd": str(self.harbour), "timestamp": at.format(1), "sessionId": CLAUDE_ID,
             "message": {"role": "user", "content": "Plan the harbour survey"}},
            {"type": "assistant", "cwd": str(self.harbour), "timestamp": at.format(2), "message": {"role": "assistant",
             "content": [{"type": "text", "text": "Listing the folder."},
                         {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}]}},
            {"type": "user", "cwd": str(self.harbour), "timestamp": at.format(3), "message": {"role": "user",
             "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "notes.md\npassword: hunter2harbour"}]}},
            {"type": "assistant", "cwd": str(self.harbour), "timestamp": at.format(4), "message": {"role": "assistant",
             "content": [{"type": "text", "text": "The survey plan is in notes.md."}]}}])
        # the application's own session: never listed
        _write(self.claude / "C--harbour" / f"{SESSION_MARK}-0000-4000-8000-000000000001.jsonl", [
            {"type": "user", "entrypoint": "sdk-cli", "cwd": str(self.harbour), "timestamp": at.format(1),
             "message": {"role": "user", "content": "the agent's own call"}}])
        _write(self.codex / "2026" / "12" / "01" / f"rollout-2026-12-01T10-00-00-{CODEX_ID}.jsonl", [
            {"type": "session_meta", "timestamp": at.format(1), "payload": {"id": CODEX_ID, "cwd": str(self.harbour),
                                                                           "source": "cli"}},
            {"type": "response_item", "timestamp": at.format(2), "payload": {"type": "message", "role": "user",
             "content": [{"type": "input_text", "text": "Count the ferries"}]}},
            {"type": "response_item", "timestamp": at.format(3), "payload": {"type": "function_call", "name": "shell",
             "arguments": "{\"command\": [\"wc\", \"-l\", \"ferries.txt\"]}"}},
            {"type": "response_item", "timestamp": at.format(4), "payload": {"type": "message", "role": "assistant",
             "content": [{"type": "output_text", "text": "Twelve ferries."}]}}])
        coding_sent.forget_all()
        coding_sent.set_folder(self.work / "data")
        self.addCleanup(lambda: coding_sent.set_folder(None))
        self.told, self.ran, self.running = [], [], []

    def _tools(self, screen=True, private=(), answer=None):
        def run(command, **kw):
            self.ran.append((command, kw))
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(answer or {"result": "Done."}).encode(),
                                               stderr=b"")
        return cs.CodingSessions(_Config(private), lambda: str(self.work / "agent-data"),
                                 lambda title, words: self.told.append((title, words)), screen=screen,
                                 run=run, program=lambda tool: f"/bin/{tool}",
                                 roots={"claude": self.claude, "codex": self.codex},
                                 processes=lambda: list(self.running))

    def _wait(self, tools):
        for _ in range(100):
            if not tools._busy and self.told:
                return
            time.sleep(0.02)

    def test_listed_newest_first_the_applications_own_left_out(self) -> None:
        listed = self._tools().list({})["sessions"]
        self.assertEqual({one["id"] for one in listed}, {CLAUDE_ID, CODEX_ID})
        claude = next(one for one in listed if one["id"] == CLAUDE_ID)
        self.assertEqual((claude["tool"], claude["title"], claude["folder"]), ("Claude Code", "Plan the harbour survey",
                                                                                 str(self.harbour)))
        self.assertFalse(claude["open_in_a_terminal"])
        self.assertEqual([one["id"] for one in self._tools().list({"tool": "codex"})["sessions"]], [CODEX_ID])

    def test_read_raw_with_its_tools_a_password_hidden(self) -> None:
        said = self._tools().read({"session": CLAUDE_ID[:8]})
        kinds = [one["kind"] for one in said["items"]]
        self.assertEqual(kinds, ["user", "answer", "tool", "tool gave back", "answer"])
        given = said["items"][3]["text"]
        self.assertIn("notes.md", given)
        self.assertNotIn("hunter2harbour", given, "a password hidden")
        self.assertIn('Bash {"command": "ls"}', said["items"][2]["text"])
        earlier = self._tools().read({"session": CLAUDE_ID, "before": 3})
        self.assertEqual([one["n"] for one in earlier["items"]], [1, 2])
        found = self._tools().read({"session": CODEX_ID[:8], "keyword": "ferries"})
        self.assertEqual([one["kind"] for one in found["items"]], ["user", "tool", "answer"])

    def test_a_privacy_folders_session_never_opened(self) -> None:
        tools = self._tools(private=[str(self.harbour)])
        self.assertIn("privacy folder", tools.read({"session": CLAUDE_ID})["error"])
        self.assertIn("privacy folder", tools.send({"session": CLAUDE_ID, "text": "go on"})["error"])
        self.assertEqual(tools.list({})["sessions"], [])

    def test_not_open_carried_on_in_the_background_with_the_users_own_permissions(self) -> None:
        tools = self._tools(answer={"result": "Pushed nothing.", "is_error": False, "permission_denials": [
            {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}]})
        said = tools.send({"session": CLAUDE_ID, "text": "Write the plan out and push it"})
        self.assertTrue(said["in_the_background"])
        self._wait(tools)
        command, kw = self.ran[0]
        self.assertEqual(command, ["/bin/claude", "--resume", CLAUDE_ID, "-p", "--output-format", "json"])
        self.assertNotIn("--permission-mode", command, "the user's own settings, nothing more")
        self.assertEqual((kw["cwd"], kw["input"]), (str(self.harbour), "Write the plan out and push it".encode()))
        title, words = self.told[0]
        self.assertIn("not allowed by your settings", title)
        self.assertIn("Bash git push origin main", words)
        self.assertTrue(coding_sent.was_sent(CLAUDE_ID, "Write the plan out and push it"), "kept as the agent's")
        self.ran.clear()
        tools.send({"session": CODEX_ID, "text": "Count them again"})
        self._wait(tools)
        self.assertEqual(self.ran[0][0], ["/bin/codex", "exec", "resume", CODEX_ID, "-"])

    def test_open_in_a_terminal_typed_by_screen_control_never_its_prompts(self) -> None:
        self.running.append({"name": "claude.exe", "cmdline": "claude", "cwd": str(self.harbour)})
        said = self._tools(screen=True).send({"session": CLAUDE_ID, "text": "Now the tide tables"})
        self.assertTrue(said["open_in_a_terminal"])
        self.assertIn("screen_control_start", said["do"])
        self.assertIn("never to answer a permission prompt", said["do"])
        self.assertEqual(self.ran, [], "nothing run in the background")
        work = self._tools(screen=False).send({"session": CLAUDE_ID, "text": "Now the tide tables"})
        self.assertIn("hand_screen_step_to_chat", work["do"], "a work hands the screen to the chat")
        self.assertTrue(coding_sent.was_sent(CLAUDE_ID, "Now the tide tables"))
        # another folder's program, or one run with -p (the application's own), is not it
        self.running[:] = [{"name": "claude.exe", "cmdline": "claude -p", "cwd": str(self.harbour)}]
        self.assertFalse(self._tools().list({"tool": "claude"})["sessions"][0]["open_in_a_terminal"])


class SentByTheAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.work, ignore_errors=True))
        coding_sent.forget_all()
        coding_sent.set_folder(self.work)
        self.addCleanup(lambda: coding_sent.set_folder(None))

    def test_kept_across_a_new_reading_and_matched_loosely(self) -> None:
        coding_sent.record("claude", CLAUDE_ID, "Write the plan   out and push it", "background")
        coding_sent.forget_all()                               # another process: read from its file
        self.assertTrue(coding_sent.was_sent(CLAUDE_ID, "Write the plan out and push it"))
        self.assertTrue(coding_sent.was_sent(CLAUDE_ID, "Write the plan out and push it\n<system-reminder>x"))
        self.assertFalse(coding_sent.was_sent(CLAUDE_ID, "Write"))
        self.assertFalse(coding_sent.was_sent("another-session-id", "Write the plan out and push it"))

    def test_the_watching_and_learning_take_it_for_the_agents(self) -> None:
        from personalized_agent.heartbeat.activity import coding_terminal
        from personalized_agent.learning import records
        coding_sent.record("claude", CLAUDE_ID, "Typed in by the agent for the user", "screen")
        raw = [{"event_type": "assistant.message",
                "data": {"role": "agent", "tool": "Claude Code", "text": "Typed in by the agent for the user"}}]
        coding_terminal.tidy(raw)
        self.assertTrue(raw[0]["data"]["content"].startswith("THIS AGENT (sent into the session): "))
        path = self.work / f"{CLAUDE_ID}.jsonl"
        _write(path, [
            {"type": "user", "entrypoint": "cli", "timestamp": "2026-12-01T10:00:01Z",
             "message": {"role": "user", "content": "The user's own words"}},
            {"type": "user", "entrypoint": "sdk-cli", "timestamp": "2026-12-01T10:00:02Z",
             "message": {"role": "user", "content": "Carried on by the agent in the background"}},
            {"type": "user", "entrypoint": "cli", "timestamp": "2026-12-01T10:00:03Z",
             "message": {"role": "user", "content": "Typed in by the agent for the user"}}])
        session = records._read_claude(path)
        self.assertFalse(session.by_program, "begun by the user: still the user's session")
        self.assertEqual([turn.text for turn in session.turns if turn.role == "user"], ["The user's own words"])

    def test_offered_to_the_chat_and_to_a_work(self) -> None:
        app = (ROOT / "personalized_agent" / "app.py").read_text(encoding="utf-8")
        self.assertIn("_coding_sessions.add_tools(self.agent.tools, self.coding_sessions_for(screen=True))", app)
        runner = (ROOT / "personalized_agent" / "agent" / "work" / "runner.py").read_text(encoding="utf-8")
        self.assertIn("sessions = sessions_for(screen=False)", runner)


if __name__ == "__main__":
    unittest.main()
