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

    def test_back_to_notifications_after_twenty_minutes_unused_with_the_panel_out(self) -> None:
        page = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn("SIDE_UNUSED_MS = 20 * 60 * 1000", page)
        body = page[page.index("async function sideUnusedTick"):page.index("setInterval(sideUnusedTick")]
        self.assertIn("if (!sideUnusedCounting) return;", body)
        counting = page[page.index("function sideUnusedNow"):page.index("function sideUnusedSettle")]
        self.assertIn("!sidePanelAway()", counting, "only with the panel out")
        # PULLED DOWN BY ITSELF, AND THAT CAN BE TURNED OFF (the user, 2026-12-06: "也有自动展开功能（可以关掉）").
        self.assertIn("sideNotesDrop.auto && !sideNotesDrop.open", counting)
        # NOT AT THE COMPUTER OR NOT, NOR THE POINTER PASSING (the user, 2026-12-03: "要不不要这个设定吧"; "仅仅是鼠标移动到
        # sidebar上不停止自动切换notification计时").
        self.assertNotIn('api.get("/api/side/idle")', body)
        self.assertIn('["pointerdown", "wheel", "keydown", "input"].forEach', page)
        # WHAT SET IT BACK, AND EACH TURN, IN A DEBUGGER BUILD'S LOG ONLY ("想确认到底是哪一下清零的...这个可以的").
        say = page[page.index("function sideUnusedSay"):page.index("async function sideUnusedTick")]
        self.assertIn("SIDE_TRAIL_ON !== true) return;", say)
        self.assertIn("sideUnusedSay(`turned to Notifications", body)
        # PUT AWAY AND BROUGHT BACK, THE COUNT KEPT, THE TIME AWAY NOT COUNTED ("collapose/extend 侧边栏，不取消计时，只是
        # collapose状态的时间不计入计时") - side_unused_count.js runs it.
        import shutil
        import subprocess
        if shutil.which("node"):
            done = subprocess.run(["node", str(Path(__file__).resolve().parent / "side_unused_count.js"),
                                   str(WEB / "notes.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.split(), ["kept", "across:", "true", "set", "back", "by", "a", "press:", "true"])
        routes = (WEB.parent / "routes.py").read_text(encoding="utf-8")
        self.assertIn('routes.pop(("POST", "/api/side/unused_trail"), None)', routes)
        self.assertIn("sideAutoTurn()", body, "seen to turn (2026-12-03: 自动切回要加个动画)")
        self.assertIn("side-notes-dropping", (WEB / "styles.css").read_text(encoding="utf-8"))
        turn = page[page.index("function sideAutoTurn"):page.index("setInterval(sideUnusedTick")]
        self.assertIn('sideNotesOpen(true, "the chat unused")', turn)
        self.assertIn("side-input", body, "never with words not sent")


if __name__ == "__main__":
    unittest.main()
