"""THE AGENT'S WORDS IN THE CHAT LAID OUT AS MARKDOWN (the user, 2026-12-16: a work's report said in the chat, its table
one long line of "| To | Result | ... |---|" cut at 300 characters - "好"): the agent's bubbles drawn by sideMdHtml, tables
too; the user's own as typed; and a work's report said when it is done cut at a whole line, a table whole or not at all.
Nothing here opens a window or calls a model."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

import support  # noqa: F401

from personalized_agent.agent.work.chat_work import DONE_REPORT_CHARS, _report_lines

ROOT = Path(__file__).resolve().parents[1] / "personalized_agent"
NOTES = (ROOT / "api" / "web" / "notes.js").read_text(encoding="utf-8")

TABLE = "| To | Result |\n|---|:---:|\n| Ada | Sent |\n| Bo | Sent |"


def _md(*texts: str) -> list:
    cut = NOTES[NOTES.index("const SIDE_MD_ROW"):NOTES.index("function sideContextDetails(")]
    script = ("const escapeHtml = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');"
              "const linkify = (t) => t, sideWords = (t) => t;" + cut
              + f"console.log(JSON.stringify({json.dumps(list(texts))}.map(sideMdHtml)));")
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class TheBubbleTests(unittest.TestCase):

    def test_the_agents_words_by_markdown_the_users_as_typed(self) -> None:
        start = NOTES.index("function sideWrite(")
        body = NOTES[start:NOTES.index("\n}\n", start)]
        self.assertIn('line.dataset.who === "agent"\n    ? `<div class="side-md side-handed-md">${sideLinkPaths(sideMdHtml(told))}</div>`'
                      "\n    : sideLinkPaths(linkify(escapeHtml(told)))", body)
        css = (ROOT / "api" / "web" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-msg .side-md { white-space: normal; }", css)
        self.assertIn(".side-md-table th, .side-md-table td { border: 1px solid var(--line);", css)


@unittest.skipUnless(shutil.which("node"), "no node here")
class TheTableTests(unittest.TestCase):

    def test_a_table_drawn_and_its_neighbours_kept(self) -> None:
        drawn, = _md("**All sent.**\n" + TABLE + "\nNothing left.\n\n- one\n- two")
        self.assertIn("<p><strong>All sent.</strong></p>", drawn)
        self.assertIn('<div class="side-md-table"><table><thead><tr><th>To</th><th style="text-align:center">Result</th>'
                      "</tr></thead><tbody><tr><td>Ada</td>", drawn)
        self.assertEqual(drawn.count("<tr>"), 3)
        self.assertIn("<p>Nothing left.</p><ul><li>one</li><li>two</li></ul>", drawn)

    def test_rows_without_their_rule_as_written(self) -> None:
        drawn, escaped = _md("| a | b |\n| c | d |", "| <b> | x |\n|---|---|\n| y |")
        self.assertNotIn("<table>", drawn)
        self.assertIn("| a | b |<br>| c | d |", drawn)
        self.assertIn("<th>&lt;b></th>", escaped, "escaped first")
        self.assertIn("<td>y</td><td></td>", escaped, "a short row filled out")


class TheDoneLineTests(unittest.TestCase):

    def test_cut_at_a_whole_line_a_table_whole_or_not_at_all(self) -> None:
        report = "**All three were sent.**\n\n" + TABLE + "\n\nMore after."
        self.assertEqual(_report_lines(report), report, "short: as written, its lines kept")
        long_table = "| To | Id |\n|---|---|\n" + "\n".join(f"| person {n} | sm_{'x' * 40} |" for n in range(30))
        cut = _report_lines("**All sent.**\n" + long_table + "\nAfter it.")
        self.assertEqual(cut, "**All sent.**\n…", "a table that does not fit: none of it")
        many = "\n".join(f"Line {n} " + "word " * 20 for n in range(20))
        cut = _report_lines(many)
        self.assertLessEqual(len(cut), DONE_REPORT_CHARS + 2)
        self.assertTrue(all(line.rstrip() in [one.rstrip() for one in many.splitlines()] for line in cut.splitlines()[:-1]),
                        "whole lines only")
        self.assertTrue(cut.endswith("…"))
        self.assertTrue(_report_lines("x" * 2000).endswith("…"), "one long line: cut, not lost")
        self.assertEqual(_report_lines(""), "")


if __name__ == "__main__":
    unittest.main()
