"""A file of the user's found by its name wherever they keep it - the chat's and a work session's tool (the user,
2026-11-23: "然后为什么你不能找到这个sop" - a file received in WeChat; "这个tool 感觉work 也需要"). Made up."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.agent.find_files import matches, places, search


class FindUserFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.home, ignore_errors=True))
        received = self.home / "xwechat_files" / "wxid_tide" / "msg" / "file" / "2026-11"
        received.mkdir(parents=True)
        (received / "Statement of Purpose(1).docx").write_bytes(b"x")
        old = received / "Harbour charts.pdf"
        old.write_bytes(b"x")
        os.utime(old, (time.time() - 40 * 86400,) * 2)
        (self.home / "xwechat_files" / "wxid_tide" / "db_storage").mkdir()
        (self.home / "xwechat_files" / "wxid_tide" / "db_storage" / "Statement of Purpose.db").write_bytes(b"x")
        (self.home / "Documents" / "WeChat Files" / "wxid_old" / "FileStorage" / "File" / "2026-10").mkdir(parents=True)
        (self.home / "Documents" / "WeChat Files" / "wxid_old" / "FileStorage" / "File" / "2026-10" /
         "tide table.xlsx").write_bytes(b"x")
        (self.home / "Desktop").mkdir()
        (self.home / "Desktop" / "private-sop-notes.txt").write_bytes(b"x")

    def test_an_abbreviation_finds_the_words(self) -> None:
        self.assertTrue(matches("Statement of Purpose(1).docx", "SOP"))
        self.assertTrue(matches("Statement of Purpose(1).docx", "purpose statement"))
        self.assertFalse(matches("Harbour charts.pdf", "SOP"))

    def test_wechat_4_and_3_searched_newest_first_and_kept_to_their_rules(self) -> None:
        kinds = {kind for kind, _folder, _depth in places(self.home)}
        self.assertIn("wechat", kinds)
        said = search("SOP", home=self.home)
        names = [one["name"] for one in said["found"]]
        self.assertIn("Statement of Purpose(1).docx", names)
        self.assertNotIn("Statement of Purpose.db", names, "the program's own storage is never gone into")
        self.assertEqual(search("tide table", home=self.home)["found"][0]["where"], "wechat", "WeChat 3's place too")
        self.assertEqual([one["name"] for one in search("harbour", home=self.home, days=7)["found"]], [], "too old")
        refused = search("sop", home=self.home, allowed=lambda path: "private" not in str(path))
        self.assertNotIn("private-sop-notes.txt", [one["name"] for one in refused["found"]], "what may not be read")
        only = search("sop", home=self.home, kinds=["desktop"])
        self.assertEqual([one["where"] for one in only["found"]], ["desktop"])

    def test_the_chat_and_a_work_session_have_it(self) -> None:
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        self.assertIn('registry.add(ToolSpec("find_user_files", _FIND_WORDS, _FIND_SCHEMA), find_user_files)',
                      (root / "agent" / "core" / "tools.py").read_text(encoding="utf-8"))
        work = (root / "agent" / "work" / "tools.py").read_text(encoding="utf-8")
        self.assertIn('"find_user_files": self.find_user_files,', work)
        self.assertIn('ToolSpec("find_user_files", _find_words, _find_schema),', work)


class TheThinkingLineTests(unittest.TestCase):
    def test_each_tool_told_to_the_running_turn_and_said(self) -> None:
        """2026-11-23: "chat里的这个thinking, 能给更多的信息吗（比如find_tools, searching什么之类的)"."""
        from personalized_agent.agent.two_speed import TwoSpeed
        speed = TwoSpeed.__new__(TwoSpeed)
        import threading
        speed._lock = threading.RLock()
        speed._turns = {"t1": {"state": "running"}, "t2": {"state": "done"}}
        speed._doing = {"c1": ["t1", "t2"]}
        pushed, speed._told_at = [], {}
        speed.on_change = pushed.append
        speed.tool_step("find_user_files", {"name": "SOP"})
        speed.tool_step("read_file", {"path": r"C:\Users\x\Statement of Purpose(1).docx"})
        self.assertEqual([(one["tool"], one["about"]) for one in speed._turns["t1"]["steps"]],
                         [("find_user_files", "SOP"), ("read_file", "Statement of Purpose(1).docx")])
        self.assertNotIn("steps", speed._turns["t2"], "a turn done is told nothing")
        self.assertEqual(pushed, ["t1", "t1"], "the page told at once (2026-12-17)")
        speed.tool_step("WebFetch", {"url": "https://www.example.org/soups/lentil", "prompt": "how long"})
        self.assertEqual(speed._turns["t1"]["steps"][-1]["about"], "example.org", "a page by its site")
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        notes = (root / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("line.dataset.doing = sideStepWords(state.steps[state.steps.length - 1]);", notes)
        self.assertIn('find_user_files: "Looking for a file"', notes)
        self.assertIn("self.agent.on_tool_step = lambda name, arguments: self.two_speed.tool_step(name, arguments)",
                      (root / "app.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
