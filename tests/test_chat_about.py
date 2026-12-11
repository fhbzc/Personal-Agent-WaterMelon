"""CHAT ABOUT THIS (the user, 2026-11-28): a card has no box of its own; its button puts it in the side panel's one chat,
and what is said next goes to the main chat with that card beside it (agent/chat_about.py)."""

from __future__ import annotations

import unittest
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent import chat_about


class ACardChattedAboutTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app

    def _card(self) -> str:
        held = self.app.approvals.hold("work", "work_question", "Which logo?", {"question": "Which logo?"})
        shown = self.app.notifications.notify(
            "Your agent asks: the logo", "Which logo goes on the poster?", kind="proactive",
            metadata={"work_question": {"held": held, "kind": "decide"}, "reason": "The poster waits on it.",
                      "quick": [{"label": "The green one"}, {"label": "The old one"}]})
        return shown.id, held

    def test_the_card_is_said_whole_with_the_key_its_tools_take(self) -> None:
        note, held = self._card()
        said, about = chat_about.said_about(self.app, {"kind": "card", "note": note, "title": "the logo"})
        self.assertEqual(about["note"], note)
        self.assertIn(chat_about.HEAD, said)
        self.assertIn(f'"the_question_it_holds_key": "held:{held}"', said, "answered by its key, never searched for")
        self.assertIn("Which logo goes on the poster?", said)
        self.assertIn("The poster waits on it.", said)
        self.assertIn('"The green one"', said)
        self.assertIn("waiting_for_user", said)

    def test_nothing_for_what_is_no_card(self) -> None:
        self.assertEqual(chat_about.said_about(self.app, None), ("", None))
        self.assertEqual(chat_about.said_about(self.app, {"kind": "nonsense"}), ("", None))

    def test_its_word_on_the_card_is_kept_the_card_read_and_nothing_said_twice(self) -> None:
        note, _held = self._card()
        _, about = chat_about.said_about(self.app, {"kind": "card", "note": note})
        with mock.patch.object(self.app, "learn_answer", wraps=self.app.learn_answer) as learned:
            chat_about.after(self.app, about, "The green one, but smaller")
        self.assertTrue(self.app.notifications.get(note)["read"])
        self.assertEqual(learned.call_args.kwargs.get("tell_side"), False, "their message is in the chat already")
        self.assertEqual(learned.call_args.kwargs.get("said"), "The green one, but smaller")

    def test_the_message_keeps_what_it_was_about(self) -> None:
        note, _held = self._card()
        said, about = chat_about.said_about(self.app, {"kind": "card", "note": note, "title": "the logo"})
        with mock.patch.object(self.app.two_speed, "_quick", side_effect=RuntimeError("not here")):
            try:
                self.app.two_speed.send("the green one", None, quick=False, about=about, about_said=said)
            except Exception:
                pass
        rows = self.app.db.query("SELECT metadata FROM messages WHERE role = 'user' AND content = 'the green one'")
        self.assertTrue(rows)
        self.assertIn(f'"note": "{note}"', rows[-1]["metadata"])

    def test_a_work_card_s_buttons_are_the_chat_s_to_press(self) -> None:
        self.assertTrue(self.app.agent.tools.has("work_card_act"))
        said = self.app.agent.tools.call("work_card_act", {"id": "wa_none", "action": "nonsense"})
        self.assertIn("error", said)


if __name__ == "__main__":
    unittest.main()
