"""WHAT THE USER DID WITH WHAT THE AGENT TOLD THEM, KEPT FOR THE REFLECTION (common/reactions.py; the user,
2026-12-16: "用户的鼠标有没有悬停，悬停了多久，是否打开链接, chat about this等等").

From 12-14 to 12-16 nothing but two opened links was kept: notes.js had two functions named sideReact - the reactions'
and the emoji's - and the later one, the emoji's, was the one every call reached, so a pop's end threw and nothing of
it was kept. A script with two functions of one name is refused here, in every page of the app."""

import re
import sqlite3
import unittest
from collections import Counter
from pathlib import Path

from personalized_agent.common import reactions as gather

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


class _Db:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row

    def execute(self, sql, args=()):
        self.conn.execute(sql, args)

    def query(self, sql, args=()):
        return [dict(row) for row in self.conn.execute(sql, args).fetchall()]


class Reactions(unittest.TestCase):
    def test_hover_and_replied_are_kept_with_their_detail(self) -> None:
        db = _Db()
        self.assertTrue(gather.react(db, "notif_1", "hover", "2.4s"))
        self.assertTrue(gather.react(db, "notif_1", "replied", "tell me more"))
        self.assertTrue(gather.react(db, "notif_1", "pop_seen", "on the screen 12s; shut by hand, 48s left"))
        self.assertFalse(gather.react(db, "notif_1", "stared"), "only the kinds known")
        rows = db.query("SELECT how, detail FROM notice_reactions ORDER BY id")
        self.assertEqual([row["how"] for row in rows], ["hover", "replied", "pop_seen"])
        self.assertEqual(rows[0]["detail"], "2.4s")


class OneFunctionAName(unittest.TestCase):
    def test_no_script_declares_one_function_twice(self) -> None:
        declared = re.compile(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", re.M)
        for script in sorted(WEB.glob("*.js")):
            twice = [name for name, n in Counter(declared.findall(script.read_text(encoding="utf-8"))).items() if n > 1]
            self.assertEqual(twice, [], f"{script.name}: the later one is the only one ever called")

    def test_the_pop_and_chat_about_reach_the_reactions(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        for how in ("pop_seen", "chat_about", "hover", "replied"):
            self.assertRegex(notes, rf'sideNoticeReaction\([^;]*"{how}"', how)


if __name__ == "__main__":
    unittest.main()
