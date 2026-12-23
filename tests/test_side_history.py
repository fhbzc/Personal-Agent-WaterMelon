"""THE SIDE PANEL'S HISTORY AND SEARCH (api/routes.py; the user, 2026-11-17: "默认显示的是到上上个summary
point 为止的history, 如果用户继续上翻会继续load之前的" - "要支持搜索功能，可以做exact match ... (类似wechat的搜索机制)").
Everything here is made up."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

import support
from support import TemporaryAgent

from personalized_agent.api.routes import build_routes


def _asked(**said):
    return SimpleNamespace(get=lambda name, default=None: said.get(name, default), body=said, query={})


class HistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.routes = build_routes(self.app)
        self.side = self.app.side_conversation()
        self.said = []
        stamp = iter(f"2026-11-0{day}T{hour:02d}:00:00+00:00" for day in range(1, 10) for hour in range(24))

        def add(role, words):
            one = self.app.conversations.add_message(self.side, role, words)
            at = next(stamp)
            self.app.db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (at, one["id"]))
            self.said.append(dict(one, created_at=at))
            return self.said[-1]
        for n in range(30):
            add("user" if n % 2 == 0 else "assistant", f"line {n} about beans" if n == 7 else f"line {n}")
        # Two summary points: through line 9, then through line 19.
        for through in (9, 19):
            mark = self.app.conversations.add_message(self.side, "system", "", metadata={
                "origin": "compacted", "at": self.said[through]["created_at"], "count": 10, "summary": f"to {through}"})
            self.app.db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (next(stamp), mark["id"]))

    def history(self, **said):
        return self.routes[("GET", "/api/side/conversation")](_asked(**said))

    def test_from_the_point_before_last_then_a_point_at_a_time(self) -> None:
        first = self.history()
        words = [one["content"] for one in first["messages"] if one["role"] != "system"]
        self.assertEqual(words[0], "line 10", "from the summary point before last")
        self.assertEqual(words[-1], "line 29")
        self.assertTrue(first["earlier"])
        self.assertEqual([one["metadata"]["summary"] for one in first["messages"] if one["role"] == "system"],
                         ["to 19"], "its summary marks where they stand among it")
        more = self.history(before=first["from"])
        self.assertEqual([one["content"] for one in more["messages"] if one["role"] != "system"],
                         [f"line {n}" if n != 7 else "line 7 about beans" for n in range(10)])
        self.assertFalse(more["earlier"], "nothing before it")

    def test_the_stretch_around_a_message_brought_in(self) -> None:
        first = self.history()
        around = self.history(around=self.said[7]["id"], before=first["from"])
        words = [one["content"] for one in around["messages"] if one["role"] != "system"]
        self.assertIn("line 7 about beans", words)
        self.assertEqual(words[-1], "line 9", "up to what is shown already")

    def test_the_stretch_around_a_notification_brought_in(self) -> None:
        notes = self.app.notes_conversation()
        told = self.app.conversations.add_message(notes, "assistant", "Heads-up: the bean market moved to Friday")
        around = self.history(view="notes", around=told["id"])
        self.assertIn(told["id"], [one["id"] for one in around["messages"]], "brought in among the notifications")


class AHitAmongTheNotificationsTests(unittest.TestCase):
    """A system notification pressed (app.py open_note): the notifications pulled down at its card."""

    def test_pressed_they_are_pulled_down_at_it(self) -> None:
        js = (support.ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        start = js.index("async function sideJumpToNote(")
        jump = js[start:js.index("\n}\n", start)]
        self.assertIn('if (!sideNotesDrop.open) sideNotesOpen(true, "a search\'s hit");', jump)
        self.assertIn("await sideNotesLoad();", jump, "their history in first")
        self.assertIn("/api/side/conversation?view=notes&around=", jump)
        self.assertIn('sideLineView = "notes";', jump, "drawn among the notifications, not the chat")
        self.assertIn("sideNotesPinUntil = 0;", jump, "never taken to their end meanwhile")
        self.assertIn("if (sideChat.notesLoading) return sideNotesLoad.now;", js, "a load going waited for")


class AskAboutWhatWasToldTests(unittest.TestCase):
    def test_a_notification_asked_about_by_its_message(self) -> None:
        """2026-11-17: "recommended content 好像不能ask about?"."""
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        made = app.notifications.notify("A bean guide", "How to keep beans dry. https://example.org/beans",
                                        kind="proactive")
        told = [one for one in app.conversations.messages(app.notes_conversation(), limit=None)
                if (one.get("metadata") or {}).get("notification_id") == made.id]
        self.assertTrue(told, "the notification said in the side panel's conversation")
        with mock.patch.object(app.agent, "follow_up", return_value={"id": "fu1"}) as asked:
            said = build_routes(app)[("POST", "/api/chat/followup")](
                _asked(note=made.id, about="keep beans dry", question="how dry?"))
        self.assertEqual(said, {"id": "fu1"})
        self.assertEqual(asked.call_args[0][0], told[-1]["id"])


if __name__ == "__main__":
    unittest.main()
