"""WHAT THE AGENT SAID IN THE SIDE PANEL AND THE USER HAS NOT READ YET (agent/side_reads.py; the user, 2026-12-03: "滚到眼前，
加一个兜底是鼠标点一下。另外所有unread的消息要有特殊标识，很容易看出来（历史记录就算全部read了，从现在开始算)")."""

from __future__ import annotations

import re
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import support  # noqa: F401

from personalized_agent.agent import side_reads
from personalized_agent.agent.dialog.store import ConversationStore
from personalized_agent.data_manage.storage.database import Database

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


class UnreadTests(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.db = Database(Path(self._dir.name) / "agent.db")
        self.addCleanup(self.db.close)
        self.store = ConversationStore(self.db)
        self.chat, self.notes = self.store.create("chat"), self.store.create("notes")

    def test_said_before_the_first_look_is_read(self) -> None:
        self.store.add_message(self.chat, "assistant", "An answer from before.")
        time.sleep(0.01)
        side_reads.since(self.db)
        self.assertEqual(side_reads.unread(self.db, self.chat, self.notes), {"chat": [], "notes": [], "note_ids": []})

    def test_the_agents_own_words_after_it_unread_till_read(self) -> None:
        side_reads.since(self.db, datetime.now(timezone.utc) - timedelta(seconds=1))
        answer = self.store.add_message(self.chat, "assistant", "Here it is.")
        self.store.add_message(self.chat, "user", "Thanks.")
        self.store.add_message(self.chat, "assistant", "", {})
        self.store.add_message(self.chat, "assistant", "Received the work.", {"origin": "work_handover"})
        self.store.add_message(self.chat, "assistant", "Clicked Save.", {"kind": "screen_control"})
        card = self.store.add_message(self.notes, "assistant", "(Sent to the user as a notification: Report)",
                                      {"origin": "notification", "notification_id": "nt1"})
        said = side_reads.unread(self.db, self.chat, self.notes)
        self.assertEqual(said, {"chat": [answer["id"]], "notes": [card["id"]], "note_ids": ["nt1"]},
                         "only the agent's own words - not the user's, the app's lines or the screen's steps")
        self.assertEqual(side_reads.mark(self.db, [answer["id"]]), 1)
        self.assertEqual(side_reads.mark(self.db, notes=["nt1"], notes_conversation=self.notes), 1,
                         "a card known by its notification")
        self.assertEqual(side_reads.unread(self.db, self.chat, self.notes), {"chat": [], "notes": [], "note_ids": []})
        self.assertEqual(side_reads.mark(self.db, [answer["id"]]), 0, "read once")

    def test_its_start_is_kept_and_never_read_as_a_message(self) -> None:
        first = side_reads.since(self.db)
        self.assertEqual(side_reads.since(self.db), first)
        self.assertEqual(side_reads.mark(self.db, [side_reads.SINCE]), 0)
        self.assertEqual(side_reads.since(self.db), first)


class ThePageTests(unittest.TestCase):
    def test_read_by_view_or_a_press_and_marked_and_its_tab_dotted_by_them(self) -> None:
        page = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('api.post("/api/side/read"', page)
        self.assertIn('api.get("/api/side/unread")', page)
        self.assertIn("SIDE_READ_STAY_MS = 1000", page, "a moment in view")
        # ONLY WHEN LOOKED AT (2026-12-03: "侧边栏有焦点，鼠标在上面，或者是在工作，且这个内容在展开的地方显示超过10s"):
        self.assertIn("document.hasFocus() || SIDE_READ.hover", page, "the panel focused or the pointer over it")
        self.assertIn("SIDE_READ_SHOWN_MS = 10000", page, "or shown a good while")
        self.assertIn('api.get("/api/side/idle")', page, "while they are at the computer")
        self.assertIn('addEventListener("pointerdown"', page, "a press, whatever")
        self.assertNotIn('if (on) tab.classList.remove("side-view-new")', page, "opened is not read")
        self.assertIsNone(re.search(r"if \(view !== SIDE_VIEW\)[^}]*side-view-new", page),
                          "no dot from a line drawn")
        self.assertIn(".side-unread-line", (WEB / "styles.css").read_text(encoding="utf-8"))

    def test_never_opened_by_itself_after_the_chat_is_unused(self) -> None:
        """Till 2026-12-13 the notifications were pulled down by themselves after 20 minutes of the chat unused. Their
        pull-down is gone (the user, 2026-12-13: "我现在要把notification panel去掉"): each pops from the watermelon as it
        comes, so nothing counts the chat's time unused, nor opens them - and the count's log has no route."""
        page = (WEB / "notes.js").read_text(encoding="utf-8")
        for gone in ("SIDE_UNUSED_MS", "sideUnusedTick", "sideAutoTurn", "sideUnusedSay", "pa.sideNotesAuto"):
            self.assertNotIn(gone, page)
        self.assertNotIn("side-notes-dropping", (WEB / "styles.css").read_text(encoding="utf-8"))
        self.assertNotIn("/api/side/unused_trail", (WEB.parent / "routes.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
