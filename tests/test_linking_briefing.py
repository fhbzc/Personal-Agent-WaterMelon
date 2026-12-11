"""The activity hung on its matters by the main model at once; a briefing when the user turns to something (the
user, 2026-11-22). (What waits for approval brought up in context went with the reserve it was fed into, the same
day.) Both moved out of the old daily agenda when it was deleted (the user, 2026-11-23). Everything here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.linking import Linking
from personalized_agent.agent.briefing import Briefing, SETTLE_SECONDS


def _iso(days: float = 0.0) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


class _Models:
    def __init__(self, answers):
        self.answers, self.asked = list(answers), []

    def invoke(self, request, role=""):
        self.asked.append((request.task, role, request.messages[0]["content"]))
        return SimpleNamespace(text=json.dumps(self.answers.pop(0)))


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.db = self.app.db


class LinkingTests(_Base):
    def test_new_activity_hung_on_its_matters_in_one_main_model_call(self) -> None:
        now = _iso()
        self.db.execute("INSERT INTO report_events (id, title, created_at, updated_at, closed_at, conversation_id, "
                        "status, progress, progress_at, merged_into) VALUES ('ev_rota', 'Lighthouse rota', ?, ?, '', '', "
                        "'needs_you', '', '', '')", (now, now))
        for n, title in enumerate(["Drafted the lighthouse rota for December", "Read the harbour news"]):
            self.db.execute("INSERT INTO states (id, title, detail, status, about, source, created_at, updated_at) "
                            "VALUES (?, ?, '', 'open', 'user', 'screen', ?, ?)", (f"st_{n}", title, now, now))
        models = _Models([{"links": [{"record": "st_0", "matters": ["ev_rota"]},
                                     {"record": "st_1", "matters": ["ev_made_up"]}]}])
        linking = Linking(self.db, models)
        self.assertTrue(linking.due())
        said = linking.look()
        self.assertEqual(said["linked"], 1, "only to a matter that is open")
        self.assertEqual(models.asked[0][1], "heartbeat")
        self.assertEqual([one["id"] for one in linking.of_event("ev_rota")], ["st_0"])
        self.assertFalse(linking.due(), "not again within the hour")


class BriefingTests(_Base):
    def test_a_settled_new_focus_judged_small_then_summed_up_large_once(self) -> None:
        clock = [1000.0]
        front = {"application": "AcroRd32.exe", "title": "Harbour budget 2027.pdf - Adobe Acrobat",
                 "file": "C:/made-up/Harbour budget 2027.pdf", "text": "The harbour budget for 2027. " * 80}
        told = []
        models = _Models([{"brief": True, "why": "a long report"},
                          {"title": "Harbour budget 2027", "summary": "- The budget grows 4%\n- The pier comes first"}])
        brief = Briefing(self.db, self.app.config, models, lambda *a, **k: told.append((a, k)), front=lambda: front,
                         clock=lambda: clock[0])
        self.assertTrue(brief.look().get("new_focus"))
        self.assertTrue(brief.look().get("settling"))
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("briefed"))
        self.assertEqual([role for _t, role, _c in models.asked], ["fast_reply", "heartbeat"],
                         "the small model judges, the main one sums up")
        self.assertIn("The pier comes first", told[0][0][1])
        self.assertTrue(told[0][1]["metadata"]["summary"])
        self.assertTrue(brief.look().get("settling"), "judged once a focus")

    def test_the_same_words_under_another_name_not_again(self) -> None:
        """The user, 2026-11-25: "为什么这个连续跳了两次gmail overview" - one tab by its title, then by its address."""
        clock = [1000.0]
        text = "Harbour mail: the pier repairs, the ferry timetable, the winter berths. " * 40
        front = {"application": "firefox.exe", "title": "Inbox (12) - Harbour mail", "text": text}
        told = []
        models = _Models([{"brief": True, "why": "a long page"},
                          {"title": "Harbour mail", "summary": "- Pier repairs\n- Winter berths"}])
        brief = Briefing(self.db, self.app.config, models, lambda *a, **k: told.append((a, k)), front=lambda: front,
                         clock=lambda: clock[0])
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("briefed"))
        front = {"application": "firefox.exe", "title": "Inbox (12) - Harbour mail",
                 "address": "https://mail.example.org/#search/pier", "text": text + " Pier."}
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("same_as_lately"))
        self.assertEqual(len(models.asked), 2, "not judged nor summed up again")
        self.assertEqual(len(told), 1)

    def test_the_whole_file_read_not_only_the_page_on_screen(self) -> None:
        import tempfile, os
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "Harbour minutes.txt")
        with open(path, "w", encoding="utf-8") as out:
            out.write("Opening remarks. " * 100 + "THE LAST DECISION: the pier closes in March.")
        clock = [0.0]
        models = _Models([{"brief": True}, {"title": "Minutes", "summary": "- The pier closes in March"}])
        brief = Briefing(self.db, self.app.config, models, lambda *a, **k: None, clock=lambda: clock[0],
                         front=lambda: {"application": "notepad.exe", "title": "Harbour minutes.txt - Notepad",
                                        "file": path, "text": "Opening remarks."})
        brief.look()
        clock[0] += SETTLE_SECONDS + 1
        self.assertTrue(brief.look().get("briefed"))
        self.assertIn("THE LAST DECISION", models.asked[1][2], "the main model read the whole file")

    def test_not_for_a_chat_nor_a_short_thing(self) -> None:
        brief = Briefing(self.db, self.app.config, _Models([]), lambda *a, **k: self.fail("told"),
                         front=lambda: {"application": "WeChat.exe", "title": "微信", "text": "x" * 5000})
        self.assertTrue(brief.look().get("not_for"))


class PaneAndArrowTests(unittest.TestCase):
    def test_the_instructions_in_the_side_panel_and_a_one_way_arrow(self) -> None:
        from pathlib import Path as _P
        root = _P(__file__).resolve().parents[1] / "personalized_agent"
        notes = (root / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('line.addEventListener("handed", (event) => {', notes)
        self.assertIn("function sideHandedPane(note) {", notes)
        # 2026-11-22: "sidebar的左侧（进入主屏幕的位置）弹出一个instruction, 是连着sidebar的那种" - the panel's second layer.
        # 2026-11-23: the drawers a small panel over the chat (8f938bd); 2026-11-24: out to the panel's left, outside it
        # ("弹在sidebar左边") - the small panel where the desktop cannot.
        self.assertIn('sidePick("handed");\n    sideOpenAside();', notes.replace("\r\n", "\n"))
        page = (root / "api" / "web" / "notes.html").read_text(encoding="utf-8")
        self.assertIn('data-drawer="handed"', page)
        desktop = (root / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn('side.tell("handed", note=shown, at=time.time())', desktop)
        play = (root / "api" / "web" / "play.js").read_text(encoding="utf-8")
        self.assertIn("play.canvas.style.cursor = way ? playEdgeCursor(way) : \"\";", play)
        self.assertIn("const PLAY_EDGE_ANGLE = { e: 0, se: 45, s: 90", play)


if __name__ == "__main__":
    unittest.main()
