"""A coding assistant's conversation read from its transcript, its terminal without what that already says
(heartbeat/activity/coding_terminal.py; the user, 2026-12-02). Made-up sessions only."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from personalized_agent.heartbeat.activity.coding_terminal import lines_changed, said_by_the_user, tidy

REPLY = "The ferry timetable now reads the winter hours from the harbour file instead of guessing them."
ASKED = "please make the ferry page use the winter hours from the harbour file"

TERMINAL = "\n".join([
    "> " + ASKED,
    "● " + REPLY,
    "● Update(harbour\\ferry_times.py)",
    "⎿  Added 3 lines, removed 1 line",
    "41       def hours(self):",
    "42 -         return SUMMER",
    "42 +         if self.winter:",
    "43 +             return WINTER",
    "44 +         return SUMMER",
    "● Bash(python -m pytest tests/test_ferry.py -q)",
    "⎿  12 passed in 0.4s",
    "Read 2 files",
    "The crew list still needs the new skipper's phone number.",
    "✻ Brewed for 1m 2s",
])


def window(title="✳ Ferry hours", text=TERMINAL, edited=("C:/work/harbour/ferry_times.py",)):
    raw = [{"id": "event_a1", "event_type": "assistant.message", "application": "Claude Code",
            "data": {"role": "user", "text": ASKED, "project": "C:/work/harbour", "tool": "Claude Code"}},
           {"id": "event_a2", "event_type": "assistant.message", "application": "Claude Code",
            "data": {"role": "assistant", "text": REPLY, "project": "C:/work/harbour", "tool": "Claude Code"}},
           {"id": "event_t1", "event_type": "screen.text", "application": "WindowsTerminal.exe",
            "data": {"window_title": title, "text": text}}]
    raw += [{"id": f"event_e{n}", "event_type": "assistant.edited", "application": "Claude Code",
             "data": {"path": path, "added": 3, "removed": 1, "session_id": "s1"}} for n, path in enumerate(edited)]
    return raw


class TerminalTidiedTests(unittest.TestCase):

    def test_the_terminal_keeps_only_what_the_transcript_does_not_say(self):
        raw = window()
        tidy(raw)
        left = raw[2]["data"]["text"]
        self.assertNotIn("return WINTER", left, "the code lines")
        self.assertNotIn("Update(", left)
        self.assertNotIn("pytest", left, "the tool call and its result")
        self.assertNotIn("Read 2 files", left)
        self.assertNotIn("winter hours from the harbour file instead", left, "the reply, said by the transcript")
        self.assertNotIn(ASKED, left, "what the user typed, said by the transcript")
        self.assertIn("skipper's phone number", left, "a line the transcript does not have stays")
        self.assertTrue(raw[2]["data"]["claude_code_tidied"])

    def test_and_the_conversation_and_the_edit_are_said_as_they_are(self):
        raw = window()
        tidy(raw)
        self.assertEqual(raw[0]["data"]["content"], "THE USER: " + ASKED)
        self.assertEqual(raw[1]["data"]["content"], "CLAUDE CODE: " + REPLY)
        self.assertEqual(raw[0]["data"]["title"], "session in C:/work/harbour")
        self.assertEqual(raw[3]["data"]["title"], "changed 1 time: +3 -1 lines")

    def test_an_edit_the_transcript_does_not_have_is_kept(self):
        raw = window(edited=("C:/work/harbour/crew.py",))
        tidy(raw)
        left = raw[2]["data"]["text"]
        self.assertIn("Update(harbour\\ferry_times.py)", left)

    def test_a_terminal_that_is_not_claude_code_is_left_whole(self):
        plain = "41       def hours(self):\n42 -         return SUMMER\n" + REPLY
        raw = window(title="Windows PowerShell", text=plain)
        tidy(raw)
        self.assertEqual(raw[2]["data"]["text"], plain)

    def test_nor_any_terminal_when_no_transcript_was_written(self):
        raw = [{"id": "event_t1", "event_type": "screen.text", "application": "WindowsTerminal.exe",
                "data": {"window_title": "✳ Ferry hours", "text": TERMINAL}}]
        tidy(raw)
        self.assertEqual(raw[0]["data"]["text"], TERMINAL)

    def test_a_numbered_reply_line_is_not_taken_for_code(self):
        text = "● Two things are left:\n2 skippers have no phone number yet\nThe rest is done."
        raw = window(text=text)
        tidy(raw)
        self.assertIn("2 skippers have no phone number yet", raw[2]["data"]["text"])


class WhatTheUserSaidTests(unittest.TestCase):

    def test_a_notice_handed_to_the_assistant_is_not_the_users(self):
        self.assertEqual(said_by_the_user("<task-notification>a check finished</task-notification>"), "")
        self.assertEqual(said_by_the_user("fix it<system-reminder>a note</system-reminder>"), "fix it")
        self.assertEqual(said_by_the_user("<pasted_content>notes</pasted_content> and this"),
                         "<pasted_content>notes</pasted_content> and this", "what the user pasted is theirs")

    def test_the_lines_an_edit_changed(self):
        self.assertEqual(lines_changed("Edit", {"old_string": "a\nb\nc", "new_string": "a\nB\nc\nd"}), (2, 1))
        self.assertEqual(lines_changed("Write", {"content": "one\ntwo\nthree"}), (3, 0))
        self.assertEqual(lines_changed("MultiEdit", {"edits": [{"old_string": "x", "new_string": "y"},
                                                               {"old_string": "", "new_string": "z"}]}), (2, 1))


class EditsFromTheTranscriptTests(unittest.TestCase):

    def setUp(self):
        from support import TemporaryAgent
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.root = Path(tempfile.mkdtemp(prefix="pa-transcripts-"))
        (self.root / "C--work-harbour").mkdir(parents=True)
        self.transcript = self.root / "C--work-harbour" / "s1.jsonl"
        self.transcript.write_text("", encoding="utf-8")
        self.app.config.set("listener_assistant_content_tools", "Claude Code")
        self.captured = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        self.agent.cleanup()

    def test_each_file_changed_is_an_event_with_its_lines(self):
        from personalized_agent.listener.providers.assistant import AssistantProvider, AssistantTool
        provider = AssistantProvider(self.app.config)
        provider._tools = [AssistantTool("claude_code", "Claude Code", self.root)]
        provider.bind(self.captured.append)
        provider.poll()
        entry = {"type": "assistant", "sessionId": "s1", "cwd": "C:/work/harbour",
                 "timestamp": "2026-09-01T10:00:00.000Z",
                 "message": {"role": "assistant", "content": [
                     {"type": "text", "text": "x" * 6000},
                     {"type": "tool_use", "name": "Edit", "input": {
                         "file_path": "C:/work/harbour/ferry_times.py", "old_string": "a", "new_string": "a\nb"}},
                     {"type": "tool_use", "name": "Bash", "input": {"command": "pytest"}}]}}
        with self.transcript.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + chr(10))
        provider.poll()
        edits = [e.data for e in self.captured if e.event_type == "assistant.edited"]
        self.assertEqual([(one["path"], one["added"], one["removed"]) for one in edits],
                         [("C:/work/harbour/ferry_times.py", 1, 0)])
        said = [e.data["text"] for e in self.captured if e.event_type == "assistant.message"]
        self.assertEqual(len(said[0]), 6000, "a turn is kept whole")


class CodexFromItsRecordTests(unittest.TestCase):
    """2026-12-04: "codex终端也可以用这种吧" - "这两个都行"; "继续做". A made-up record."""

    def setUp(self):
        from support import TemporaryAgent
        self.agent = TemporaryAgent()
        self.app = self.agent.app
        self.root = Path(tempfile.mkdtemp(prefix="pa-codex-"))
        day = self.root / "2026" / "12" / "04"
        day.mkdir(parents=True)
        self.record = day / "rollout-2026-12-04T10-00-00-0aa1b2c3.jsonl"
        self.record.write_text("", encoding="utf-8")
        self.captured = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        self.agent.cleanup()

    def _line(self, kind, payload, when="2026-12-04T10:00:01.000Z"):
        return json.dumps({"timestamp": when, "type": kind, "payload": payload}) + chr(10)

    def test_what_the_user_typed_and_what_it_answered_alone(self):
        from personalized_agent.common import assistant_records
        from personalized_agent.listener.providers.assistant import AssistantProvider, AssistantTool
        assistant_records.forget()
        self.addCleanup(assistant_records.forget)
        provider = AssistantProvider(self.app.config)
        provider._tools = [AssistantTool("codex", "Codex", self.root, layout="codex")]
        provider.bind(self.captured.append)
        provider.poll()
        with self.record.open("a", encoding="utf-8") as handle:
            handle.write(self._line("session_meta", {"id": "0aa1b2c3", "cwd": "C:/work/harbour"}))
            handle.write(self._line("response_item", {"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": "<environment_context>cwd C:/work/harbour</environment_context>"}]}))
            handle.write(self._line("event_msg", {"type": "user_message", "message": "When does the ferry leave?"}))
            handle.write(self._line("response_item", {"type": "function_call", "name": "shell",
                                                      "arguments": "{\"command\": [\"cat\", \"times.txt\"]}"}))
            handle.write(self._line("event_msg", {"type": "agent_reasoning", "text": "Look at the timetable."}))
            handle.write(self._line("event_msg", {"type": "agent_message", "message": "At nine on weekdays."}))
        provider.poll()
        said = [(e.data["role"], e.data["text"], e.data["project"], e.data["session_id"])
                for e in self.captured if e.event_type == "assistant.message"]
        self.assertEqual(said, [("user", "When does the ferry leave?", "C:/work/harbour", "0aa1b2c3"),
                                ("assistant", "At nine on weekdays.", "C:/work/harbour", "0aa1b2c3")])
        sessions = [e.data for e in self.captured if e.event_type == "assistant.session"]
        self.assertEqual((sessions[-1]["tool"], sessions[-1]["project"]), ("Codex", "C:/work/harbour"))
        self.assertTrue(assistant_records.fresh("codex", now=assistant_records._written["codex"] + 60))

    def test_a_packed_record_read_as_it_grows(self):
        # 2026-12-04, zstandard: "这个可以加". Codex writes its record packed (.jsonl.zst), a frame at a time.
        import zstandard
        from personalized_agent.listener.providers.assistant import AssistantProvider, AssistantTool
        packed = self.record.with_name(self.record.name + ".zst")
        self.record.unlink()
        packed.write_bytes(b"")
        provider = AssistantProvider(self.app.config)
        provider._tools = [AssistantTool("codex", "Codex", self.root, layout="codex")]
        provider.bind(self.captured.append)
        provider.poll()

        def frame(*lines):
            with packed.open("ab") as handle:
                handle.write(zstandard.ZstdCompressor().compress("".join(lines).encode("utf-8")))
        frame(self._line("session_meta", {"id": "0aa1b2c3", "cwd": "C:/work/harbour"}),
              self._line("event_msg", {"type": "user_message", "message": "When does the ferry leave?"}))
        provider.poll()
        frame(self._line("event_msg", {"type": "agent_message", "message": "At nine on weekdays."},
                         when="2026-12-04T10:00:02.000Z"))
        with packed.open("ab") as handle:                 # a frame still being written: left for later
            handle.write(zstandard.ZstdCompressor().compress(b"x" * 50)[:9])
        provider.poll()
        said = [(e.data["role"], e.data["text"]) for e in self.captured if e.event_type == "assistant.message"]
        self.assertEqual(said, [("user", "When does the ferry leave?"), ("assistant", "At nine on weekdays.")])


class ATerminalOfAnAssistantTests(unittest.TestCase):
    """2026-12-04: its terminal its title alone while its record is written; else read without its commands'
    previews and what is typed unsent. Made-up screens."""

    SCREEN = chr(10).join([
        "● The ferry leaves at nine, I checked the timetable.",
        "● Seeing why the harbour reader fails",
        "  ⎿  $ python check.py",
        "     what=(\"a\" …",
        "● Calling the browser…",
        "> When does the ferry leave?",
        "────────────────────────────",
        "> half typed wor",
        "────────────────────────────",
    ]).replace("> half", ">" + chr(0xa0) + "half")

    def test_which_assistant(self):
        from personalized_agent.heartbeat.activity.coding_terminal import assistant_in_terminal
        self.assertEqual(assistant_in_terminal("WindowsTerminal.exe", "✳ Harbour work", ""), "claude_code")
        codex = chr(10).join(["• Ran python check.py", "  └ 3 passed", "› next", "  esc to interrupt"])
        self.assertEqual(assistant_in_terminal("WindowsTerminal.exe", "pwsh", codex), "codex")
        self.assertEqual(assistant_in_terminal("WindowsTerminal.exe", "pwsh", "dir"), "")
        self.assertEqual(assistant_in_terminal("Code.exe", "✳ Harbour work", ""), "", "not a terminal")

    def test_read_without_commands_and_typing(self):
        from personalized_agent.heartbeat.activity.coding_terminal import without_commands_and_typing
        left = without_commands_and_typing(self.SCREEN)
        self.assertIn("● The ferry leaves at nine, I checked the timetable.", left)
        self.assertIn("> When does the ferry leave?", left, "what was sent stays")
        for gone in ("Seeing why", "python check.py", "what=(", "Calling the browser", "half typed"):
            self.assertNotIn(gone, left)
        codex = chr(10).join(["• At nine on weekdays.", "• Ran python check.py", "  └ 3 passed", "  more", "",
                              "› next question half", "  esc to interrupt"])
        self.assertEqual(without_commands_and_typing(codex).strip(), "• At nine on weekdays.")

    def _provider(self):
        from types import SimpleNamespace
        from personalized_agent.listener.providers.screen import ScreenProvider

        class Config:
            def get(self_inner, key, default=None):
                return default

            def lines(self_inner, key):
                return []
        provider = ScreenProvider(Config(), SimpleNamespace(name="test", activity=None))
        sent = []
        provider._emit = sent.append
        return provider, sent

    def _reading(self):
        from types import SimpleNamespace
        return SimpleNamespace(handle=7, application="WindowsTerminal.exe", title="✳ Harbour work", text=self.SCREEN,
                               how="pattern", milliseconds=1.0, capture_scope="", pid=0)

    def test_its_title_alone_while_its_record_is_written(self):
        import time
        from personalized_agent.common import assistant_records
        assistant_records.forget()
        self.addCleanup(assistant_records.forget)
        assistant_records.heard("claude_code", time.time())
        provider, sent = self._provider()
        provider._take(self._reading())
        provider.flush_what_is_gathered()
        self.assertEqual(sent, [])

    def test_read_trimmed_when_its_record_is_not(self):
        from personalized_agent.common import assistant_records
        assistant_records.forget()
        self.addCleanup(assistant_records.forget)
        provider, sent = self._provider()
        provider._take(self._reading())
        provider.flush_what_is_gathered()
        text = chr(10).join(str(event.data.get("text") or "") for event in sent)
        self.assertIn("The ferry leaves at nine", text)
        self.assertNotIn("python check.py", text)
        self.assertNotIn("half typed", text)

if __name__ == "__main__":
    unittest.main()
