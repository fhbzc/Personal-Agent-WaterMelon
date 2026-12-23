"""THE WORK PANEL'S BOX SENDS WHAT IS TYPED (the user, 2026-12-13: "work progress panel, 里面那个说话的位置好像发不出去东西呀"):
its code looked for the Send button that went with 0.4.1's prompt line, and threw before anything was sent. Run as it is
in notes.js, in node."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTES = ROOT / "personalized_agent" / "api" / "web" / "notes.js"


class SayBoxTests(unittest.TestCase):

    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page's code")
    def test_enter_sends_once_and_a_refusal_keeps_the_words(self) -> None:
        done = subprocess.run(["node", str(ROOT / "tests" / "side_task_say.js"), str(NOTES)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertTrue(out["heldWhileSending"])
        self.assertEqual(out["posted"], [["/api/work/tasks/say", {"id": "cw_abcitem", "words": "Use the blue map, please"}]])
        self.assertEqual(out["after"], ["", False, True, 1], "emptied, open again, its panel looked at")
        self.assertFalse(out["shiftEnterSends"])
        self.assertEqual(out["emptyPosted"], 0)
        self.assertEqual(out["refused"], [[["the work is not found", "error"]], "Carry on", False])

    def test_no_button_looked_for(self) -> None:
        notes = NOTES.read_text(encoding="utf-8")
        start = notes.index('const form = event.target.closest && event.target.closest("[data-task-say]");')
        said = notes[start:notes.index("/* STOPPED AS A CLAUDE CLI IS", start)]
        self.assertNotIn("querySelector('button", said)


if __name__ == "__main__":
    unittest.main()
